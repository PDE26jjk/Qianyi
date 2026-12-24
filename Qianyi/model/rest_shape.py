"""Compile sparse material settings into the final, instance-local mesh edge order."""

import numpy as np

from .sewing import side_pieces


class RestError(ValueError):
    """An authored material assignment cannot be represented by the current grid."""


def _keys(pairs):
    pair = np.asarray(pairs, dtype=np.int64).reshape(-1, 2)
    return (pair.min(axis=1) << 32) | pair.max(axis=1)


def _segments(vertices):
    return np.column_stack((vertices[:-1], vertices[1:]))


def _walk(p, edge):
    chunks = []
    key = p.key_of_edge.get(edge.global_uuid)
    if key is None or key not in p.sections_by_edge:
        raise RestError(f"{p.name}: stale material path for edge {edge.global_uuid}")
    for piece in p.sections_by_edge[key]:  # One sampled interval per section.
        if piece.outsize:
            continue
        start = piece.mesh_start_point
        if start < 0 or piece.seg < 1:
            raise RestError(f"{p.name}: unsampled edge {edge.global_uuid}")
        end = start + piece.seg
        indices = np.arange(start, end + 1)
        if piece.mesh_end_point >= 0:
            indices[-1] = piece.mesh_end_point
        chunks.append(_segments(p.mesh_edge_index_map[indices]))
    return np.vstack(chunks) if chunks else np.empty((0, 2), np.int32)


def _seam_segments(seam):
    """Only contiguous stitch transitions have a physical segment on both sides."""
    chunks = []
    for left, right in zip(side_pieces(seam.side1), side_pieces(seam.side2), strict=True):
        # The two ragged section walks share a sampling count, never a vertex offset.
        a = _segments(np.append(left[1], left[3]))
        b = _segments(np.append(right[1], right[3]))
        valid = ((a >= 0).all(axis=1) & (b >= 0).all(axis=1)
                 & (a[:, 0] != a[:, 1]) & (b[:, 0] != b[:, 1]))
        chunks.append(np.column_stack((a[valid], b[valid])))
    return np.vstack(chunks) if chunks else np.empty((0, 4), np.int32)


class _Grid:
    def __init__(self, pattern, entry):
        self.name = pattern.name
        self.entry = entry
        self.edges = entry["edges"].reshape(-1, 2)
        # A cold grid must address the same ordered material vertices as the saved mesh.
        xy = pattern.mesh_edge_points
        basis = entry["vertices"].reshape(-1, 3)
        if (xy is None or len(xy) > len(basis)
                or not np.allclose(xy * .001, basis[:len(xy), :2], rtol=1e-5, atol=1e-6)):
            raise RestError(f"{self.name}: material sampling changed, rebuild the mesh")
        keys = _keys(self.edges)
        self.order = keys.argsort()
        self.keys = keys[self.order]
        if np.any(np.diff(self.keys) == 0):
            raise RestError(f"{self.name}: duplicate mesh edges")
        self.sources = {}
        self.sign = None
        self.faces = None
        self.reflection = np.sign(np.linalg.det(entry["world_matrix"][:3, :3]))
        if not np.isfinite(self.reflection) or not self.reflection:
            raise RestError(f"{self.name}: singular placement")

    def indices(self, pairs, source):
        keys = _keys(pairs)
        loc = self.keys.searchsorted(keys)
        if (not len(keys) or np.any(loc == len(self.keys)) or not np.array_equal(self.keys[loc], keys)):
            raise RestError(f"{self.name}: missing mesh edge for {source}")
        return self.order[loc]

    def incident_faces(self):
        if self.faces is not None:
            return
        tri = self.entry["triangles"].reshape(-1, 3)
        xyz = self.entry["vertices"].reshape(-1, 3)
        # QYDP sorts endpoints and orders incident faces by the material +Z normal.
        a, b, c = np.moveaxis(np.sort(tri, axis=1), 1, 0)
        ids = self.indices(np.column_stack((a, b)), "triangle")
        ab, ac = xyz[b] - xyz[a], xyz[c] - xyz[a]
        side = np.sign(ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0])
        bc = self.indices(np.column_stack((b, c)), "triangle")
        ac = self.indices(np.column_stack((a, c)), "triangle")
        rows = np.concatenate((ids, bc, ac))
        self.faces = np.bincount(rows, minlength=len(self.edges))
        self.sign = np.bincount(rows, weights=np.concatenate((side, side, -side)),
                                minlength=len(self.edges))

    def assign(self, field, idx, value, source):
        if not len(idx):
            raise RestError(f"{self.name}: no usable segment for {source}")
        values = self.entry.get(field)
        if values is None:
            values = self.entry[field] = np.zeros(len(self.edges), np.float32)
            self.sources[field] = []
        value = np.asarray(value, dtype=np.float32)
        if (not np.isfinite(value).all() or (field == "compress" and np.any(value <= -1))
                or (field == "angles" and np.any(np.abs(value) > np.float32(np.pi)))):
            raise RestError(f"{self.name}: invalid {field} on {source}")
        previous = values[idx]
        conflict = (previous != 0) & (previous != value)
        if np.any(conflict):
            edge = int(idx[conflict][0])
            origin = next(label for label, targets in self.sources[field] if edge in targets)
            raise RestError(f"{self.name}: {field} conflict on mesh edge {edge}: {origin} and {source}")
        values[idx] = value
        self.sources[field].append((source, idx))

    def internal(self, idx, radians, source):
        self.incident_faces()
        if np.any(self.faces[idx] != 2) or np.any(self.sign[idx] != 0):
            raise RestError(f"{self.name}: {source} requires two incident faces")
        # With the material-left apex first, a positive solver angle moves it toward -Z.
        self.assign("angles", idx, -self.reflection * radians, source)

    def seam(self, idx, radians, source):
        self.incident_faces()
        if np.any(self.faces[idx] != 1) or np.any(np.abs(self.sign[idx]) != 1):
            raise RestError(f"{self.name}: {source} shares an internal hinge, use a boundary as side A")
        self.assign("angles", idx, -self.reflection * self.sign[idx] * radians, source)


