"""Blender-side binding and replay of sparse animation samples."""
from hashlib import blake2b
import json
import sqlite3
import struct
import uuid

import bpy
import numpy as np

from .animation_cache import FrameStore, disk_path

CACHE_ERRORS = (ValueError, RuntimeError, ReferenceError, OSError, sqlite3.Error,
                KeyError, IndexError, TypeError, AttributeError, OverflowError, struct.error)


def digest(*items):
    h = blake2b(digest_size=20)

    def add(value):
        if isinstance(value, np.ndarray):
            h.update(str((value.shape, value.dtype.str)).encode())
            h.update(np.ascontiguousarray(value).tobytes())
        elif isinstance(value, dict):
            for key in sorted(value):  # Heterogeneous payload fields.
                add(key)
                add(value[key])
        elif isinstance(value, (tuple, list)):
            h.update(str(len(value)).encode())
            for child in value:  # Per-object payloads and seam tables.
                add(child)
        else:
            h.update(repr(value).encode()+b'\0')
    add(items)
    return h.hexdigest()


def cloth_layout(objects):
    records = []
    for obj in objects:  # Mesh indexing and identities are per Blender object.
        mesh = obj.data
        props = obj.qmyi_simulation_props
        pattern = props.pattern
        if pattern.mesh_pending:
            raise ValueError("Rebuild pending meshes before using a frame cache")
        loops = np.empty(len(mesh.loops), dtype=np.int32)
        mesh.loops.foreach_get("vertex_index", loops)
        # The sampler signature includes the engine build tag. A reopened mesh
        # may still carry the old tag even when its ordered material data matches.
        basis = props.get_shape_key_vertices(props.base_key_name)
        if basis is None:
            raise ValueError("Missing pattern basis")
        records.append([obj.name, props.pattern_uuid, len(mesh.vertices), digest(loops, basis)])
    return json.dumps(records, separators=(',', ':'))


def binding(manager, scene):
    block = manager.live_settings
    rows = []
    for item in manager.simulated_objects:  # Rest data and material attributes per object.
        skip = {"obj", "world_matrix", "vertices_sim", "normals"}
        if item["object_type"] > 0:
            skip.add("vertices")
        rows.append((item["obj"].name, {k: v for k, v in item.items() if k not in skip}))
    return digest(rows, manager.sewings, block.solver if block else None,
                  (block.values, block.debug, block.custom) if block else None,
                  scene.render.fps, scene.render.fps_base, scene.qmyi.simulation.animation_use_solver_step)


def driver(manager):
    parts = []
    for i, item in enumerate(manager.simulated_objects):  # Include static as well as animated drivers.
        parts.append(np.asarray(item["obj"].matrix_world, dtype=np.float32))
        if item["object_type"] > 0:
            parts.append(manager.pending_frame_vertices.get(i, item["vertices"]))
    return digest(parts, manager.last_wind.numbers if manager.last_wind else None)


