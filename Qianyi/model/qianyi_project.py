import bpy
import numpy as np
import random
from bpy.utils import register_classes_factory

from ..utilities.console import console
from .. import global_data
from .pattern import Pattern

from .fabric import Fabric
from .generator import (LibraryBinding, PatternGenerator, generator_of_pattern,
                        refresh_generators)
from .model_data import ModelData, define_temp_prop, owner_pattern
from .sewing import Sewing, calc_sewing_sections
from .sewing_guard import check_sewings
from .sketch import Sketch
from ..declarations import Panels


def _rebuild_panels(panels, restore_saved=()):
    """Keep CUDA sampling and all Blender operations on the main thread."""
    from collections import deque
    from concurrent.futures import ThreadPoolExecutor
    import Qianyi_DP

    panels = list(panels)
    workers = min(len(panels), bpy.context.scene.qmyi.mesh_workers)
    if (workers < 2 or not hasattr(Qianyi_DP.geometry, "cpu_cdt_threshold")
            or bpy.context.scene.qmyi.triangulator in {'0', '1'}):
        for panel in panels:
            panel.generate_mesh(force=True, restore_saved=panel in restore_saved)
            panel.need_sewing_update = panel.is_invalid
        return

    pending = deque()

    def finish():
        panel, stages = pending.popleft()
        next(stages, None)
        panel.need_sewing_update = panel.is_invalid

    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="QianyiCDT") as pool:
        for panel in panels:
            stages = panel.mesh_build_stages(pool, force=True, restore_saved=panel in restore_saved)
            if next(stages, None) is None:
                panel.need_sewing_update = panel.is_invalid
            else:
                pending.append((panel, stages))
                if len(pending) >= workers:
                    finish()
        while pending:
            finish()


def _span_error(pattern, line1, line2):
    if line1 is None or line2 is None:
        return "a seam's run names an edge that is no longer in the scene"
    if pattern is None or line1.sketch != pattern.sketch or line2.sketch != pattern.sketch:
        return "a sewing run must belong to the pattern of its side"
    if line1.get_parent() != line2.get_parent():
        return "a sewing run must stay on one outline or internal line"
    return None


def _whole_edge(edge, reverse=False):
    return [(edge, float(bool(reverse)), edge, float(not reverse), bool(reverse))]


def chain_sample_counts(pattern, key) -> tuple:
    """How many points the edge finder takes from each edge of one chain.

    An edge contributes its samples except its last one - the pieces of a chain
    share their ends, so an edge's last sample is the next one's first - except at
    an open chain's own end, where that point is the end of the line and is kept.
    The chain is brought up to date first: the counts are compared against the
    snapshot the finder took, and a marked pattern has to answer with the shape it
    has now. One number per edge and not the total: a split moves the points from
    one edge onto two without changing how many there are.

    An edge the sampler answered nothing for - a chain the linking run has not cut
    yet, a piece too short to sample - counts as no points rather than as an error:
    the chain is simply not part of what a pointer can snap to. Raising here would
    make one such chain take the whole finder, and every tool that reads it, down
    with it.
    """
    pattern.ensure_sections()
    edges = pattern.edges if key is None else pattern.internal_lines[key].edges
    closed = True if key is None else bool(pattern.internal_lines[key].is_loop)
    counts = []
    for index in range(len(edges)):  # loop: one run per edge of this chain
        points = pattern.sample_points.get((key, index), ())
        keep = max(len(points) - 1, 0)
        if not closed and index == len(edges) - 1:
            keep = max(len(points), 0)
        counts.append(keep)
    return tuple(counts)


def section_grid(pattern):
    """A cheap signature of the piece grid the mesh is sampled from.

    This compares sewing cuts only. A geometry or resolution edit invalidates
    the stored grid even if the lengths and segment counts would be identical.
    """
    grid = []
    groups = [(None, pattern.edges)]
    groups.extend((index, line.edges)
                  for index, line in enumerate(pattern.internal_lines))
    for key, edges in groups:  # loop: the outline first, then the internal lines
        for index, edge in enumerate(edges):
            grid.append(("edge", int(edge.vertex_index[0]), int(edge.vertex_index[1]),
                         round(float(edge.length or 0.0), 6)))
            # The pieces are this pattern's own copy of the Sketch's stage: two
            # patterns of one chain may have been cut differently by their seams,
            # and it is the pattern's own grid that decides its mesh.
            for section in pattern.sections_for_edge(key, index):
                grid.append((section.start_pos, section.end_pos, section.seg))
    return tuple(grid)


_category_items = {}


def library_category_items(self=None, context=None):
    """Categories offered by the pattern library, evaluated when the UI asks."""
    from ..patternlib import registry

    items = [("ALL", "All", "Every pattern component")]
    try:
        from ..ui.panels.gc_cache import catalog
        categories = sorted({info.category for info in registry.infos()} |
                            {r["category"] for r in catalog(self) if r["category"]})
    except Exception:
        categories = []
    # Blender's dynamic enum can retain pointers to the returned strings.
    items.extend(_category_items.setdefault(category, (category.upper(), category, ""))
                 for category in categories if category and category.upper() != "ALL")
    return items


class UuidType(bpy.types.PropertyGroup):
    uuid: bpy.props.IntProperty(default=-1)


def get_unique_name(collection, base_name):
    if base_name not in collection:
        return base_name

    i = 1
    while f"{base_name}.{i:03d}" in collection:
        i += 1
    return f"{base_name}.{i:03d}"


def create_project_tree(name):
    """Create a project that survives saving without an editor pointing at it."""
    # A renamed project's display name can differ from its native ID. Reserve
    # that name before Blender chooses a suffix for the new data block.
    label = get_unique_name(bpy.data.node_groups.keys(), name)
    project = bpy.data.node_groups.new(label, Panels.QianyiNodeTree)
    # The mesh stores a pattern UUID, not a Blender ID reference to its tree.
    # Without a user, saving drops the entire draft but leaves the 3D meshes.
    project.use_fake_user = True
    project.get_temp_data()
    project.get_default_fabric()
    return project


def normalize_sewing_color(color):
    """The RGB a sewing is drawn with.

    A caller (a script, an importer) can pass its own (r, g, b) or (r, g, b, a)
    tuple; without one the sewing gets a random but saturated color, so adjacent
    chains are told apart instead of every one of them being white.
    """
    if color is None:
        import colorsys

        r, g, b = colorsys.hsv_to_rgb(random.random(), 0.7, 1.0)
        return (r, g, b)
    values = [float(value) for value in color]
    if len(values) < 3:
        raise ValueError(f"sewing color needs at least three components, got {color!r}")
    return tuple(max(0.0, min(1.0, value)) for value in values[:3])


