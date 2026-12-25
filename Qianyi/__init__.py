try:
    import bpy
except ModuleNotFoundError:
    bpy = None

if bpy is not None:
    from .registration import register_full, unregister_full
else:
    def register_full():
        raise RuntimeError("Qianyi addon registration requires Blender")

    def unregister_full():
        return None

bl_info = {
    "name": "Qianyi",
    "author": "PDE26jjk",
    "version": (0, 0, 1),
    "blender": (5, 2, 0),
    "location": "View3D > Toolbar",
    "description": "Fabric simulation, garment design",
    "warning": "Experimental",
    "category": "3D View",
}


def register():
    register_full()


def unregister():
    unregister_full()
