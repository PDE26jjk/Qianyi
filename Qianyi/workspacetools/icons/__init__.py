"""Native toolbar artwork for the pattern editor and 3D view."""

from pathlib import Path


_ICON_DIR = Path(__file__).resolve().parent


def tool_icon(tool_id):
    """Blender appends .dat and caches the icon by this absolute path."""
    return str(_ICON_DIR / tool_id.removeprefix("qmyi."))
