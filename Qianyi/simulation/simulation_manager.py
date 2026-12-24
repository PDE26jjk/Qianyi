import math
import os
import struct
import tempfile
import threading
import time
import uuid
from dataclasses import replace
from collections import deque

import bpy
import numpy as np

from ..model.fabric import Fabric
from ..model.model_data import refresh_all_uuids
from ..model.pattern import Pattern, find_invalid_patterns
from ..utilities.console import console_print, console
from ..utilities.report import report_error
from .task_manager import task_mgr


def animation_frame_timing(scene, solver_limit=None):
    """Split one timeline frame into equal engine calls, including fractional FPS."""
    frame_dt = scene.render.fps_base / scene.render.fps
    props = scene.qmyi
    limit = solver_limit if solver_limit is not None else props.solver.step_h
    if not props.simulation.animation_use_solver_step:
        limit = 0.001
    updates = max(1, math.ceil(frame_dt / limit))
    # Blender and the engine store step_h in single precision. At an exact
    # frame divisor, rounding the stored limit down can add an extra call.
    if updates > 1 and np.float32(frame_dt / (updates - 1)) <= np.float32(limit):
        updates -= 1
    return updates, frame_dt / updates


def _read_shape_key_points(shape_key, num_vertices):
    points = np.empty(num_vertices * 3, dtype=np.float32)
    shape_key.data.foreach_get("co", points)
    return points


def build_object_payload(obj, depsgraph, ensure_shape_keys=True):
    """Build the per-object payload entry exactly as the engine receives it.

    `ensure_shape_keys` creates and selects the ``QYBasis`` / ``QYSim`` shape
    keys the running simulation reads and writes. A capture that must not
    mutate the scene passes ``False``: it reads the keys that exist and falls
    back to the mesh itself for an object that has never been simulated.

    Returns the entry dict, or None when the object does not participate.
    """
    if not obj or obj.type != 'MESH':
        return None
    mesh: bpy.types.Mesh = obj.data
    sim_props = obj.qmyi_simulation_props
    is_cloth = sim_props.is_pattern_mesh
    if is_cloth:
        pattern: Pattern = sim_props.pattern
        simulation_state = pattern.simulation_state
        if simulation_state == 'EXCLUDED':
            return None
    num_vertices = len(mesh.vertices)
    vertices_local = np.empty(num_vertices * 3, dtype=np.float32)
    world_matrix = obj.matrix_world
    vertices_sim = None
    if is_cloth:
        keys = mesh.shape_keys.key_blocks if mesh.shape_keys is not None else None
        base_name = "QYBasis"
        sim_name = "QYSim"
        if ensure_shape_keys:
            if mesh.shape_keys is None:
                obj.shape_key_add(name='Basis')
            keys = mesh.shape_keys.key_blocks
            keys[base_name].data.foreach_get("co", vertices_local)
            if sim_name not in keys:
                obj.shape_key_add(name=sim_name, from_mix=False)
            keys[sim_name].value = 1.0
            keys[sim_name].relative_key = keys[base_name]
            vertices_sim = _read_shape_key_points(keys[sim_name], num_vertices)
        else:
            if keys is not None and base_name in keys:
                keys[base_name].data.foreach_get("co", vertices_local)
            else:
                mesh.vertices.foreach_get("co", vertices_local)
            vertices_sim = _read_shape_key_points(keys[sim_name], num_vertices) \
                if keys is not None and sim_name in keys else vertices_local.copy()
    else:
        obj_eval = obj.evaluated_get(depsgraph)
        mesh = obj_eval.data
        world_matrix = obj_eval.matrix_world
        normals = np.zeros(len(mesh.loop_triangles) * 3, dtype=np.float32)
        mesh.loop_triangles.foreach_get("normal", normals)
        mesh.vertices.foreach_get("co", vertices_local)

    # The engine reads this array with `memcpy`, so it has to be C-contiguous
    # float32: Blender 5 exposes a mathutils Matrix through the buffer protocol
    # as a column-major strided view, and copying those bytes straight out would
    # hand the engine the transpose - a cloth pinned to a rotated pattern then
    # comes back mirrored. `ascontiguousarray` keeps the row-major values.
    world_matrix = np.ascontiguousarray(world_matrix, dtype=np.float32)
    tris = np.zeros(len(mesh.loop_triangles) * 3, dtype=np.int32)
    mesh.loop_triangles.foreach_get("vertices", tris)
    if is_cloth or len(mesh.polygons) == len(mesh.loop_triangles):
        edges = np.empty(len(mesh.edges) * 2, dtype=np.int32)
        mesh.edges.foreach_get("vertices", edges)
    else:
        console.warning("Not all faces are triangles! ", len(mesh.polygons), len(mesh.loop_triangles))
        tris_ = tris.reshape(-1, 3)
        edges_per_tri = np.stack([
            tris_[:, [0, 1]],
            tris_[:, [1, 2]],
            tris_[:, [2, 0]]
        ], axis=1)

        all_edges = edges_per_tri.reshape(-1, 2)
        all_edges.sort(axis=1)
        edges = np.unique(all_edges, axis=0).ravel()

    result = {'obj': obj, 'vertices': vertices_local,
              'edges': edges, 'triangles': tris,
              'world_matrix': world_matrix,
              'object_type': 0 if is_cloth else 1}
    if is_cloth:
        fabric = pattern.fabric
        result['collision_layer'] = pattern.collision_layer
        result['grain_dir'] = pattern.grain_dir
        if pattern.pressure:
            # The solver takes a world-space cross product. A reflection
            # reverses its sign while the panel's material front is unchanged.
            reflected = np.linalg.det(world_matrix[:3, :3]) < 0.0
            result['pressure'] = -pattern.pressure if reflected else pattern.pressure
        result['vertices_sim'] = vertices_sim
        result['mass'] = fabric.weight
        result['granularity'] = pattern.granularity
        result['thickness'] = fabric.thickness
        result['friction'] = fabric.friction
        scale = float(getattr(pattern, "stiffness_scale", 1.0))
        if simulation_state != "STIFFENED":
            scale = 1.0
        result['stretch'] = np.array(fabric.stretch, dtype=np.float32) * scale
        result['bending'] = np.array(fabric.bending, dtype=np.float32) * scale
        if fabric.physical:
            import Qianyi_DP
            if not getattr(Qianyi_DP, "__fabric_si__", False):
                raise ValueError(f"{fabric.name}: update Qianyi_DP to use physical fabrics")
            # The displayed warp arrow is one quarter turn from the legacy U axis.
            result["grain_dir"] = float(pattern.grain_dir) + np.pi * .5
            result["membrane_n_m"] = np.asarray(fabric.membrane_n_m, dtype=np.float32) * scale
            result["flexural_nm"] = np.asarray(fabric.flexural_unm, dtype=np.float32) * (1.e-6 * scale)
        fixed = sim_props.get_vertex_group_weight(sim_props.fix_pin_group_name)
        if simulation_state == "FROZEN":
            fixed = np.ones_like(fixed, dtype=np.float32)
        result['fixed_vertices'] = fixed
        result['attached_vertices'] = sim_props.get_vertex_group_weight(sim_props.attach_pin_group_name)
        result['simulation_state'] = simulation_state.lower()
        result['stiffness_scale'] = scale
    else:
        result['collision_layer'] = sim_props.collision_layer
        result['normals'] = normals
        result['mass'] = 1.
    return result