def edge_click_fraction(edge, point):
    """Where along an edge a point sits: 0.0 at its start, 1.0 at its end."""
    points = edge.render_points
    if points is None or len(points) < 2:
        return 0.0
    delta_x = points[:, 0] - float(point[0])
    delta_y = points[:, 1] - float(point[1])
    return float(np.argmin(delta_x * delta_x + delta_y * delta_y)) / (len(points) - 1)


def sewing_half_directions(edge1, point1, edge2, point2):
    """``(pos1, pos2, reverse)`` for both halves of a one-to-one sewing.

    Each click only says which of its edge's two ends is nearer. When both
    clicks are near the same end - both first or both second - both halves run
    from their edge's first point to its second and nothing is flipped. When
    the clicks are near different ends the second half is flipped: it runs from
    its second point back to its first.

    `reverse` is the flip: False follows the edge's vertex order, True walks
    against it. A flipped half is also the one that has to leave its edge
    through the second point, otherwise the section walk would go the long way
    round the pattern.
    """
    first_of_edge1 = edge_click_fraction(edge1, point1) < 0.5
    first_of_edge2 = edge_click_fraction(edge2, point2) < 0.5
    if first_of_edge1 == first_of_edge2:
        return (0.0, 1.0, False), (0.0, 1.0, False)
    return (0.0, 1.0, False), (1.0, 0.0, True)


def edge_point_at(edge, position):
    """The edge end a half-sewing position refers to."""
    points = edge.render_points
    if points is None or len(points) < 2:
        return (0.0, 0.0)
    return points[0] if position < 0.5 else points[-1]


