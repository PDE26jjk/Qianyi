import random
import re
import hashlib
import numpy as np

from bpy.props import IntProperty, StringProperty, BoolProperty

from ..utilities.console import console_print
from .. import global_data


def extract_last_bracket_number(text):
    match = re.search(r'\[(\d+)\](?!.*\[)', text)
    if match:
        return int(match.group(1))
    return None


class ModelData:
    """Defines temporary data that can be used in the current session and will not be saved in file."""
    name: StringProperty(name="name", )
    global_idx: IntProperty(
        name="global idx", default=-1, options={"HIDDEN"}
    )
    global_uuid: IntProperty(
        name="global uuid", default=-1, options={"HIDDEN"}
    )

    def get_temp_data(self) -> dict:
        temp_data = global_data.temp_data
        if 0 <= self.global_idx < len(temp_data):
            data = temp_data[self.global_idx]
            if "uuid" in data and data["uuid"] == self.global_uuid:
                return data

        temp_data.append({})
        self.global_idx = len(temp_data) - 1
        data = temp_data[self.global_idx]
        if self.global_uuid == -1 or self.global_uuid == 255 or (
                self.global_uuid in global_data.uuid2obj and global_data.uuid2obj[self.global_uuid] != self):
            self.global_uuid = random.randint(-2_147_483_647, 2_147_483_647)
            # console_print("new global uuid ", self.global_uuid)
            while self.global_uuid in global_data.uuid2obj:
                self.global_uuid = random.randint(-2_147_483_647, 2_147_483_647)
        global_data.uuid2obj[self.global_uuid] = self
        data["uuid"] = self.global_uuid
        return data

    def get_temp_data_item(self, name: str, default=None):
        temp_data = self.get_temp_data()
        if name not in temp_data:
            if callable(default):
                default = default()
            temp_data[name] = default
        return temp_data[name]

    def set_temp_data_item(self, name: str, value):
        temp_data = self.get_temp_data()
        temp_data[name] = value

    def clear_temp_data(self):
        pass

    @classmethod
    def refresh_collection_uuid(cls, coll):
        """Put every item of one collection into the identity map.

        An item that has no identity yet is left out: its `global_uuid` is the
        unset value -1, and mapping that would leave `-1` answering with whatever
        object happened to be added last. A lookup of `-1` then reads a wrapper
        whose identity does not match, and the caller sees a warning and None
        instead of some other object.
        """
        for obj in coll:
            if obj.global_uuid == -1:
                continue
            global_data.uuid2obj[obj.global_uuid] = obj

    def try_regain_self(self):
        pass

    def forget_uuid(self) -> None:
        """Take this object's identity out of the map, before it is removed.

        Removing an item frees the memory its wrapper reads from - an item of a
        collection is stored in the property group of what holds it, so a seam
        takes its own sides down with it - and the map keeps answering for the
        uuid afterwards. One of the ways a removed wrapper answers is a read of
        freed memory, which takes Blender down instead of raising the
        ReferenceError `get_obj_by_uuid` guards against. So every removal path
        drops the identities first, while the wrappers still answer.
        """
        key = int(self.global_uuid)
        global_data.uuid2obj.pop(key, None)
        global_data.parent_uuid2obj.pop(key, None)
        global_data.parent_place.pop(key, None)

    def get_index(self):
        return extract_last_bracket_number(self.path_from_id())

    def get_parent(self):
        """The struct that holds the collection this element lives in.

        The answer is the element's own path without its last step: an outline
        edge is held by its Sketch, an edge of an internal line by that line, a
        control point by its edge. Asking for that path is what costs here -
        `path_from_id()` measured 5.5 ms to 6 ms on a 20 pattern project in
        Blender 5.2, while `path_resolve()` on a path already known costs about
        0.001 ms - and a redraw asks for the parent of every selected point and
        of every sewing span, so the path this element resolved to is kept and
        read back.

        A kept path is never trusted on its own: a collection that was sorted,
        or that grew or lost an item, moves its elements to other places, so the
        answer is only given when the place the path names still holds an
        element with this element's identity. Everything else - a wrapper a
        collection retired, an element that was removed, a path that no longer
        resolves - falls back to asking for the path again, which is what this
        did before, with the same errors.
        """
        # `global_data.parent_uuid2obj` is deliberately not consulted: it holds
        # a wrapper for the parent and never says whether this element is still
        # in it, so an element that moved to another chain would be answered with
        # the chain it left. The path below is checked against the place it
        # names, which is what makes the answer safe to keep.
        place = self._remembered_parent_place()
        if place is not None:
            parent = self._parent_at_place(place)
            if parent is not None:
                return parent
        remembered = self._remembered_parent_path()
        if remembered is not None:
            parent = self._parent_at(remembered)
            if parent is not None:
                return parent
        path = self.path_from_id()
        parent = self.id_data.path_resolve(path.rsplit('.', 1)[0])
        self._remember_parent_path(path)
        return parent

    def _remembered_parent_place(self):
        """Where the identity walk found this element, or None.

        The walk runs when a file is loaded and after an undo, which are
        exactly the moments every element would otherwise ask Blender for its
        own path - the one call here that costs milliseconds.
        """
        try:
            place = global_data.parent_place.get(int(self.global_uuid))
            return place if isinstance(place, tuple) else None
        except Exception:
            return None

    def _parent_at_place(self, place):
        """The parent a recorded place names, while it still holds this element.

        The place is checked the way a remembered path is: the parent is
        answered only when the collection it names still has this element's
        identity at that index, so an element that moved answers with the slow
        path instead of with the parent it left.
        """
        try:
            parent_uuid, name, index = place
            parent = global_data.get_obj_by_uuid(parent_uuid)
            if parent is None:
                return None
            if getattr(parent, name)[index].global_uuid != self.global_uuid:
                return None
            return parent
        except Exception:
            return None

    def _remembered_parent_path(self):
        """The path this element's parent was last resolved from, or None.

        Reading the session record never writes: a wrapper a collection retired
        has to be able to ask for its parent without this putting anything into
        memory that is no longer its own.
        """
        try:
            index = self.global_idx
            uuid = self.global_uuid
            temp_data = global_data.temp_data
            if not 0 <= index < len(temp_data):
                return None
            data = temp_data[index]
            if data.get("uuid") != uuid:
                return None
            remembered = data.get("parent_path")
            return remembered if isinstance(remembered, tuple) else None
        except Exception:
            return None

    def _parent_at(self, remembered):
        """The parent a remembered path names, while it still holds this element.

        The parent is resolved from the path every time rather than kept as a
        wrapper: a wrapper outlives the memory it points at when a collection
        grows, and the answer to a redraw must never be one of those.
        """
        try:
            parent_path, name, index = remembered
            parent = self.id_data.path_resolve(parent_path)
            if getattr(parent, name)[index].global_uuid != self.global_uuid:
                return None
            return parent
        except Exception:
            # A path that no longer resolves, a collection that lost the place,
            # a wrapper whose data is gone: the slow answer decides, and it
            # fails the way it always did.
            return None

    def _remember_parent_path(self, path):
        """Keep the path this element's parent was just resolved from."""
        parent_path, dot, last = path.rpartition('.')
        if not dot:
            # A direct child of the ID answers with itself: there is no parent
            # path to keep, and no redraw asks the question.
            return
        match = re.match(r'(\w+)\[(-?\d+)\]$', last)
        if match is None:
            return
        try:
            self.get_temp_data()["parent_path"] = (parent_path, match.group(1),
                                                    int(match.group(2)))
        except Exception:
            # Keeping the path is an optimisation, and the answer is made.
            pass


