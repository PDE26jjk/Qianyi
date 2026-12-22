"""Fixed and moving constraints on the material mesh."""
import numpy as np
from .. import _address as addr
from ..errors import QyapiError
from . import mesh


def _weights(value, original):
    if isinstance(value, dict):
        ids = np.asarray(value.get("indices"))
        if (ids.ndim != 1 or ids.dtype.kind not in "iu" or np.unique(ids).size != ids.size
                or np.any(ids >= len(original)) or np.any(ids < 0)):
            raise QyapiError("Expected unique valid vertex indices", code="INVALID_INDICES")
        weights = original.copy()
        weights[ids] = mesh._number_array(value.get("weights"), ids.shape, "weights")
    else:
        weights = mesh._number_array(value, original.shape, "weights")
    if np.any((weights < 0) | (weights > 1)):
        raise QyapiError("Weights must be in [0,1]", code="INVALID_ARRAY")
    return weights.astype(np.float32)


def read(pattern, project=None):
    """Read authored fixed and attached weights in [0,1], before frozen overrides."""
    tree = addr.project_or_refuse(project)
    p = addr.pattern_or_refuse(tree, pattern)
    row = mesh._read(tree, p, [], "LOCAL")
    props = p.mesh_object.qmyi_simulation_props
    groups = props.vertex_group_weights(props.fix_pin_group_name, props.attach_pin_group_name)
    row.update(fixed=groups[props.fix_pin_group_name], attached=groups[props.attach_pin_group_name])
    return row


def set_weights(snapshot, *, fixed=None, attached=None):
    """Assign dense weights or update {indices, weights} sparsely in [0,1]."""
    updates = {}
    if fixed is not None:
        updates["fixed"] = fixed
    if attached is not None:
        updates["attached"] = attached
    return mesh.write(snapshot, **updates)