def participation_objects():
    """Yield cloth first, then colliders. Call after refreshing the UUID map."""
    obstacles = []
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        props = obj.qmyi_simulation_props
        if props.is_pattern_mesh:
            if props.pattern.simulation_state != 'EXCLUDED':
                yield obj
        elif props.participate_in_simulation:
            obstacles.append(obj)
    yield from obstacles


def build_scene_payload(*, ensure_shape_keys, solver=None, parameters=None, inspection=False):
    """Use the same final object order for live simulation, stepping and capture."""
    refresh_all_uuids()
    projects = dict.fromkeys(obj.qmyi_simulation_props.pattern.project
                             for obj in participation_objects()
                             if obj.qmyi_simulation_props.is_pattern_mesh)
    if not inspection:
        for project in projects:  # Per-project Blender mesh preparation.
            project.prepare_pattern_meshes()
    elif any(pattern.mesh_pending for project in projects for pattern in project.patterns
             if pattern.simulation_state != 'EXCLUDED'):
        raise ValueError("Rebuild pending meshes before checking the scene")

    # Preparation can replace meshes. Number only the final list, never the
    # objects saved by the previous run or the pre-rebuild scene.
    depsgraph = bpy.context.evaluated_depsgraph_get()
    entries = []
    cloth_indices = {}
    for obj in list(participation_objects()):
        entry = build_object_payload(obj, depsgraph, ensure_shape_keys=ensure_shape_keys)
        if entry is None:
            continue
        index = len(entries)
        obj.qmyi_simulation_props.simulation_index = index
        if entry['object_type'] == 0:
            cloth_indices[obj] = index
        entries.append(entry)

    sewings, active_seams = [], []
    for project in projects:
        for seam in project.sewings:
            sides = (seam.side1.pattern, seam.side2.pattern)
            if any(p is None for p in sides):
                raise ValueError(f"Missing pattern on sewing {seam.name!r}")
            if any(p.simulation_state == 'EXCLUDED' for p in sides):
                continue
            indices = tuple(cloth_indices.get(p.mesh_object) for p in sides)
            if None in indices:
                raise ValueError(f"Missing cloth mesh on sewing {seam.name!r}")
            data = seam.get_stitch_data()
            if data['patterns'] != indices:
                raise ValueError(f"Incorrect pattern indices on sewing {seam.name!r}")
            for column, index in enumerate(indices):
                count = len(entries[index]['vertices']) // 3
                vertices = data['stitches'][:, column]
                if vertices.size and (vertices.min() < 0 or vertices.max() >= count):
                    raise ValueError(f"Invalid stitch on {sides[column].name!r} in sewing {seam.name!r}")
            sewings.append(data)
            active_seams.append(seam)
    if inspection:
        return entries, sewings
    from ..model.rest_shape import compile_rest
    panel = bpy.context.scene.qmyi.solver
    compile_rest({obj.qmyi_simulation_props.pattern: entries[i] for obj, i in cloth_indices.items()},
                 active_seams, solver=solver or panel.solver_name, prepare=True,
                 bending_model=(parameters or {}).get("bending_model", int(panel.bending_model)))
    return entries, sewings