def register_uuid(obj):
    """Map one model object, skipping the ones that never got an identity.

    Returns 1 when the object went into the map, 0 otherwise.
    """
    if obj.global_uuid == -1:
        return 0
    global_data.uuid2obj[obj.global_uuid] = obj
    return 1


def register_parent(child, parent):
    """Record a current-session owner link for a geometry element."""
    try:
        child_uuid = int(child.global_uuid)
        if child_uuid != -1:
            global_data.parent_uuid2obj[child_uuid] = parent
    except Exception:
        pass


def remember_place(child, parent, name, index):
    """Record where in its parent an element sits, for `get_parent`."""
    try:
        child_uuid = int(child.global_uuid)
        parent_uuid = int(parent.global_uuid)
        if child_uuid == -1 or parent_uuid == -1:
            return
        global_data.parent_place[child_uuid] = (parent_uuid, name, int(index))
    except Exception:
        # Keeping the place is an optimisation; the walk goes on without it.
        pass


def _register_edge(edge, parent, name, index):
    """An edge owns its control handles, its spline points and its samples.

    A pattern's own copy of the samples it meshed with lives on the pattern (see
    `Pattern.geo_points`); it is a read-only mirror, so it is deliberately not
    part of the identity map a pick or a lookup walks.

    `name` and `index` are where the walk found the edge, which is what lets a
    later `get_parent` answer from the identity map instead of asking Blender
    for a path.
    """
    count = register_uuid(edge)
    register_parent(edge, parent)
    remember_place(edge, parent, name, index)
    for slot, vertex in enumerate(edge.handles):  # loop: one handle per slot
        count += register_uuid(vertex)
        register_parent(vertex, edge)
        remember_place(vertex, edge, "handles", slot)
    for slot, vertex in enumerate(edge.spline_points):  # loop: one point per slot
        count += register_uuid(vertex)
        register_parent(vertex, edge)
        remember_place(vertex, edge, "spline_points", slot)
    return count