class QianyiProject(bpy.types.NodeTree, ModelData):
    """ Qianyi Project for editor, a NodeTree"""
    bl_label = "Qianyi Project"
    bl_icon = 'FILE_SCRIPT'
    bl_idname = Panels.QianyiNodeTree

    patterns: bpy.props.CollectionProperty(
        type=Pattern,
        name="patterns",
        description="The patterns of this project",
    )

    sewings: bpy.props.CollectionProperty(
        type=Sewing,
        name="sewings",
        description="The sewings of this project",
    )
    fabrics: bpy.props.CollectionProperty(
        type=Fabric,
        name="fabrics",
        description="The fabrics of this project",
    )
    component_libraries: bpy.props.CollectionProperty(type=LibraryBinding)
    applied_sources: bpy.props.StringProperty(default="{}")
    library_scope: bpy.props.StringProperty(default="ALL")
    generators: bpy.props.CollectionProperty(
        type=PatternGenerator,
        name="generators",
        description="Parametric pattern generators of this project",
    )

    sketches: bpy.props.CollectionProperty(
        type=Sketch,
        name="sketches",
        description="The authored vector geometry of this project's patterns. One "
                    "Sketch is shared by every member of an instance chain.",
    )

    active_pattern_index: bpy.props.IntProperty(
        default=0,
        min=0,
        name="Active Pattern",
        description="The project editing",
        # update=update_active_pattern_index,
    )
    active_fabric_index: bpy.props.IntProperty(
        default=0,
        min=0,
        name="Active fabric",
        description="The project editing",
        # update=update_active_fabric_index,
    )
    active_generator_index: bpy.props.IntProperty(
        default=0,
        min=0,
        name="Active generator",
        description="The generator shown in the library panel",
    )
    library_filter: bpy.props.StringProperty(
        name="Search",
        default="",
        description="Filter the pattern library by name, category or description",
    )
    library_category: bpy.props.EnumProperty(
        name="Category",
        items=library_category_items,
        description="Show only components of this category",
    )
    library_component_id: bpy.props.StringProperty(
        name="Selected component",
        default="",
        description="Component shown in the library's detail area",
    )

    # Silhouette guide: objects projected into the pattern window as an
    # alignment background. Display only - nothing here is meshed, simulated or
    # written into the engine payload.
    show_silhouette: bpy.props.BoolProperty(
        name="Show Silhouette",
        description="Draw the silhouette of the collection below behind the "
                    "patterns of the pattern editor",
        default=False,
    )
    silhouette_collection: bpy.props.PointerProperty(
        type=bpy.types.Collection,
        name="Objects",
        description="Collection projected into the pattern window as an "
                    "alignment background (typically the body)",
    )
    silhouette_axis: bpy.props.EnumProperty(
        name="View",
        description="World axis the silhouette is projected along",
        items=[
            ('X', "Side (X)", "Project along X, so the body is seen from its side"),
            ('Y', "Front (Y)", "Project along Y, so the body is seen from the front"),
            ('Z', "Top (Z)", "Project along Z, so the body is seen from above"),
        ],
        default='Y',
    )
    silhouette_offset: bpy.props.FloatVectorProperty(
        name="Offset",
        description="Move the silhouette within the pattern window, in millimetres",
        size=2,
        default=(0.0, 0.0),
    )
    silhouette_color: bpy.props.FloatVectorProperty(
        name="Color",
        description="Colour the silhouette is drawn with",
        subtype='COLOR',
        size=3,
        default=(0.35, 0.35, 0.40),
        min=0.0,
        max=1.0,
    )
    silhouette_opacity: bpy.props.FloatProperty(
        name="Fill Opacity",
        description="Opacity of the filled silhouette",
        default=0.25,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
    )
    silhouette_show_mesh: bpy.props.BoolProperty(
        name="Mesh",
        description="Also draw the projected mesh edges over the fill",
        default=True,
    )
    silhouette_mesh_opacity: bpy.props.FloatProperty(
        name="Mesh Opacity",
        description="Opacity of the projected mesh edges",
        default=0.35,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
    )

    index: bpy.props.IntProperty(
        default=-1,
        description="The index of this node tree in the node tree list",
        name="Index",
    )

    selected_patterns: bpy.props.CollectionProperty(type=UuidType)
    selected_vertices: bpy.props.CollectionProperty(type=UuidType)
    selected_edges: bpy.props.CollectionProperty(type=UuidType)
    selected_sewings: bpy.props.CollectionProperty(type=UuidType)

    # def update(self):
    #     pass
    #
    def calc_all_sewings_sections(self):
        self.refresh_collection_uuid(self.sewings)
        # Start every recompute from fresh sections.
        #
        # The link id lives on the Section object, while the list those ids
        # index into (`Section.link_sections`) is cleared at the start of
        # calc_sewing_sections. Linking sections that still carry an id from
        # the previous run therefore fails: two sections that happen to share
        # an id raise "Sewing overlap!!!" even though the sewing is valid, and
        # different ids walk into the list that was just emptied. It also needs
        # the edge geometry (length, sampled points, sections) built, which a
        # freshly opened file or a just created pattern does not have yet -
        # that used to fail inside with a NoneType error. Marking the patterns
        # says their copies are stale, and the linking run builds each copy
        # here - which refreshes the Sketch's own stage first - so this is that
        # sequence for the sewings the editor is about to link.
        for pattern in self.sewing_patterns():
            pattern.need_sections = True
            # The copies the linking run is about to cut are built here, before
            # it starts: a rebuild in the middle of that run would leave the
            # halves it already linked pointing at pieces that are gone.
            pattern.ensure_sections()
        calc_sewing_sections(self.sewings)
        # A seam whose two sides the linking could not bring into step is flagged
        # here, with the patterns it joins: they build no mesh and a simulation
        # will not start while it stands.
        check_sewings(self)

    def sewing_patterns(self):
        """Every pattern the current sewings touch, each one once."""
        patterns = []
        seen = set()
        for sewing in self.sewings:
            for pattern in self.sewing_patterns_of(sewing):
                if pattern.global_uuid in seen:
                    continue
                seen.add(pattern.global_uuid)
                patterns.append(pattern)
        return patterns

    @property
    def active_pattern(self):
        """The pattern the pattern list is on, or None when there is none.

        The tools that need "which pattern is this about" read it here: selecting
        an element of a member of a chain makes that member active, so the pattern
        and the tool always talk about the same one.
        """
        index = int(self.active_pattern_index)
        if 0 <= index < len(self.patterns):
            return self.patterns[index]
        return None

    def set_active_pattern(self, pattern) -> bool:
        """Make one pattern the active one; False when it is not in the project."""
        if pattern is None:
            return False
        for index, candidate in enumerate(self.patterns):  # loop: one per pattern
            if candidate.global_uuid == pattern.global_uuid:
                self.active_pattern_index = index
                return True
        return False

    def calc_sewings_sections(self, sewings):
        # Component walks return a set. Establish cuts in the same order
        # during an incremental update and a full project rebuild.
        if isinstance(sewings, set):
            sewings = [seam for seam in self.sewings if seam in sewings]
        if sewings:
            calc_sewing_sections(sewings)
        check_sewings(self)

    def get_default_fabric(self):
        if len(self.fabrics) < 1:
            # ModelData.name shadows the native ID name. Directly created
            # trees also need a key for lookup after saving and reopening.
            if not self.name:
                self.name = get_unique_name(bpy.data.node_groups.keys(), self.name_full)
            fabric = self.fabrics.add()
            # The fabric is named by uuid wherever a pattern refers to it, so it
            # gets its identity as soon as it exists.
            fabric.get_temp_data()
            fabric.name = "Default Fabric"
            self.refresh_collection_uuid(self.fabrics)
        return self.fabrics[0]

    def clear_temp_data(self):
        self.initialized = False

    def update_all(self, forced=False):
        if not self.initialized or forced:
            for p in self.patterns:
                f = p.fabric
            self.initialized = True
        # for p in self.patterns:
        #     p.mark_geometry_changed()

    def get_selected_objects_by_mode(self, mode, submode=None, strict=True):
        """Every object selected in `mode`, whatever mode the editor is in.

        The selection is kept per mode, so a caller that asks for a mode other
        than the current one gets the elements that mode left selected - which
        is what lets a selection outlive a mode switch. `submode` only narrows
        the edge mode further; leaving it out returns its edges and vertices.

        Editing callers can clear a stale selection. Drawing uses the tolerant
        lookup and never changes a selection.
        """
        if mode == "PATTERN":
            uuids = [entry.uuid for entry in self.selected_patterns]
        elif mode == "EDGE":
            if submode not in (None, "EDGE_VERTEX"):
                return []
            uuids = [entry.uuid for entry in self.selected_edges]
            for entry in self.selected_vertices:  # loop: one RNA read per item
                uuids.append(entry.uuid)
        elif mode == "SEWING":
            uuids = [entry.uuid for entry in self.selected_sewings]
        else:
            return []
        if not uuids:
            return []
        if mode == "PATTERN":
            # RNA can fault in native code even on a UUID read from a deleted row.
            # Preserve click order but only return wrappers from the current collection.
            live = {p.global_uuid: p for p in self.patterns if p.global_uuid != -1}
            if all(uid in live for uid in uuids):
                return [live[uid] for uid in uuids]
            if strict:
                self.selected_patterns.clear()
            return []
        selected_objects = []
        for uuid in uuids:  # loop: one identity lookup per selected element
            obj = global_data.get_obj_by_uuid(uuid, check_uuid=strict)
            if obj is not None:
                selected_objects.append(obj)
            else:
                if strict:
                    self.clear_selected_objects_by_mode(mode)
                return []
        return selected_objects

    def forget_selected(self, uuids) -> int:
        """Drop these identities from every selection this project keeps.

        A command that removes an element leaves the selection naming it: the
        element is gone, so nothing can be drawn for it and every reader of the
        selection has to skip it. Saying which identities went is the removal's
        own business, and this is how it says it. Returns how many entries went.
        """
        gone = {int(uuid_value) for uuid_value in uuids}
        dropped = 0
        for collection in (self.selected_vertices, self.selected_edges,
                           self.selected_patterns, self.selected_sewings):
            # loop: one entry per selected identity of this collection
            indexes = [index for index, entry in enumerate(collection)
                       if int(entry.uuid) in gone]
            for index in sorted(indexes, reverse=True):  # loop: RNA removes per item
                collection.remove(index)
                dropped += 1
        return dropped

    def clear_selected_objects_by_mode(self, mode):
        if mode == "PATTERN":
            self.selected_patterns.clear()
        elif mode == "EDGE":
            self.selected_edges.clear()
            self.selected_vertices.clear()
        elif mode == "SEWING":
            self.selected_sewings.clear()

    def add_sewing(self, side1_line1, side1_pos1, side1_line2, side1_pos2, side1_reverse,
                   side2_line1, side2_pos1, side2_line2, side2_pos2, side2_reverse, update=True,
                   color=None, pattern1=None, pattern2=None):
        """Add a one-run seam; the argument order is the editor's own.

        `pattern1` / `pattern2` name the patterns it is made on.

        The edges alone cannot say that: one edge serves every member of its
        instance chain. A caller that does not name a pattern gets the one that
        owns the edge's Sketch - the chain's first member - and that is what the
        seam records; a caller making a seam on a copy names that copy.
        """
        return self.add_sewing_spans(
            [(side1_line1, side1_pos1, side1_line2, side1_pos2, side1_reverse)],
            [(side2_line1, side2_pos1, side2_line2, side2_pos2, side2_reverse)],
            update=update, color=color, pattern1=pattern1, pattern2=pattern2)

    def add_sewing_spans(self, side1, side2, update=True, color=None,
                         pattern1=None, pattern2=None):
        """Add one sewing from the drawn runs of each side, in drawing order.

        Each entry is ``(line1, pos1, line2, pos2, reverse)``: one run of a chain
        on one pattern. A side with one entry is the seam the click-based tool
        makes; a side with several is a many-to-many seam - a long edge sewn to
        several short ones - and the runs of one side all lie on one pattern, so
        the seam still joins exactly two patterns.
        """
        sw = self._append_sewing(side1, side2, color, pattern1, pattern2)
        if sw is None:
            return None
        return self._finish_sewing(sw, update)

    def _append_sewing(self, side1, side2, color, pattern1, pattern2):
        """Validate both runs and append a seam without linking the graph yet."""
        if not side1 or not side2:
            self.last_sewing_error = "a seam needs at least one drawn run on each side"
            return None

        def edge_of(line):
            if isinstance(line, int):
                return global_data.get_obj_by_uuid(line, check_uuid=False)
            return line

        if pattern1 is None:
            pattern1 = owner_pattern(edge_of(side1[0][0]))
        if pattern2 is None:
            pattern2 = owner_pattern(edge_of(side2[0][0]))
        if pattern1 is None or pattern2 is None:
            self.last_sewing_error = ("a seam needs the pattern of each side, and "
                                      "these edges name none")
            return None
        resolved = []
        for pattern, runs in ((pattern1, side1), (pattern2, side2)):
            entries = []
            for run in runs:
                line1, line2 = edge_of(run[0]), edge_of(run[2])
                error = _span_error(pattern, line1, line2)
                if error:
                    self.last_sewing_error = error
                    return None
                entries.append((line1, run[1], line2, run[3], run[4]))
            resolved.append(entries)
        self.last_sewing_error = ""
        sw = self.sewings.add()
        for side_object, runs in zip((sw.side1, sw.side2), resolved):
            for run in runs:
                side_object.add_span(*run)
        sw.side1.pattern_uuid = pattern1.global_uuid
        sw.side2.pattern_uuid = pattern2.global_uuid
        sw.color = normalize_sewing_color(color)
        return sw

    def _finish_sewing(self, sw, update):
        if update:
            try:
                # Every pattern a sewing touches has its copy built here, before
                # the linking run reads pieces: a copy that was marked but never
                # rebuilt still holds pieces whose edge an earlier edit replaced,
                # and the run walks every sewing, not only this one. The meshes
                # are not rebuilt: a seam edit meshes nothing.
                self.calc_all_sewings_sections()
                sw.update()
            except Exception as e:
                console.warning("Failed to add sewing: ", e)
                patterns = self.sewing_patterns_of(sw)
                sw.forget_identity()
                self.sewings.remove(len(self.sewings) - 1)
                self.refresh_collection_uuid(self.sewings)
                # The linker may have cut existing partners before finding
                # an overlap. Removing the RNA entry alone leaves those cuts.
                self.sewings_changed(patterns, mark_pending=False)
                # Keep the reason: the add-sewing operator used to show
                # "sewing overlap!" for every failure, which hid a missing
                # section, a missing edge length and a real overlap behind the
                # same message.
                self.last_sewing_error = str(e)
                return None
        self.refresh_collection_uuid(self.sewings)
        sw.pattern1.update_connected_pattern_sewing_state()
        return sw

    @staticmethod
    def sewing_patterns_of(sewing):
        """The patterns a sewing joins, in a stable order."""
        patterns = []
        for side in (sewing.side1, sewing.side2):
            # The pattern the side was made on, by identity: a side whose pattern an
            # editor removed reads back as None.
            pattern = side.pattern
            if pattern is not None and pattern not in patterns:
                patterns.append(pattern)
        return patterns

    def add_sewing1to1(self, edge1, edge2, reverse=False, color=None,
                       pattern1=None, pattern2=None):
        return self.add_sewing_spans(_whole_edge(edge1), _whole_edge(edge2, reverse),
                                     color=color, pattern1=pattern1, pattern2=pattern2)

    def add_component_seams(self, pairs):
        """Link a generator's new seam set once, in declaration order."""
        if not pairs:
            return 0
        start = len(self.sewings)
        touched = set()
        try:
            for first, a, second, b, reverse in pairs:
                sw = self._append_sewing(_whole_edge(a), _whole_edge(b, reverse),
                                         None, first, second)
                if sw is not None:
                    touched.update((first, second))
            if touched:
                self.refresh_collection_uuid(self.sewings)
                self.sewings_changed(touched)
                # Fetch fresh RNA wrappers after all collection appends.
                for i in range(start, len(self.sewings)):
                    self.sewings[i].update()
            return len(self.sewings) - start
        except Exception as error:
            # An overlapping run may already have split sections. Restore the
            # graph before retrying one at a time, so valid siblings survive.
            console.warning("Retrying component seams individually: ", error)
            for i in range(len(self.sewings) - 1, start - 1, -1):
                self.sewings[i].forget_identity()
                self.sewings.remove(i)
            self.refresh_collection_uuid(self.sewings)
            if touched:
                self.sewings_changed(touched, mark_pending=False)
        return sum(self.add_sewing1to1(a, b, reverse=reverse,
                                      pattern1=first, pattern2=second) is not None
                   for first, a, second, b, reverse in pairs)

    def add_sewing1to1_from_points(self, edge1, point1, edge2, point2, color=None,
                                   pattern1=None, pattern2=None):
        """One-to-one sewing whose direction follows where the edges were clicked.

        `point1` / `point2` are the click positions in the pattern space of
        their edge. Clicks near the same end of both edges keep the original
        pairing; clicks near different ends flip the second half - which is the
        only way this editor can express the two stitch directions. The patterns
        the clicks were made on are passed with them, because the edges do not
        say which member of an instance chain a seam belongs to.
        """
        first_half, second_half = sewing_half_directions(edge1, point1, edge2, point2)
        return self.add_sewing(edge1, first_half[0], edge1, first_half[1], first_half[2],
                               edge2, second_half[0], edge2, second_half[1], second_half[2],
                               color=color, pattern1=pattern1, pattern2=pattern2)

    # ------------------------------------------------------- seam run editing

    def add_sewing_span(self, index, side, line1, pos1, line2, pos2, reverse=False):
        """Append one drawn run to a side of a seam and re-run its mapping.

        `side` is 1 or 2. The run is appended after the ones already there, which
        is the order the side is stitched in; the report says how many stitch
        pairs the mapping has now and how many that changed.
        """
        sewing, side_object = self._sewing_side(index, side)
        if sewing is None:
            return {"action": "add", "seam": int(index), "error": self.last_sewing_error}
        error = _span_error(side_object.pattern, line1, line2)
        if error:
            return {"action": "add", "seam": int(index), "error": error}
        return self._change_span(sewing, side_object, "add",
                                 lambda: side_object.add_span(line1, pos1, line2, pos2, reverse))

    def move_sewing_span(self, index, side, span_index, offset):
        """Move one drawn run of a side earlier or later in the stitching order."""
        sewing, side_object = self._sewing_side(index, side)
        if sewing is None:
            return {"action": "move", "seam": int(index), "error": self.last_sewing_error}
        spans = side_object.spans
        if not 0 <= int(span_index) < len(spans):
            return {"action": "move", "seam": int(index),
                    "error": f"that side has {len(spans)} drawn run(s)"}
        target = int(span_index) + int(offset)
        if not 0 <= target < len(spans) or target == int(span_index):
            return {"action": "move", "seam": int(index),
                    "error": f"there is no run at {target}"}
        return self._change_span(sewing, side_object, "move",
                                 lambda: spans.move(int(span_index), target))

    def remove_sewing_span(self, index, side, span_index):
        """Drop one drawn run from a side of a seam and re-run its mapping.

        A side left with no run is not silently stitched with nothing: the seam
        keeps existing, the guard reports it as incomplete, and the report names
        the side that is empty.
        """
        sewing, side_object = self._sewing_side(index, side)
        if sewing is None:
            return {"action": "remove", "seam": int(index), "error": self.last_sewing_error}
        spans = side_object.spans
        if not 0 <= int(span_index) < len(spans):
            return {"action": "remove", "seam": int(index),
                    "error": f"that side has {len(spans)} drawn run(s)"}
        return self._change_span(sewing, side_object, "remove",
                                 lambda: spans.remove(int(span_index)))

    def _sewing_side(self, index, side):
        """The seam at `index` and the named side of it, or (None, None)."""
        index = int(index)
        if not 0 <= index < len(self.sewings):
            self.last_sewing_error = f"the project has {len(self.sewings)} sewings"
            return None, None
        sewing = self.sewings[index]
        if int(side) == 1:
            return sewing, sewing.side1
        if int(side) == 2:
            return sewing, sewing.side2
        self.last_sewing_error = f"a seam side is 1 or 2, got {side}"
        return None, None

    @staticmethod
    def _stitch_count(sewing):
        """The stitch pairs a seam has now, or None when it cannot be walked."""
        try:
            return int(len(sewing.get_stitch_data()["stitches"]))
        except Exception:
            return None

    def _change_span(self, sewing, side, action, edit) -> dict:
        """Relink a single edit or restore the original runs and sampling grid."""
        patterns = self.sewing_patterns_of(sewing)
        before = self._stitch_count(sewing)
        original = [(s.line1_uuid, s.pos1, s.line2_uuid, s.pos2, s.reverse) for s in side.spans]
        try:
            edit()
            self.sewings_changed(patterns)
        except Exception:
            side.spans.clear()
            for data in original:
                span = side.spans.add()
                span.line1_uuid, span.pos1, span.line2_uuid, span.pos2, span.reverse = data
            self.sewings_changed(patterns, mark_pending=False)
            raise
        after = self._stitch_count(sewing)
        return {"action": action, "seam": sewing.get_index(),
                "spans": [len(sewing.side1.spans), len(sewing.side2.spans)],
                "stitch_count": after,
                "changed": None if before is None or after is None else after - before,
                "error": sewing.stitch_error}

    def rebuild_pending_meshes(self, force_all=False, *, restore_saved=()):
        """Synchronize connected sampling grids before any consumer reads mesh indices."""
        if force_all:
            for pattern in self.patterns:  # Explicit refresh also retries refused meshes.
                pattern.mark_geometry_changed()
            self.calc_all_sewings_sections()
            _rebuild_panels(self.patterns)
            return

        visited = set()
        for pattern in self.patterns:  # One walk per pending component.
            if pattern in visited or not pattern.mesh_pending:
                continue
            connected, seams = pattern.get_connected_patterns_and_sewings()
            visited.update(connected)
            for member in connected:  # Recreate each member's private sections before linking.
                if member.mesh_error and not member.sewing_error:
                    member.mark_shape_changed()
                member.need_sections = True
                member.ensure_sections()
            self.calc_sewings_sections(seams)
            rebuild = []
            for member in connected:  # Each object has its own mesh and sampling resolution.
                # Compare against the grid actually meshed, not the fresh unlinked copy.
                if (member.mesh_object is not None and not member.is_invalid
                        and member.meshed_grid == section_grid(member)):
                    member.calc_mesh_edge_points()
                    member.mesh_pending = False
                else:
                    rebuild.append(member)
                    continue
                member.need_sewing_update = member.is_invalid
            _rebuild_panels(rebuild, restore_saved)
        if visited and global_data.renderers_enabled:
            # A new pairing can use the old triangles but still needs new connectors.
            from ..gizmos import view3d_overlay
            view3d_overlay.invalidate()

    def prepare_pattern_meshes(self):
        # Session-only stitch walks are absent after loading a file or undo.
        restore_saved = set()
        for pattern in self.sewing_patterns():  # Recreate linked samples before consuming indices.
            if pattern.need_sewing_update:
                # A missing walk alone does not invalidate the stored triangulation.
                # Pending edits and manual rebuilds still take the normal path.
                if not pattern.mesh_pending and pattern.meshed_grid is None:
                    restore_saved.add(pattern)
                pattern.mesh_pending = True
        self.rebuild_pending_meshes(restore_saved=restore_saved)
        for pattern in self.patterns:  # Never send stale mesh indices to the solver.
            if pattern.mesh_pending or pattern.is_invalid or pattern.mesh_object is None:
                raise ValueError(f"{pattern.name}: {pattern.mesh_error or 'mesh is not ready'}")

    def setup_sewings_for_simulation(self):
        self.prepare_pattern_meshes()
        return [sewing.get_stitch_data() for sewing in self.sewings]

    def update_edge_finder(self):
        edge_points = []
        edge_point_sizes = []
        matrices = []
        layout = []
        for index, pattern in enumerate(self.patterns):  # loop: one pattern per step
            try:
                matrix = np.array(pattern.calc_matrix())
                groups = pattern.edge_finder_groups()
            except Exception:
                # A pattern that cannot answer for its geometry is left out of the
                # snapshot: there is nothing on it a pointer could snap to.
                continue
            for key, points, sizes in groups:  # loop: one chain
                edge_points.append(points)
                edge_point_sizes.append(len(points))
                matrices.append(matrix)
                # The layout describes what went in, taken from the groups
                # themselves: recomputing it would let the snapshot and its own
                # description disagree, and a snapshot that describes itself as
                # current while holding nothing is one no tool can read.
                layout.append((index, int(pattern.global_uuid), key, sizes))
        # What the engine is handed is one size per group, in order: it builds the
        # group offsets itself, and a cumulative array read as sizes would splice
        # every group after the first into the one before it. What the snap's
        # answer is read against is the cumulative ends of those same groups.
        group_sizes = np.array(edge_point_sizes, dtype=np.int32)
        self.edge_point_sizes = np.cumsum(group_sizes)
        # A group of S points is S - 1 edges - the engine chains neighbouring
        # points and closes nothing - and the answer names an edge counted over
        # every group, so which group it belongs to is read from these.
        self.edge_group_edges = np.cumsum(np.maximum(group_sizes - 1, 0))
        # What this snapshot was taken from, per chain: the offsets the snap
        # reports are indices into these arrays, and a chain that grew an edge - or
        # split one into two - has an array they do not fit. `live_edge_finder_layout`
        # answers the same thing for the geometry as it is now, and the two are
        # what `edge_finder_is_current` compares.
        self.edge_finder_layout = tuple(layout)
        if edge_points:
            self.edge_points = np.concatenate(edge_points, dtype=np.float32)
            matrices = np.concatenate(matrices, dtype=np.float32)
        else:
            self.edge_points = np.zeros((0, 2), dtype=np.float32)
            matrices = np.zeros((0, 16), dtype=np.float32)
        from Qianyi_DP import pattern_helper
        pattern_helper.update_edges(self.edge_points, group_sizes, matrices)

    def live_edge_finder_layout(self) -> tuple:
        """What the snapshot should hold for the geometry as it is now.

        One entry per chain the finder is fed - a pattern's outline, then each of
        its internal lines - with the pattern it belongs to, the chain's key and
        how many points each of its edges contributes. Comparing this with the
        snapshot's own layout is what says whether a snap's index still describes
        the geometry it was taken from.
        """
        entries = []
        for index, pattern in enumerate(self.patterns):  # loop: one pattern per step
            try:
                for key in (None, *range(len(pattern.internal_lines))):  # loop: one chain
                    counts = chain_sample_counts(pattern, key)
                    if not any(counts):
                        continue
                    entries.append((index, int(pattern.global_uuid), key, counts))
            except Exception:
                # Same as above: a pattern the counts cannot be taken from is not
                # one the snapshot describes, so it takes no part in it.
                continue
        return tuple(entries)

    def clear_edge_finder(self):
        self.edge_points = None
        self.edge_point_sizes = None
        self.edge_group_edges = None
        self.edge_finder_layout = None
        self.nearest_point = None
        self.nearest_group = None

    def edge_finder_is_current(self) -> bool:
        """Whether the edge finder's snapshot still describes the patterns.

        The snapshot is a flat array of every chain's points - each pattern's
        outline, then its internal lines - and the snap's answer is an index into
        it. An edit that added or removed an edge makes those indices describe a
        shape the chains no longer have, so the snapshot is compared against the
        chains before it is read.
        """
        layout = getattr(self, "edge_finder_layout", None)
        if self.edge_points is None or layout is None:
            return False
        try:
            return tuple(layout) == self.live_edge_finder_layout()
        except Exception:
            # A chain that cannot answer for its samples is not one the snapshot
            # can be read against: the finder is rebuilt.
            return False

    def find_nearest_point_on_edge(self, query_point):
        if self.edge_points is None:
            self.update_edge_finder()
        from Qianyi_DP import pattern_helper
        res = pattern_helper.find_nearest_edge(query_point)
        index = int(res['res_index'])
        weight = float(res['res_weight'])
        self.query_point = query_point
        if self.edge_points is None or len(self.edge_points) == 0:
            self.nearest_point = None
            self.nearest_pattern = None
            self.nearest_group = None
            return
        if index < 0:
            self.nearest_point = None
            self.nearest_pattern = None
            self.nearest_group = None
            return
        # Which chain the answer belongs to: it names an edge, and the edges of
        # every group are counted one after another, so the group is the number of
        # edge ends at or before it. Inside a group the edge's own number is the
        # offset of the point it starts from - the points are chained neighbour to
        # neighbour - and the points of the groups are counted the same way.
        group = int(np.searchsorted(self.edge_group_edges, index, side='right'))
        group = max(0, min(group, len(self.edge_group_edges) - 1))
        group_edge_start = 0 if group == 0 else int(self.edge_group_edges[group - 1])
        group_point_start = 0 if group == 0 else int(self.edge_point_sizes[group - 1])
        offset = index - group_edge_start
        point_index = group_point_start + offset
        self.nearest_group = group
        self.edge_point_offset = offset
        self.nearest_pattern = int(self.edge_finder_layout[group][0])
        self.nearest_point = (self.edge_points[point_index] * (1 - weight)
                              + self.edge_points[point_index + 1] * weight)

    def get_nearest_point_data(self):
        """Where the snap is: the pattern, its edge, the point and the fraction.

        The numbers come from the edge finder's snapshot, which carries every
        pattern's outline and its internal lines as well. A chain edited since that
        snapshot has edges its offsets were never taken over - reading them against
        the chain the geometry has now is what raised a KeyError - so the snapshot
        is checked against the geometry, and rebuilt from the pointer that asked for
        it when it is out of date. The edge answers which chain it belongs to
        (`chain_of_edge`), so a caller that writes into it writes into the line the
        snap was made on.
        """
        if not self.edge_finder_is_current():
            self.clear_edge_finder()
            self.update_edge_finder()
            if self.query_point is not None:
                self.find_nearest_point_on_edge(self.query_point)
        layout = getattr(self, "edge_finder_layout", None)
        group = getattr(self, "nearest_group", None)
        if (layout is None or group is None or self.nearest_point is None
                or not 0 <= int(group) < len(layout)):
            raise ValueError("the snap names no chain in the project")
        pattern_index, _uuid_value, key, sizes = layout[int(group)]
        if not 0 <= int(pattern_index) < len(self.patterns):
            raise ValueError("the snap names a pattern that is not in the project")
        pattern: Pattern = self.patterns[int(pattern_index)]
        # The samples are the ones the snapshot used, taken from the Sketch again
        # if this chain was marked since.
        pattern.ensure_sections()
        edges = pattern.edges if key is None else pattern.internal_lines[key].edges
        starts = np.concatenate(([0], np.cumsum(np.asarray(sizes, dtype=np.int64))))
        offset = int(self.edge_point_offset)
        edge_index = int(np.searchsorted(starts, offset, side='right') - 1)
        if not 0 <= edge_index < len(edges):
            raise ValueError("the snap does not land on an edge of the chain it names")
        edge = edges[edge_index]
        edge_points = np.asarray(pattern.sample_points[(key, edge_index)], dtype=np.float32)
        point_index = max(0, min(offset - int(starts[edge_index]), len(edge_points) - 2))
        point_start = edge_points[point_index]
        pts = edge_points[:point_index + 1]
        length = (np.sum(np.linalg.norm(pts[1:] - pts[:-1], axis=1)) +
                  np.linalg.norm(self.nearest_point - point_start))
        edge_length = float(edge.length or 0.0)
        t = min(max(length / edge_length, 0.0), 1.0) if edge_length > 0.0 else 0.0
        return pattern, edge, self.nearest_point, t

    def add_pattern(self, sketch=None):
        """Add one pattern, taking `sketch` as its geometry or a new one."""
        p = self.patterns.add()
        # Give it its identity before anything names it: the Sketch it takes is
        # owned by this pattern, and that is a uuid reference.
        p.get_temp_data()
        self.refresh_collection_uuid(self.patterns)
        name = f"pattern_{len(self.patterns):03d}"
        p.name = get_unique_name(self.patterns, name)
        # A pattern starts with a Sketch of its own; a copy is handed its source's
        # instead, so no Sketch is made and thrown away.
        p.sketch = sketch if sketch is not None else self.add_sketch(owner=p)
        if sketch is not None and sketch.owner is None:
            sketch.owner = p
        return p

    def add_sketch(self, owner=None) -> Sketch:
        """Add one Sketch, optionally owned by a pattern, and return it."""
        sketch = self.sketches.add()
        sketch.get_temp_data()
        self.refresh_collection_uuid(self.sketches)
        sketch.name = f"sketch_{len(self.sketches):03d}"
        sketch.owner = owner
        return sketch

    def drop_spans_on_edges(self, removed):
        """Remove only runs whose endpoint identity was lost, then relink once."""
        if not removed:
            return []
        dropped, affected = [], []
        for index, seam in enumerate(self.sewings):  # One RNA seam per step.
            for number, side in enumerate(seam.sides, 1):
                # Remove backwards so every reported index refers to the original list.
                for k in reversed(range(len(side.spans))):
                    span = side.spans[k]
                    if span.line1_uuid in removed or span.line2_uuid in removed:
                        side.spans.remove(k)
                        dropped.append(f"seam {index + 1}, side {number}, span {k + 1}")
                        seam.need_render_update = True
                        if seam not in affected:
                            affected.append(seam)
        if affected:
            self.sewings_changed(self.patterns_of(affected))
            console.warning("Removed sewing spans: " + "; ".join(dropped))
        return dropped

    def remove_impacted_sewings(self):
        """Remove explicitly flagged whole seams. Geometry edits prune spans instead."""
        indexes = [sewing.get_index() for sewing in self.sewings if sewing.impacted]
        patterns = self.patterns_of(sewing for sewing in self.sewings if sewing.impacted)
        for sewing in self.sewings:
            # loop: one seam that is going per step, before any of them goes
            if sewing.impacted:
                sewing.forget_identity()
        for index in sorted(indexes, reverse=True):
            self.sewings.remove(index)
        if indexes:
            self.refresh_collection_uuid(self.sewings)
            self.selected_sewings.clear()
            self.sewings_changed(patterns)
        return len(indexes)

    def remove_sewing(self, index) -> None:
        """Drop one sewing, by its index in the project's list."""
        sewing = self.sewings[int(index)]
        patterns = self.patterns_of([sewing])
        sewing.forget_identity()
        self.sewings.remove(int(index))
        self.refresh_collection_uuid(self.sewings)
        self.sewings_changed(patterns)

    @staticmethod
    def patterns_of(sewings) -> list:
        """The patterns a set of sewings is made on, each one once.

        A caller that is about to remove a seam reads this first: after the
        removal the seam's own patterns cannot be asked for any more.
        """
        patterns = []
        for sewing in sewings:  # loop: one seam's two sides per entry
            for pattern in (sewing.pattern1, sewing.pattern2):
                if pattern is not None and pattern not in patterns:
                    patterns.append(pattern)
        return patterns

    def sewings_changed(self, patterns=None, *, mark_pending=True) -> None:
        """The seam graph changed around `patterns`: link that component again.

        Dropping a seam leaves two things behind: the cuts it made on the
        patterns' own copies of the section stage, and a linking table that answers about a
        graph that is no longer there. Both are rebuilt for the component the
        changed patterns are in - `get_connected_patterns_and_sewings` answers the
        patterns and the seams a change can reach, which is the same walk the mesh
        path uses, so a seam edit never relinking the whole project.

        The patterns are left marked (`need_sewing_update`): their meshes were built
        from the pieces this run has just replaced, and the consumer that needs
        them - the mesh operator, or a simulation start - rebuilds them and then
        clears the mark. `patterns=None` means the caller does not know which
        patterns moved, and every seam pattern is taken.
        """
        if patterns is None:
            patterns = self.sewing_patterns()
        component, involved = set(), set()
        for pattern in patterns:  # loop: one changed pattern per walk
            if pattern is None or pattern in component:
                continue
            reached, seams = pattern.get_connected_patterns_and_sewings()
            component.update(reached)
            involved.update(seams)
        # The component is already known. Do not walk the graph once per member.
        if global_data.renderers_enabled:
            from ..gizmos import view3d_overlay
            view3d_overlay.invalidate()
        for sewing in involved:  # Invalidate each seam's two-dimensional preview.
            sewing.need_render_update = True
        for pattern in component:  # One private copy per pattern.
            pattern.need_sections = True
            # The copy has to be in place before the linking run reads it: it is
            # this pattern's own, cloned from the Sketch as the Sketch is now.
            pattern.ensure_sections()
        self.calc_sewings_sections(involved)
        # Publish pending work only after linking succeeds. A refused edit
        # restores its previous sections without making the mesh stale.
        if mark_pending:
            for pattern in component:
                pattern.need_render_update = True
                pattern.mesh_pending = True
                pattern.need_sewing_update = True

    def remove_patterns(self, patterns_to_delete, expand_groups=True):
        if not patterns_to_delete:
            return
        if expand_groups:
            patterns_to_delete = self._expand_pattern_groups(patterns_to_delete)

        removed = {p.global_uuid for p in patterns_to_delete}
        rows = [i for i, p in enumerate(self.patterns) if p.global_uuid in removed]
        if not rows:
            return
        # Both the picking texture and the hover can still name a row that will
        # move or disappear. Retire them before Blender unlinks the first object.
        manager = global_data.temp_draw_manager
        if manager is not None:
            manager.clear()
            manager.reset_document()
            manager.id_texture = None
        for scene in bpy.data.scenes:  # Only initialized scenes can hold a hover.
            if scene.is_editable and hasattr(scene, "qmyi") and scene.qmyi.global_idx >= 0:
                scene.qmyi.set_hover_object(None)
        self.clear_edge_finder()
        self.nearest_pattern = None
        active = self.active_pattern
        active_id = active.global_uuid if active is not None else None

        surviving = {p.global_uuid for p in self.patterns} - removed
        retired = set(removed)
        dropped, remaining = [], set()
        for index, seam in enumerate(self.sewings):  # Check live owners without dereferencing cached rows.
            ids = {side.pattern_uuid for side in seam.sides}
            if len(seam.sides) != 2 or not ids.issubset(surviving):
                dropped.append(index)
                remaining.update(ids & surviving)
                retired.update(side.global_uuid for side in seam.sides)
                seam.forget_identity()
        self.forget_selected(retired)
        for i in reversed(dropped):  # Blender compacts the collection after each removal.
            self.sewings.remove(i)
        self.refresh_collection_uuid(self.sewings)

        for i in reversed(rows):  # Never read selected wrappers after removing a sibling.
            pattern = self.patterns[i]
            mesh_object = pattern.mesh_object
            if mesh_object is not None:
                bpy.data.objects.remove(mesh_object)
            pattern.forget_uuid()
            self.patterns.remove(i)

        self.refresh_patterns()
        self.remove_orphan_sketches()
        from .model_data import refresh_all_uuids
        refresh_all_uuids()
        self.active_pattern_index = next(
            (i for i, p in enumerate(self.patterns) if p.global_uuid == active_id),
            min(self.active_pattern_index, max(0, len(self.patterns) - 1)))
        for member in self.patterns:  # Reassign ownership when the original instance was removed.
            if member.sketch is not None and member.sketch.owner_uuid in removed:
                member.sketch.owner = member
        if remaining:
            self.sewings_changed([p for p in self.patterns if p.global_uuid in remaining])

    def remove_orphan_sketches(self) -> int:
        """Retire a sketch's entire RNA subtree only when its last reader leaves."""
        used = {pattern.sketch_uuid for pattern in self.patterns}
        drop = [i for i, sketch in enumerate(self.sketches) if sketch.global_uuid not in used]
        gone = set()
        for index in reversed(drop):  # Each sketch owns separate Blender collections.
            sketch = self.sketches[index]
            edges = sketch.all_edges()
            items = [sketch, *sketch.vertices, *sketch.internal_lines, *edges]
            for edge in edges:  # Handles and spline controls are separate selectable IDs.
                items.extend(edge.handles)
                items.extend(edge.spline_points)
            for item in items:  # Drop references while all RNA pointers are still valid.
                gone.add(item.global_uuid)
                # Retired curves otherwise retain sampled arrays and GPU batches indefinitely.
                idx = item.global_idx
                if 0 <= idx < len(global_data.temp_data):
                    slot = global_data.temp_data[idx]
                    if slot.get("uuid") == item.global_uuid:
                        slot.clear()
                item.forget_uuid()
            self.sketches.remove(index)
        if drop:
            self.forget_selected(gone)
            self.refresh_collection_uuid(self.sketches)
        return len(drop)

    def _expand_pattern_groups(self, patterns_to_delete):
        """Deleting one pattern of a generator deletes the whole group.

        A generated pattern is not a standalone object: its siblings and the
        generator that produced them are one unit, so removing any of them
        removes the unit.
        """
        expanded = list(patterns_to_delete)
        seen = {p.global_uuid for p in expanded}
        generators_to_remove = []
        for pattern in patterns_to_delete:
            generator = generator_of_pattern(self, pattern)
            if generator is None or generator in generators_to_remove:
                continue
            generators_to_remove.append(generator)
            for output in generator.outputs:
                if output.pattern_uuid == -1:
                    continue
                sibling = global_data.get_obj_by_uuid(output.pattern_uuid, check_uuid=False)
                # A copy of a generated pattern belongs to the same group.
                for member in sibling.sketch_members() if sibling is not None else ():
                    if member.global_uuid not in seen:
                        expanded.append(member)
                        seen.add(member.global_uuid)

        if generators_to_remove:
            indices = sorted((generator.get_index() for generator in generators_to_remove
                              if generator.get_index() is not None), reverse=True)
            for index in indices:
                if 0 <= index < len(self.generators):
                    self.generators[index].forget_uuid()
                    self.generators.remove(index)
            refresh_generators(self)
            self.active_generator_index = max(
                0, min(self.active_generator_index, len(self.generators) - 1))
        return expanded

    def refresh_patterns(self):
        self.refresh_collection_uuid(self.patterns)
        for p in self.patterns:
            p.clear_temp_data()
        refresh_generators(self)