class AnimationTracks:
    def init_tracks(self):
        self._tracks = {}
        self._visible_key = None
        self._recording = None
        self._animation_frame = None
        self._animation_scene = None
        self._resume_requested = False
        self.cache_notice = ""

    def release_tracks(self):
        self.stop_play_cache()
        for store in self._tracks.values():  # Release per-scene database handles.
            store.close()
        self.init_tracks()

    def track(self, scene, *, create=True):
        disk = scene.qmyi.simulation.disk_frame_cache
        path = disk_path(bpy.data.filepath, scene.name) if disk else None
        key = (scene.session_uid, path)
        store = self._tracks.get(key)
        if store is None and (create or (path and path.is_file())):
            store = self._tracks[key] = FrameStore(path)
        return store

    def visible_bands(self, store):
        from .simulation_manager import participation_objects
        objects = [o for o in participation_objects() if o.qmyi_simulation_props.is_pattern_mesh]
        key = []
        for obj in objects:  # Avoid rehashing geometry on every redraw.
            props = obj.qmyi_simulation_props
            p = props.pattern
            key.append((obj.name, props.pattern_uuid, p.mesh_signature, p.mesh_pending,
                        obj.data.session_uid, len(obj.data.vertices)))
        if key != self._visible_key:
            self._visible_layout = None if any(row[3] for row in key) else cloth_layout(objects)
            self._visible_key = key
        return store.display_bands(self._visible_layout)

    def clear_animation_cache(self, after=None):
        if self.running:
            raise ValueError("Stop simulation before clearing frames")
        store = self.track(bpy.context.scene)
        store.clear(after)
        self.cache_notice = ""

    def _start_segment(self, scene):
        from .simulation_manager import participation_objects
        store = self.track(scene)
        layout = cloth_layout([o for o in participation_objects() if o.qmyi_simulation_props.is_pattern_mesh])
        block = self.live_settings
        can_resume = bool(block and block.solver == "PDNewton" and
                          block.custom.get("pd_dat_feedback", 0.) < 4 and
                          hasattr(self.simulator, "animation_checkpoint"))
        self._recording = (store, uuid.uuid4().hex, scene.frame_current,
                           layout, binding(self, scene), can_resume)
        self.cache_notice = "" if can_resume else "Playback only. Check PDNewton, Apply on Start and backend"

    def _record_animation_frame(self, scene, vertices=None):
        if self._recording is None:
            self._start_segment(scene)
        store, segment, start, layout, key, capable = self._recording
        if store is not self.track(scene):
            raise ValueError("Cache location changed. Restart recording")
        frame = scene.frame_current
        state = b""
        if vertices is None:
            vertices = np.concatenate([item["vertices_sim"].reshape(-1) for item in self.simulated_objects
                                       if not item["object_type"]])
        if capable and (frame-start) % scene.qmyi.simulation.checkpoint_interval == 0:
            state = struct.pack("<Q", self.run_count) + self.simulator.animation_checkpoint()
        store.write(frame, segment, layout, key, driver(self), vertices, state)

    def _seal_recording(self):
        if not self._recording or not self.running or self.contact_error:
            return
        store, segment, start, _, _, capable = self._recording
        frame = self._animation_frame
        if not capable or frame is None or frame < start or frame not in store.index:
            return
        row = store.index[frame]
        if row.segment != segment or row.state_bytes:
            return
        try:
            state = struct.pack("<Q", self.run_count) + self.simulator.animation_checkpoint()
            store.seal(frame, state)
        except CACHE_ERRORS as exc:
            self.cache_notice = f"Final checkpoint unavailable: {exc}"

    def _cache_targets(self, layout, vertices):
        from .simulation_manager import participation_objects
        cloth = [o for o in participation_objects() if o.qmyi_simulation_props.is_pattern_mesh]
        if cloth_layout(cloth) != layout or sum(len(o.data.vertices)*3 for o in cloth) != len(vertices):
            raise ValueError("Cached cloth topology changed. Record this range again")
        for obj in cloth:  # Validate every destination before writing the first shape key.
            keys = obj.data.shape_keys
            if not keys or 'QYSim' not in keys.key_blocks or not keys.is_editable:
                raise ValueError("A cached simulation shape is missing or read-only")
        return cloth

    def _play_frame(self, scene):
        store = self.track(scene)
        if scene.frame_current not in store.index:
            self.cache_notice = "No sample at this frame"
            return
        layout, _, _, vertices, _ = store.read(scene.frame_current)
        offset = 0
        for obj in self._cache_targets(layout, vertices):  # One bulk RNA update per mesh.
            end = offset+3*len(obj.data.vertices)
            obj.qmyi_simulation_props.set_simulation_vertices(vertices[offset:end].reshape(-1, 3))
            obj.data.update()
            offset = end
        self.cache_notice = "Stale continuation" if store.index[scene.frame_current].stale else ""

    def _frame_changed_pre_play_cache(self, scene, depsgraph=None):
        if not scene.qmyi.simulation.play_frame_cache:
            return
        try:
            self._play_frame(scene)
        except CACHE_ERRORS as error:
            self.cache_notice = str(error)
            scene.qmyi.simulation.play_frame_cache = False

    def start_play_cache(self):
        if self._frame_changed_pre_play_cache not in bpy.app.handlers.frame_change_pre:
            bpy.app.handlers.frame_change_pre.append(self._frame_changed_pre_play_cache)
        self._frame_changed_pre_play_cache(bpy.context.scene)

    def stop_play_cache(self):
        if self._frame_changed_pre_play_cache in bpy.app.handlers.frame_change_pre:
            bpy.app.handlers.frame_change_pre.remove(self._frame_changed_pre_play_cache)

    def resume_cache(self, scene):
        """Make the existing toggle own the live run and its stop path."""
        controls = scene.qmyi.simulation
        if self.running or scene != bpy.context.scene:
            raise ValueError("Stop the current simulation before resuming")
        store = self.track(scene)
        store.restart_frame(scene.frame_current)
        if scene.frame_subframe:
            raise ValueError("Select a whole frame before resuming")
        old = controls.record_frame_cache, controls.play_frame_cache
        self._resume_requested = True
        try:
            controls.record_frame_cache = True
            controls.simulation_with_animation = True
            if not self.running:
                controls.record_frame_cache, controls.play_frame_cache = old
                raise ValueError(self.contact_error or "Could not resume this frame")
        finally:
            self._resume_requested = False

    def _restore_recording(self, scene):
        target = scene.frame_current
        store = self.track(scene)
        start = store.restart_frame(target)
        layout, key, motion, pose, state = store.read(start, restore=True)
        cloth = self._cache_targets(layout, pose)
        if len(state) < 9:
            raise ValueError("Missing restart data")
        previous = [o.qmyi_simulation_props.get_simulation_vertices() for o in cloth]
        try:
            if start != target:
                scene.frame_set(start)
            self._bind_live(restart=(layout, key, pose))
            self.pending_frame_vertices = self.recode_collision_vertices(bpy.context.evaluated_depsgraph_get())
            if motion != driver(self):
                raise ValueError("Collider motion or wind changed at checkpoint")
            self.simulator.restore_animation_checkpoint(state[8:])
            self.run_count = struct.unpack_from("<Q", state)[0]
            self.validate_contact_start(self.live_settings)
            self.apply_simulation_data(pose)
            for frame in range(start+1, target+1):  # Consecutive solves depend on the preceding state.
                scene.frame_set(frame)
                deps = bpy.context.evaluated_depsgraph_get()
                if not self._sample_live_wind(scene, animated=True, depsgraph=deps):
                    raise ValueError("Cannot replay wind")
                self._advance_animation_frame(scene, deps, replay=True)
                other, settings, motion, _, _ = store.read(frame)
                if (other, settings, motion) != (layout, key, driver(self)):
                    raise ValueError(f"Animation inputs changed at frame {frame}")
            self.cache_notice = f"Resumed {target} from {start}"
        except CACHE_ERRORS:
            if scene.frame_current != target:
                scene.frame_set(target)
            for obj, values in zip(cloth, previous):  # Restore displayed poses on failed replay.
                obj.qmyi_simulation_props.set_simulation_vertices(values)
                obj.data.update()
            raise
        # A later overwrite must invalidate the whole dependent tail, even across resumes.
        self._recording = (store, store.index[target].segment, target+1, layout, key, True)