def compile_rest(panels, seams, *, solver="PDNewton", bending_model=2, prepare=False):
    """Panels map pattern RNA objects to payloads. Seams contain active records only."""
    grids = {}

    def grid(p):
        if p not in grids:
            if prepare and (p.mesh_edge_index_map is None or p.need_geo_update):
                p.calc_mesh_edge_points()
            if p.mesh_pending or p.need_geo_update or p.mesh_edge_index_map is None:
                raise RestError(f"{p.name}: grid unavailable, rebuild pending meshes first")
            grids[p] = _Grid(p, panels[p])
        return grids[p]

    folds = False
    authored = {}
    for p in panels:  # Instances of the same sketch can have different sampling and transforms.
        sketch = p.sketch
        if sketch not in authored:
            authored[sketch] = [e for e in sketch.all_edges() if e.fold_angle or e.shortening]
        for edge in authored[sketch]:  # Each record stores independent material intent.
            g = grid(p)
            source = f"edge {edge.global_uuid}"
            pairs = _walk(p, edge)
            idx = g.indices(pairs[pairs[:, 0] != pairs[:, 1]], source)
            if edge.shortening:
                g.assign("compress", idx, -edge.shortening, source)
            if edge.fold_angle:
                folds = True
                g.internal(idx, edge.fold_angle, source)

    # Check every seam sharing an authored hinge, including neutral seams.
    angle_owners = {s.pattern1 for s in seams if s.fold_angle}
    hinge_users = []
    for seam in seams:  # Each seam can contribute two independent length fields.
        a, b = seam.sides
        if not (seam.fold_angle or a.shortening or b.shortening or
                a.pattern in angle_owners or "angles" in panels[a.pattern]):
            continue
        source = f"seam {seam.global_uuid}"
        segments = _seam_segments(seam)
        ga, gb = grid(a.pattern), grid(b.pattern)
        ia = ga.indices(segments[:, :2], source + " A")
        ib = gb.indices(segments[:, 2:], source + " B")
        if a.shortening:
            ga.assign("compress", ia, -a.shortening, source + " A")
        if b.shortening:
            gb.assign("compress", ib, -b.shortening, source + " B")
        if seam.fold_angle:
            folds = True
            ga.seam(ia, seam.fold_angle, source)
        else:
            hinge_users.append((ga, ia, source))
    for g, idx, source in hinge_users:  # Check after all authored angle assignments.
        if "angles" in g.entry and np.any(g.entry["angles"][idx]):
            edge = int(idx[g.entry["angles"][idx] != 0][0])
            other = next(label for label, indices in g.sources["angles"] if edge in indices)
            raise RestError(f"{g.name}: {source} A would inherit a fold from {other} on mesh edge {edge}")
    # QYDP applies authored lengths and dihedral targets in shared geometry setup.
    # IBM has no target angle. Plastic history is a separate solver feature.
    if folds and bending_model == 0:
        raise RestError(f"{solver}: Fold angles require a discrete-shell bending model (GN or AOGS)")