define_temp_prop(QianyiProject, "rest_revision", 0)
define_temp_prop(QianyiProject, "initialized", False)
define_temp_prop(QianyiProject, "edge_points", None)
define_temp_prop(QianyiProject, "edge_point_sizes", None)
define_temp_prop(QianyiProject, "edge_group_edges", None)
define_temp_prop(QianyiProject, "nearest_point", None)
define_temp_prop(QianyiProject, "query_point", None)
define_temp_prop(QianyiProject, "nearest_pattern", None)
define_temp_prop(QianyiProject, "edge_point_offset", None)
define_temp_prop(QianyiProject, "nearest_group", None)
define_temp_prop(QianyiProject, "edge_finder_layout", None)
define_temp_prop(QianyiProject, "selected_sewing_edge1", None)
define_temp_prop(QianyiProject, "selected_sewing_point1", None)
# The pattern the first click was made on. An edge serves its whole instance
# chain, so the edge alone does not say which member a seam is made on.
define_temp_prop(QianyiProject, "selected_sewing_pattern1", None)
define_temp_prop(QianyiProject, "last_sewing_error", "")

# The free-sewing tool's first half, waiting for the pattern it joins: the pattern's
# uuid, the distance around its outline the drag started at, and how far it ran
# (a negative run went the other way round). It is the gesture's own state, so it
# lives on the project the way the fan's two points do - the two halves are two
# operator runs, and the view stays usable between them.
define_temp_prop(QianyiProject, "sewing_free_half", None)
# What the many-to-many sewing tool is holding: the side being drawn, its
# pattern and the runs drawn for it so far, in drawing order.
define_temp_prop(QianyiProject, "sewing_m2n", None)
# The fan tool's gesture, built one click at a time: the pivot, then the target,
# then the click that opens the angle. It lives on the project because the tool,
# the operator and the drawing code all have to see the same thing, and because
# nothing about it is a modal: the view stays usable between the clicks.
define_temp_prop(QianyiProject, "fan_pivot", None)
define_temp_prop(QianyiProject, "fan_target", None)

register, unregister = register_classes_factory((UuidType, QianyiProject))
