import os
import traceback

from .utilities.console import Console, console

temp_draw_manager: 'TempDrawManager' = None

temp_data = []
uuid2obj = {}
# Session-only ownership links for geometry elements. The pattern editor asks
# for these links during every redraw, so rebuilding them with the identity map
# avoids a costly RNA path lookup after load and undo.
parent_uuid2obj = {}
# Where an element sits in its parent: uuid -> (parent uuid, collection name,
# index). The walk that rebuilds the identity map knows both, so a parent can
# be answered from here instead of from an RNA path - which is what a redraw
# that asks for the parent of every selected point would otherwise pay for.
parent_place = {}
# GPU renderers survive Blender undo when their owning geometry is unchanged.
# They are session-only and are discarded when a file is replaced.
renderer_cache = {}

# Renderers (gizmos, viewport batches) need a GPU context. The data path - the
# payload the simulation engine receives, the scene capture package - must also
# work in a background Blender session, where creating a shader is not allowed.
# A caller that only needs data sets this to False; every renderer construction
# and batch update on the data path is guarded by it.
renderers_enabled = True

# The maintainer's own frame timing in the editor's status bar. It is written on
# every redraw, so it stays off until a session asks for it: QYI_PERF_STATUS=1
# in the environment, or global_data.perf_status = True from Python.
perf_status = os.environ.get("QYI_PERF_STATUS", "").strip().lower() in {
    "1", "true", "yes", "on"}

# Ids for the pick pass. One Sketch element is on screen once per pattern of its
# instance chain, so a pick cannot read the element's own uuid back: each
# (pattern, element) pair draws with an id of its own, generated here so two
# patterns never share one. The range is high enough to stay clear of the uuids
# the identity map hands out at random, and every value fits the four bytes the
# pass packs an id into.
pick_id_counter = 1_000_000_000


def new_pick_id() -> int:
    """One fresh id for one (pattern, element) pair."""
    global pick_id_counter
    pick_id_counter += 1
    return pick_id_counter


def get_obj_by_uuid(uuid, check_uuid=True, check_valid=False):
    if uuid in uuid2obj:
        obj = uuid2obj[uuid]
        if obj is not None:
            # A shifted row can still be readable but have a different ID.
            # Native property reads on freed collection rows can crash Blender.
            # Removal paths must retire those IDs before releasing their storage.
            try:
                current_uuid = obj.global_uuid
            except Exception:
                # Removed datablock: any access raises.
                current_uuid = None
            if current_uuid is None:
                del uuid2obj[uuid]
                if check_valid:
                    raise Exception(f'{uuid} is invalid!')
                else:
                    console.warning(f'{uuid} is invalid!')
                return None
            if current_uuid != uuid:
                other_id = current_uuid
                del uuid2obj[uuid]
                if check_uuid:
                    raise Exception(f'obj.global_uuid != uuid, {other_id},!= {uuid}')
                else:
                    console.warning(f'obj.global_uuid != uuid, {other_id},!= {uuid}')
                obj = None
        return obj

    stack = traceback.extract_stack()
    caller_stack = stack
    stack_info = "trace：\n"
    for i, frame_info in enumerate(caller_stack[-10:]):
        stack_info += f"  {i + 1}. {frame_info.filename}, line: {frame_info.lineno},function {frame_info.name}\n"

    console.warning(f'can not find uuid {uuid}!')
    console.warning(stack_info)
    return None