def refresh_all_uuids():
    """Rebuild the whole uuid -> model object map.

    `global_data.uuid2obj` is an in-memory map that is empty in a session that
    just opened a file (and after undo/redo, which clears it). Everything that
    resolves a uuid - a mesh looking up its pattern, a pattern looking up its
    fabric, a sewing side looking up its edge - fails until the map is filled,
    and it used to be filled only as a side effect of the UI drawing a pattern.
    Walking the projects explicitly makes the data path independent of that.

    Returns the number of objects registered.
    """
    from ..utilities.node_tree import get_all_node_tree

    global_data.parent_uuid2obj.clear()
    global_data.parent_place.clear()
    count = 0
    for project in get_all_node_tree():
        count += register_uuid(project)
        for fabric in project.fabrics:
            count += register_uuid(fabric)
        for sewing in project.sewings:
            count += register_uuid(sewing)
            for side in sewing.sides:  # The sewing selection stores side UUIDs.
                count += register_uuid(side)
        for generator in project.generators:  # A restored component may be queried before drawing.
            count += register_uuid(generator)
        # The geometry is the Sketches': a pattern reads it through the Sketch it
        # names, so registering the patterns' elements here would register the
        # same objects twice - and would ask a pattern for a Sketch before the
        # Sketch has an identity.
        for sketch in project.sketches:
            count += register_uuid(sketch)
            for index, vertex in enumerate(sketch.vertices):  # loop: one vertex per slot
                count += register_uuid(vertex)
                register_parent(vertex, sketch)
                remember_place(vertex, sketch, "vertices", index)
            for index, edge in enumerate(sketch.edges):  # loop: one edge per slot
                count += _register_edge(edge, sketch, "edges", index)
            for index, line in enumerate(sketch.internal_lines):  # loop: one line per slot
                count += register_uuid(line)
                register_parent(line, sketch)
                remember_place(line, sketch, "internal_lines", index)
                for slot, edge in enumerate(line.edges):  # loop: one edge per slot
                    count += _register_edge(edge, line, "edges", slot)
        for pattern in project.patterns:
            count += register_uuid(pattern)
    return count


def _sketch_geometry_signature(sketch):
    """Return a cheap identity for the authored curves a renderer displays."""
    digest = hashlib.blake2b(digest_size=16, person=b"QY-render-v1")
    # A regenerated sketch may have identical curves but different renderer owners.
    digest.update(str(sketch.global_uuid).encode("ascii"))
    for vertex in sketch.vertices:
        digest.update(np.ascontiguousarray(np.asarray(vertex.co, dtype="<f8")).tobytes())
    for chain in (sketch, *sketch.internal_lines):
        digest.update(bytes((1 if getattr(chain, "is_loop", False) else 0,)))
        for edge in chain.edges:
            digest.update(bytes((len(edge.spline_points),)))
            digest.update(str((tuple(edge.vertex_index), edge.handle1_type,
                               edge.handle2_type)).encode("ascii"))
            for point in (edge.handle1, edge.handle2, *edge.spline_points):
                digest.update(np.ascontiguousarray(np.asarray(point.co, dtype="<f8")).tobytes())
    return digest.digest()


def preserve_renderer_cache():
    """Keep GPU batches across undo so selection undo does not rebuild the view."""
    if not global_data.renderers_enabled:
        global_data.renderer_cache.clear()
        return
    from ..utilities.node_tree import get_all_node_tree

    patterns = {}
    edges = {}
    lines = {}
    for project in get_all_node_tree():
        for pattern in project.patterns:
            sketch = pattern.sketch
            if sketch is None:
                continue
            data = pattern.get_temp_data()
            patterns[int(pattern.global_uuid)] = {
                "signature": _sketch_geometry_signature(sketch),
                "line_renderer": data.get("line_renderer"),
                "mesh_renderer": data.get("mesh_renderer"),
            }
            for chain in (sketch, *sketch.internal_lines):
                for edge in chain.edges:
                    edge_data = edge.get_temp_data()
                    edges[int(edge.global_uuid)] = edge_data.get("renderer")
                    for point in (*edge.handles, *edge.spline_points):
                        point.get_temp_data()
                if chain is not sketch:
                    lines[int(chain.global_uuid)] = chain.get_temp_data().get("renderer")
    global_data.renderer_cache = {"patterns": patterns, "edges": edges,
                                  "lines": lines}