class SimulationManager:
    _instance = None
    simulation_task_name = "simulation_task"

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(SimulationManager, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return

        self.running = False
        self.live_settings = None
        self.live_id = None
        self._clear_wind()
        self.run_count = 0
        # Blender identifies a timer by the callable's identity.
        self._apply_timer = self._apply_blender_data
        self._playback_stop = None

        # 模拟对象管理
        self.simulated_objects = []  # 所有参与模拟的对象
        self.sewings = []
        self.world_matrixs = []
        self.animation_cache = {}
        self._cache_meshes = {}
        self._new_recording = True
        self._initialized = True
        self.need_clear_velocity = False
        self.simulator = None
        self.data_lock = threading.Lock()
        self.pending_cloth_vertices = None
        self.pending_frame_vertices = None
        self.pending_colors = None
        self.new_cloth_data_available = False
        self.new_frame_data_available = False
        # Object names whose mesh carries colours written from an engine frame.
        # A fresh mesh has a Color attribute too, so this set - not the
        # attribute - is what tells the display modes that there is data.
        self.colored_objects = set()
        self._frame_rgba = None
        # Pacing of the last frames: (simulated seconds, wall seconds) per
        # frame, averaged for the 3D viewport's HUD.
        self.frame_times = deque(maxlen=12)
        print("SimulationManager 已初始化")
        if self.simulation_task_name in task_mgr.scheduled_tasks:
            task_mgr.remove_scheduled_task(self.simulation_task_name).wait()
        self.need_to_set_data = False
        task_mgr.add_scheduled_task(self.simulation_task_name, 0.001, self._run)

    def _clear_wind(self):
        self.last_wind = None
        self.pending_wind = None
        self.follow_scene_wind = False
        self.wind_scene_id = None

    def _sample_live_wind(self, scene, *, animated=False, depsgraph=None):
        """Read Blender on the main thread. Publish only immutable sample data."""
        block = self.live_settings
        if block is None or block.wind is None:
            return True
        from ..model.wind import KEYS
        from ..model.solver_settings import resolve
        try:
            if scene is None or scene.session_uid != self.wind_scene_id:
                raise ValueError("Scene changed. Restart simulation.")
            if self.follow_scene_wind:
                panel = scene.qmyi.solver
                if (block.wind.mode == "OFF" and panel.wind_mode == "OFF" and not animated
                        and (panel.is_property_set("wind_mode") or not panel.custom)):
                    return True
                # Other live solver inputs stay frozen until a new binding.
                current = resolve(panel, solver=block.solver)
                values = {key: current.values[key] for key in KEYS}
                if current.wind != block.wind or any(block.values[k] != v for k, v in values.items()):
                    block = replace(block, wind=current.wind, values=block.values | values,
                                    origins=block.origins | {k: current.origins[k] for k in KEYS})
                    self.live_settings = block
            sample = block.wind.sample(block.values, scene, step=self.run_count + 1, depsgraph=depsgraph)
            if animated:
                self._submit_wind(sample)
            else:
                with self.data_lock:
                    self.pending_wind = sample
            return True
        except (ReferenceError, ValueError, RuntimeError) as error:
            from ..qyapi import sim
            owner = next((s for s in bpy.data.scenes if s.session_uid == self.wind_scene_id), None)
            controls = owner.qmyi.simulation if owner is not None else None
            sim.stop()
            if controls is not None and controls.simulation_with_animation:
                controls.simulation_with_animation = False
            if controls is not None and controls.enable_free_simulation:
                controls.enable_free_simulation = False
            sim._session.last_error = f"Wind: {error}"
            console.error(sim._session.last_error)
            return False

    def _submit_wind(self, sample):
        """Called only on the thread which owns this solver update."""
        if self.last_wind is None or self.last_wind.numbers != sample.numbers:
            self.simulator.set_parameters(sample.numeric())
            self.last_wind = replace(sample, step=self.run_count + 1)

    contact_error = ""
    contact_stats = None
    contact_check = None
    contact_memory = None

    def validate_contact_start(self, block):
        self.contact_error = ""
        self.contact_stats = None
        self.contact_check = None
        self.contact_memory = None
        if block is not None and block.values.get("planar_dat"):
            result = self.simulator.check_intersections()
            self.contact_check = result
            if result["crossings"] or result["degenerate"] or result["blocked"]:
                self.contact_error = "Planar-DAT requires a separated start. Check intersections or use Free."
                raise ValueError(self.contact_error)

    def _update_one_frame(self):
        try:
            self._advance_one_frame()
        except Exception as error:
            self.contact_error = str(error)
            self.running = False

    def _advance_one_frame(self):
        for i, data in enumerate(self.simulated_objects):
            if data['obj'].matrix_world != self.world_matrixs[i]:
                self.world_matrixs[i] = data['obj'].matrix_world.copy()
                self.simulator.update_world_matrix(i, self.world_matrixs[i])

        with self.data_lock:
            sample, self.pending_wind = self.pending_wind, None
            if self.new_frame_data_available and self.pending_frame_vertices is not None:
                for i, vertices in self.pending_frame_vertices.items():
                    self.simulator.update_local_vertices(i, vertices)
            self.new_frame_data_available = False

            # console.info('updated',self.world_matrixs[i])
        # self.simulator.update_once()
        # for i in range(2):
        if sample is not None:
            self._submit_wind(sample)
        self.simulator.update(self._step_h())
        if self.live_settings and self.live_settings.values.get("planar_dat"):
            self.contact_stats = self.simulator.contact_status()
        self.run_count += 1

        # start = time.time()
        with self.data_lock:
            self.pending_cloth_vertices = self.simulator.get_simulation_data().reshape(-1).copy()
            self.pending_colors = self.simulator.get_debug_colors().reshape(-1).copy()
            self.new_cloth_data_available = True

    def _step_h(self):
        """Use the bound time limit until the next managed start."""
        if self.running and self.live_settings is not None:
            return self.live_settings.values["step_h"]
        scene = bpy.context.scene
        if scene is not None and hasattr(scene, "qmyi"):
            solver = getattr(scene.qmyi, "solver", None)
            if solver is not None and solver.step_h > 0.0:
                return solver.step_h
        return 0.0045

    def update_N_frames_debug(self, n):
        if self.running or not self.simulated_objects:
            return
        for i in range(n):
            start = time.time()
            self._update_one_frame()
            self.record_frame(self._step_h(), time.time() - start)

        vertices_data = None
        with self.data_lock:
            if self.new_cloth_data_available:
                vertices_data = self.pending_cloth_vertices
                debug_colors = self.pending_colors
                self.new_cloth_data_available = False
        if vertices_data is not None:
            self.apply_simulation_data(vertices_data, debug_colors)
        console_print("frame: ", self.run_count)

    def update_to_frames_debug(self, n):
        if self.running or not self.simulated_objects:
            return
        if n < self.run_count:
            return
        times = n - self.run_count
        for i in range(times):
            start = time.time()
            self._update_one_frame()
            self.record_frame(self._step_h(), time.time() - start)

        vertices_data = None
        with self.data_lock:
            if self.new_cloth_data_available:
                vertices_data = self.pending_cloth_vertices
                debug_colors = self.pending_colors
                self.new_cloth_data_available = False
        if vertices_data is not None:
            self.apply_simulation_data(vertices_data, debug_colors)
        console_print("frame: ", self.run_count)

    def _run(self):
        if not self.running:
            return
        start = time.time()
        self._update_one_frame()
        time2 = time.time() - start
        self.record_frame(self._step_h(), time2)
        console_print("simulation", self.run_count, ": ", time2 * 1000)

    def apply_simulation_data(self, vertices_data, debug_colors=None):
        # Blender's bulk setters need contiguous float32 buffers. Pack
        # the entire frame once, then pass views for individual panels.
        vertices = np.ascontiguousarray(vertices_data, dtype=np.float32).reshape(-1)
        rgba = None
        if debug_colors is not None:
            rgb = np.asarray(debug_colors, dtype=np.float32).reshape(-1, 3)
            if self._frame_rgba is None or len(self._frame_rgba) != len(rgb):
                self._frame_rgba = np.empty((len(rgb), 4), dtype=np.float32)
                self._frame_rgba[:, 3] = 1.0
            rgba = self._frame_rgba
            rgba[:, :3] = rgb

        start = 0
        for data in self.simulated_objects:
            if data['object_type'] > 0:
                break
            obj = data['obj']
            mesh = obj.data
            end = start + len(mesh.vertices)
            shape_key = mesh.shape_keys.key_blocks['QYSim']
            shape_key.points.foreach_set("co", vertices[start * 3:end * 3])
            if rgba is not None:
                color = mesh.color_attributes.get('Color')
                if color is not None:
                    color.data.foreach_set("color", rgba[start:end].reshape(-1))
                    self.colored_objects.add(obj.name)
            start = end
            mesh.update()

    def has_simulation_frame(self, obj):
        """Whether the engine has applied a frame to this object's mesh."""
        return getattr(obj, "name", None) in self.colored_objects

    def frame_key(self):
        """A value that changes every time a frame is applied.

        The display modes cache what they derived from the last frame (colours,
        strain) under this key, so a redraw that did not advance the simulation
        reuses the previous result instead of recomputing it.
        """
        return self.run_count

    def record_frame(self, step_h, wall_seconds):
        """Remember one frame's simulated length and its wall-clock cost."""
        self.frame_times.append((float(step_h), float(wall_seconds)))

    def rts_summary(self):
        """How fast the simulation is running, averaged over the last frames.

        RTS is simulated time per wall-clock second, which is the simulated
        milliseconds of a frame divided by the milliseconds it took to compute.
        Returns None while nothing has been timed.
        """
        if not self.frame_times:
            return None
        simulated = sum(entry[0] for entry in self.frame_times) / len(self.frame_times)
        wall = sum(entry[1] for entry in self.frame_times) / len(self.frame_times)
        if wall <= 0.0:
            return None
        return {
            "running": bool(self.running),
            "frames": len(self.frame_times),
            "rts": simulated / wall,
            "sim_ms": simulated * 1000.0,
            "wall_ms": wall * 1000.0,
        }

    def _apply_blender_data(self):
        if self.contact_error and not self.running:
            controls = bpy.context.scene.qmyi.simulation
            # The worker already cleared running. Stop its scheduled task
            # explicitly before the property callback checks the live flag.
            self.stop_simulation()
            if controls.enable_free_simulation:
                controls.enable_free_simulation = False
            report_error(self.contact_error)
            return None
        update_time_step = 0.016
        if self.running and not self._sample_live_wind(bpy.context.scene):
            return None
        if not self.running or not self.new_cloth_data_available:
            return update_time_step * 0.25
        vertices_data = None
        debug_colors = None
        with self.data_lock:
            if self.new_cloth_data_available:
                vertices_data = self.pending_cloth_vertices
                debug_colors = self.pending_colors
                self.new_cloth_data_available = False

        if vertices_data is not None:
            self.apply_simulation_data(vertices_data, debug_colors)
        return update_time_step

    def recode_collision_vertices(self, depsgraph):
        vertices_data = {}
        for i, item in enumerate(self.simulated_objects):
            obj = item["obj"]
            if item['object_type'] > 0 and obj.qmyi_simulation_props.vertices_updated_every_frame:
                obj_eval = obj.evaluated_get(depsgraph)
                mesh = obj_eval.data
                num_vertices = len(mesh.vertices)
                vertices_local = np.empty(num_vertices * 3, dtype=np.float32)
                mesh.vertices.foreach_get("co", vertices_local)
                vertices_data[i] = vertices_local
        return vertices_data

    def _frame_changed_post_free_simulation(self, scene, depsgraph):
        # The toggle and the script API both install this handler. A frame
        # change supplies new collider poses while the free run stays active.
        if not self.running:
            return
        vertices_data = self.recode_collision_vertices(depsgraph)
        if len(vertices_data) > 0:
            with self.data_lock:
                self.pending_frame_vertices = vertices_data
                self.new_frame_data_available = True

    def setup_data(self, settings=None):
        self.colored_objects.clear()
        self.frame_times.clear()
        self.simulated_objects.clear()
        self.world_matrixs.clear()
        self.sewings.clear()
        self.simulated_objects, self.sewings = build_scene_payload(
            ensure_shape_keys=True, solver=settings.solver if settings else None,
            parameters=settings.values if settings else None)
        # Keep the per-frame transform lookup in the same order as the payload.
        self.world_matrixs = [item["obj"].matrix_world.copy() for item in self.simulated_objects]
        vertices_offset = 0
        faces_offset = 0
        edges_offset = 0
        for item in self.simulated_objects:
            item["vertices_offset"] = vertices_offset
            item["faces_offset"] = faces_offset
            item["edges_offset"] = edges_offset
            vertices_offset += len(item['vertices']) // 3
            faces_offset += len(item['triangles']) // 3
            edges_offset += len(item['edges']) // 2

    def start_simulation(self, prepared=None):
        """Start the free run with a prepared submission or standalone scene controls."""
        if self.running:
            return True
        invalid = self.invalid_simulated_patterns()
        if invalid:
            self.refuse_invalid_start(invalid)
            return False
        self._bind_live(prepared)
        self.running = True
        self.run_count = 0
        with self.data_lock:
            self.pending_cloth_vertices = None
            self.pending_frame_vertices = None
            self.new_frame_data_available = False
            self.pending_colors = None
            self.new_cloth_data_available = False

        task_mgr.enable_scheduled_task(self.simulation_task_name)
        if not bpy.app.timers.is_registered(self._apply_timer):
            bpy.app.timers.register(self._apply_timer, persistent=True)
        if self._frame_changed_post_free_simulation not in bpy.app.handlers.frame_change_post:
            bpy.app.handlers.frame_change_post.append(self._frame_changed_post_free_simulation)
        return True

    def stop_simulation(self):
        """停止物理模拟"""
        self.running = False
        # Let an in-flight update finish before its mesh table can be discarded.
        task_mgr.disable_scheduled_task(self.simulation_task_name).wait()
        self.live_settings = None
        self.live_id = None
        self._clear_wind()

        if bpy.app.timers.is_registered(self._apply_timer):
            bpy.app.timers.unregister(self._apply_timer)
        if self._frame_changed_post_free_simulation in bpy.app.handlers.frame_change_post:
            bpy.app.handlers.frame_change_post.remove(self._frame_changed_post_free_simulation)

        with self.data_lock:
            self.pending_cloth_vertices = None
            self.pending_colors = None
            self.new_cloth_data_available = False

    def simulated_patterns(self):
        """Every pattern whose mesh a start would hand to the engine."""
        return [obj.qmyi_simulation_props.pattern for obj in participation_objects()
                if obj.qmyi_simulation_props.is_pattern_mesh]

    def invalid_simulated_patterns(self):
        """The patterns that have to be fixed before a simulation may start.

        Every outline is tested again here, cache or not, so a shape change that
        never regenerated a mesh still cannot start a simulation. One outline of
        this scene costs a few milliseconds (measured), against a whole run.
        """
        # A mesh resolves its pattern through the uuid map, which a session that
        # just opened the file has not filled yet.
        refresh_all_uuids()
        patterns = self.simulated_patterns()
        if not patterns:
            raise ValueError("No participating patterns. Include at least one pattern to simulate.")
        return find_invalid_patterns(patterns, force=True)

    def refuse_invalid_start(self, invalid):
        """Report why a start was refused. Never touches the engine."""
        broken = [f"{p.name}: {p.sewing_error}" for p in invalid if p.sewing_error]
        if broken:
            report_error("Repair incomplete or invalid seams before simulation", tuple(broken))
            return
        names = ", ".join(pattern.name or "(unnamed pattern)" for pattern in invalid)
        report_error(
            f"simulation not started: {len(invalid)} pattern outline(s) intersect themselves",
            (f"patterns: {names}",
             "the outline of a self-intersecting pattern is drawn in red; fix it and start again",
             "to keep editing through a crossing, turn off Check Self-Intersection in the Pattern panel"),
        )

    def _pause_failed_playback(self, scene):
        """Cancel playback outside the depsgraph callback, preserving the failed frame."""
        if bpy.app.background:
            return
        uid = scene.session_uid
        frame = scene.frame_current
        subframe = scene.frame_subframe
        token = self._playback_stop = object()

        def cancel():
            if self._playback_stop is not token or self.running:
                return None
            self._playback_stop = None
            for window in bpy.context.window_manager.windows:
                owner = window.scene
                if owner.session_uid != uid or not window.screen.is_animation_playing:
                    continue
                with bpy.context.temp_override(window=window):
                    if not bpy.ops.screen.animation_cancel.poll():
                        continue
                    bpy.ops.screen.animation_cancel(restore_frame=False)
                # Another tick can be queued between the failure and this timer.
                if owner.frame_current != frame or owner.frame_subframe != subframe:
                    owner.frame_set(frame, subframe=subframe)
                break
            return None

        bpy.app.timers.register(cancel, first_interval=0.0)

    def _frame_changed_post_animation(self, scene, depsgraph):
        if not scene.qmyi.simulation.simulation_with_animation:
            self.stop_simulation_with_animation()
            return
        if not self.running:
            return
        try:
            if not self._sample_live_wind(scene, animated=True, depsgraph=depsgraph):
                self._pause_failed_playback(scene)
                return
            self._advance_animation_frame(scene, depsgraph)
        except (RuntimeError, ValueError, IndexError, ReferenceError, TypeError) as error:
            self.contact_error = f"Frame {scene.frame_current}: {error}"
            self._pause_failed_playback(scene)
            if self.live_settings and self.live_settings.values.get("planar_dat"):
                try:
                    self.contact_stats = self.simulator.contact_status()
                    obstruction = self.contact_stats.get("obstruction") or {}
                    objects = [self.simulated_objects[index]["obj"].name
                               for index in (obstruction.get("object_a"), obstruction.get("object_b"))
                               if isinstance(index, int) and 0 <= index < len(self.simulated_objects)]
                    if objects:
                        self.contact_error += " " + " / ".join(objects)
                        if obstruction.get("pair"):
                            self.contact_error += f" ({obstruction['pair']})"
                except (RuntimeError, ValueError, ReferenceError, AttributeError, KeyError):
                    # A failing diagnostic must not prevent stopping the handler.
                    pass
            scene.qmyi.simulation.simulation_with_animation = False
            report_error(self.contact_error)
            return

    def _advance_animation_frame(self, scene, depsgraph):
        update_times, update_time_step = animation_frame_timing(scene, self._step_h())
        vertices_data = self.recode_collision_vertices(depsgraph)
        start_time = time.time()
        for i, data in enumerate(self.simulated_objects):
            if data['obj'].matrix_world != self.world_matrixs[i]:
                self.world_matrixs[i] = data['obj'].matrix_world.copy()
                self.simulator.update_world_matrix(i, self.world_matrixs[i])  # TODO lerp
        for t in range(update_times):  # Each substep consumes its predecessor.
            for i, vertices in vertices_data.items():  # One native upload per object.
                vertices_lerp = vertices
                if i in self.pending_frame_vertices:
                    a = (t + 1) / update_times
                    vertices_lerp = self.pending_frame_vertices[i] * (1 - a) + vertices_lerp * a
                self.simulator.update_local_vertices(i, vertices_lerp)
            self.simulator.update(update_time_step)
            self.run_count += 1
        self.pending_frame_vertices = vertices_data
        if self.live_settings and self.live_settings.values.get("planar_dat"):
            self.contact_stats = self.simulator.contact_status()

        sim_data_flat = self.simulator.get_simulation_data().reshape(-1)
        self.apply_simulation_data(sim_data_flat)
        if scene.qmyi.simulation.record_frame_cache:
            self._record_animation_frame(scene.frame_current, sim_data_flat)

        console.debug("frame:", scene.frame_current, "simulation: ", (time.time() - start_time) * 1000)

    def start_simulation_with_animation(self):
        if self.running:
            return True
        self._playback_stop = None
        invalid = self.invalid_simulated_patterns()
        if invalid:
            self.refuse_invalid_start(invalid)
            return False
        try:
            self._bind_live()
            self.pending_frame_vertices = self.recode_collision_vertices(bpy.context.evaluated_depsgraph_get())
        except (RuntimeError, ValueError, IndexError, ReferenceError, TypeError) as error:
            scene = bpy.context.scene
            self.contact_error = f"Frame {scene.frame_current}: {error}"
            self._pause_failed_playback(scene)
            self.stop_simulation_with_animation()
            raise ValueError(self.contact_error) from error

        # A run without recording leaves the previous take available. The
        # first recorded sample replaces it, including any stale tail frames.
        self._new_recording = True
        scene = bpy.context.scene
        if scene.qmyi.simulation.record_frame_cache:
            self._record_animation_frame(scene.frame_current)
        self.running = True
        self.run_count = 0
        if self._frame_changed_post_animation not in bpy.app.handlers.frame_change_post:
            bpy.app.handlers.frame_change_post.append(self._frame_changed_post_animation)
        return True

    def _bind_live(self, prepared=None):
        """Validate before retiring the old binding. Fail before enabling any callbacks."""
        from ..model.solver_settings import resolve
        from ..qyapi import sim
        from ..qyapi.errors import QyapiError
        import Qianyi_DP

        panel = bpy.context.scene.qmyi.solver
        block = prepared
        if block is None and not panel.apply_on_start and (panel.planar_dat or panel.pick_spring):
            raise ValueError("Enable Apply on Start to use Planar-DAT or spring grab")
        if block is None and panel.apply_on_start:
            block = resolve(panel)
        sample = block.sample() if block is not None else None
        try:
            sim._before_panel_application()
        except QyapiError as exc:
            raise ValueError(str(exc)) from exc
        self.live_settings = None
        self.live_id = None
        self._clear_wind()
        try:
            self.setup_data(block)
            self.simulator = block.submit(sample) if block is not None else Qianyi_DP.simulator
            self.simulator.input_data({"mesh_list": self.simulated_objects, "sewings": self.sewings})
            self.validate_contact_start(block)
        except Exception as exc:
            sim._discard_payload(keep_colors=True)
            self.contact_error = str(exc)
            raise ValueError(f"Simulation startup failed: {exc}") from exc
        self.live_settings = block
        self.live_id = uuid.uuid4().hex
        self.last_wind = sample
        self.follow_scene_wind = prepared is None
        self.wind_scene_id = bpy.context.scene.session_uid

    def stop_simulation_with_animation(self):
        self.running = False
        self.live_settings = None
        self.live_id = None
        self._clear_wind()
        if self._frame_changed_post_animation in bpy.app.handlers.frame_change_post:
            bpy.app.handlers.frame_change_post.remove(self._frame_changed_post_animation)

    def clear_animation_cache(self):
        self.animation_cache.clear()
        self._cache_meshes.clear()
        self._new_recording = True

    @staticmethod
    def _mesh_key(obj):
        props = obj.qmyi_simulation_props
        return (obj.data.session_uid, props.pattern_uuid, props.pattern.mesh_signature,
                len(obj.data.vertices))

    def _record_animation_frame(self, frame, vertices=None):
        """Cache local QYSim positions, including the pose before any update."""
        if self._new_recording:
            self.clear_animation_cache()
            self._new_recording = False
        sample = {}
        for item in self.simulated_objects:
            if item['object_type'] > 0:
                break
            obj = item['obj']
            uid = obj.session_uid
            if uid not in self._cache_meshes:
                self._cache_meshes[uid] = (obj.name, self._mesh_key(obj))
            name, _ = self._cache_meshes[uid]
            start = item['vertices_offset'] * 3
            size = len(item['vertices'])
            sample[name] = (item['vertices_sim'] if vertices is None
                            else vertices[start:start + size]).copy()
        self.animation_cache[frame] = sample

    def _cache_targets(self):
        """Validate the whole take before writing to any member of a seam."""
        objects = {o.session_uid: o for o in bpy.data.objects if o.type == 'MESH'}
        targets = {}
        for uid, (name, key) in self._cache_meshes.items():
            obj = objects.get(uid)
            if obj is None or not obj.qmyi_simulation_props.is_pattern_mesh:
                return None
            try:
                if self._mesh_key(obj) != key:
                    return None
            except ValueError:
                return None
            targets[name] = obj
        return targets

    def _frame_changed_pre_play_cache(self, scene, depsgraph):
        sample = self.animation_cache.get(scene.frame_current)
        if sample is None:
            return
        targets = self._cache_targets()
        if targets is None or targets.keys() != sample.keys():
            scene.qmyi.simulation.play_frame_cache = False
            console.warning("Cached cloth meshes have changed. Record the animation again.")
            return
        for name, obj in targets.items():
            obj.qmyi_simulation_props.set_simulation_vertices(sample[name].reshape(-1, 3))
            obj.data.update()

    def start_play_cache(self):
        if self._frame_changed_pre_play_cache not in bpy.app.handlers.frame_change_pre:
            bpy.app.handlers.frame_change_pre.append(self._frame_changed_pre_play_cache)

    def stop_play_cache(self):
        if self._frame_changed_pre_play_cache in bpy.app.handlers.frame_change_pre:
            bpy.app.handlers.frame_change_pre.remove(self._frame_changed_pre_play_cache)

    def save_cache_to_pc2(self):
        if len(self.animation_cache) == 0:
            console.warning("缓存中没有数据，无法导出PC2。")
            return

        sorted_frames = sorted(self.animation_cache.keys())
        start_frame = sorted_frames[0]
        end_frame = sorted_frames[-1]
        num_frames = end_frame - start_frame + 1

        self.setup_data()
        for obj_data in self.simulated_objects:
            if obj_data['object_type'] > 0:
                continue

            obj = obj_data['obj']
            # 检查该对象是否在缓存中有数据
            if obj.name not in self.animation_cache[start_frame]:
                continue

            num_vertices = len(obj.data.vertices)
            filepath = os.path.join(tempfile.gettempdir(), f"{obj.name}_sim_cache.pc2")

            try:
                with open(filepath, 'wb') as f:
                    # 写入 PC2 文件头
                    f.write(b'POINTCACHE2\0')  # 12 bytes 标识
                    f.write(struct.pack('<i', 24))  # 4 bytes 文件版本
                    f.write(struct.pack('<i', start_frame))  # 4 bytes 起始帧
                    f.write(struct.pack('<i', num_frames))  # 4 bytes 总帧数
                    f.write(struct.pack('<i', num_vertices))  # 4 bytes 顶点数

                    # 逐帧写入顶点数据
                    for frame in range(start_frame, end_frame + 1):
                        if frame in self.animation_cache and obj.name in self.animation_cache[frame]:
                            # 有缓存数据的帧，直接写入
                            verts = self.animation_cache[frame][obj.name]
                            f.write(verts.tobytes())
                        else:
                            # 如果中间有缺失帧（不正常情况），用空数据补齐以防文件错位
                            f.write(b'\x00' * (num_vertices * 3 * 4))
            except Exception as e:
                console.error(f"写入PC2文件失败: {e}")
                continue

            # 清理可能存在的旧修改器
            mod_name = "QY_MeshCache"
            if mod_name in obj.modifiers:
                obj.modifiers.remove(obj.modifiers[mod_name])

            # 添加并配置 Mesh Cache 修改器
            mod = obj.modifiers.new(name=mod_name, type='MESH_CACHE')
            mod.cache_format = 'PC2'
            mod.filepath = filepath
            mod.frame_start = start_frame
            mod.frame_end = end_frame

            # 根据你的物理引擎坐标系可能需要调整这里
            mod.forward_axis = 'POS_Y'
            mod.up_axis = 'POS_Z'
            mod.flip_axis = 'NO_AXIS'

            # 关闭 QYSim，让修改器接管
            if obj.data.shape_keys and 'QYSim' in obj.data.shape_keys.key_blocks:
                obj.data.shape_keys.key_blocks['QYSim'].value = 0.0

            console.info(f"对象 {obj.name} 的缓存已保存至 Mesh Cache 修改器")

        # 导出完成后，自动切换到修改器回放模式
        # self.stop_simulation_with_animation()
        # self.stop_play_cache()  # 确保不冲突，因为修改器自己会驱动动画


simulation_manager = SimulationManager()