def restore_renderer_cache():
    """Restore cached GPU batches whose authored curves still match."""
    cache = global_data.renderer_cache
    if not cache or not global_data.renderers_enabled:
        global_data.renderer_cache.clear()
        return
    from ..utilities.node_tree import get_all_node_tree

    patterns = cache.get("patterns", {})
    edges = cache.get("edges", {})
    lines = cache.get("lines", {})
    for project in get_all_node_tree():
        for pattern in project.patterns:
            entry = patterns.get(int(pattern.global_uuid))
            sketch = pattern.sketch
            if entry is None or sketch is None:
                continue
            if entry["signature"] != _sketch_geometry_signature(sketch):
                continue
            pattern.line_renderer = entry["line_renderer"]
            pattern.mesh_renderer = entry["mesh_renderer"]
            pattern.initialized = True
            # `need_render_update` is left as the cleared session data set it.
            # Every edge's draw points, its length and its box went with that
            # data, and the renderer restored here draws from them: forcing the
            # flag down left them None for good, and the first tool that read a
            # curve - moving a point, measuring a run - failed on them.
            for chain in (sketch, *sketch.internal_lines):
                if chain is not sketch:
                    chain.renderer = lines.get(int(chain.global_uuid))
                for edge in chain.edges:
                    edge.renderer = edges.get(int(edge.global_uuid))
    global_data.renderer_cache.clear()


def define_temp_prop(cls, name, default=None):
    @property
    def func(self):
        return self.get_temp_data_item(name, default)

    setattr(cls, name, func)

    @func.setter
    def setter(self, value):
        self.set_temp_data_item(name, value)

    setattr(cls, name, setter)


def resolve_sketch(element):
    """The Sketch a geometry element is stored in, or None.

    A point, an edge, a control point and an internal line all live in a Sketch,
    and never anywhere else: an edge is shared by every member of its instance
    chain, so the pattern is not what holds it. The element's own path says which
    Sketch - its first segment is "sketches[3]" for a point, for an edge of the
    outline, for a control point and for an edge of an internal line alike - so
    the answer is that one collection entry.

    The answer is kept on the element because a redraw asks for it dozens of
    times, and it is checked against the uuid it was resolved from: a wrapper a
    removal left behind reads back as a default (uuid -1) or as whatever item
    shifted onto it, and neither may pass for the Sketch the element lives in.
    """
    if element.sketch_temp is not None:
        # Growing the RNA collection may relocate a Sketch while its old
        # wrapper still reports the same UUID. Use the refreshed identity map.
        live = global_data.get_obj_by_uuid(element.sketch_uuid, check_uuid=False)
        if live is not None:
            return live
        element.sketch_temp = None
        element.sketch_uuid = -1
    try:
        path = element.path_from_id()
    except Exception:
        # A wrapper the collection retired when another item was added: it can
        # no longer read its own path, and the map holds the wrapper that is in
        # the collection now. A wrapper of something that was removed answers
        # None - there is no Sketch left to name.
        live = global_data.get_obj_by_uuid(int(element.global_uuid), check_uuid=False)
        if live is not None and live != element:
            return live.sketch
        return None
    segments = re.findall(r'(\w+)\[(-?\d+)\]', path)
    if not segments or segments[0][0] != "sketches":
        return None
    sketches = getattr(element.id_data, "sketches", None)
    index = int(segments[0][1])
    if sketches is None or not 0 <= index < len(sketches):
        return None
    sketch = sketches[index]
    element.sketch_temp = sketch
    element.sketch_uuid = sketch.global_uuid
    return sketch


def owner_pattern(element):
    """The pattern that owns the Sketch an element lives in, or None.

    A geometry element - a point, an edge, a control point, an internal line -
    is stored in a Sketch, and a Sketch belongs to the pattern that made it, which
    is the first member of the instance chain. The element has no pattern of its
    own: an edge is shared by every member of its chain. A caller that holds
    only the element and needs the pattern asks here, and this answers the one
    thing it can answer - the owner of the Sketch - rather than letting the
    element pretend to be a pattern.

    `Sketch.owner` resolves the pattern through the uuid map, which already
    answers None for a pattern that is no longer there, so nothing here has to
    re-check the wrapper.
    """
    sketch = getattr(element, "sketch", None)
    if sketch is None:
        return None
    return sketch.owner


def _selection_written(_self, _context) -> None:
    """Mark the ID pass stale: it draws the handles of whatever is selected.

    Every writer of `is_selected` lands here, so the pass is never left holding
    the buffer of a selection that has moved on.
    """
    manager = global_data.temp_draw_manager
    if manager is not None:
        manager.id_pass_dirty = True


class Selectable:
    is_selected: BoolProperty(
        name="isSelected", default=False, update=_selection_written,
    )

