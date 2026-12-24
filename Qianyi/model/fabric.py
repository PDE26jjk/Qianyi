import math

from bpy.props import BoolProperty, EnumProperty, FloatVectorProperty, FloatProperty
from bpy.types import PropertyGroup
from bpy.utils import register_classes_factory

from .model_data import ModelData, define_temp_prop


# Small-strain extension under a reference line load of 10 N/m.
def _extension(index):
    def get(self):
        return 1000. / self.membrane_n_m[index]

    def set_value(self, percent):
        self.membrane_n_m[index] = 1000. / percent

    return FloatProperty(name=("Warp", "Weft")[index], get=get, set=set_value,
                         description="Nominal extension at 10 N/m (%) before strain stiffening",
                         min=.0001, max=1000., soft_min=.1, soft_max=20., precision=4)


def _length(index):
    def get(self):
        return 100. * (self.flexural_unm[index] / (9.80665 * self.weight)) ** (1. / 3.)

    def set_value(self, mm):
        self.flexural_unm[index] = 9.80665 * self.weight * (mm / 100.) ** 3

    return FloatProperty(name=("Warp", "Weft")[index], get=get, set=set_value,
                         description="Bending length from rigidity and weight at standard gravity (mm)",
                         min=.001, max=50000., soft_min=5., soft_max=100., precision=3)


def _resistance(field, index, low, high, title):
    """Logarithmic designer view of a coefficient. Reading never clamps stored data."""
    decades = math.log10(high / low)

    def get(self):
        value = getattr(self, field)[index]
        return max(0., min(100., 100. * math.log10(value / low) / decades))

    def set_value(self, value):
        getattr(self, field)[index] = low * 10. ** (decades * value * .01)

    return FloatProperty(name=title, min=0., max=100., default=50., precision=1,
                         description="Relative resistance. Higher values are stiffer",
                         get=get, set=set_value)


class Fabric(PropertyGroup, ModelData):
    physical: BoolProperty(name="Physical fabric", default=False,
                           description="Use absolute stiffness with FEM_BW and GN or AOGS")
    fabric_view: EnumProperty(name="Fabric controls", options={"SKIP_SAVE"}, items=(
        ("DESIGN", "Design", "Higher values resist deformation"),
        ("SWATCH", "Swatch", "Nominal extension and bending length"),
        ("SI", "Units", "Direct membrane and flexural coefficients")))
    stretch_weft: _resistance("membrane_n_m", 1, 10., 100000., "Stretch - Weft")
    stretch_warp: _resistance("membrane_n_m", 0, 10., 100000., "Stretch - Warp")
    shear_resistance: _resistance("membrane_n_m", 2, 1., 10000., "Shear")
    bend_weft: _resistance("flexural_unm", 1, .03, 30000., "Bending - Weft")
    bend_warp: _resistance("flexural_unm", 0, .03, 30000., "Bending - Warp")
    membrane_n_m: FloatVectorProperty(name="Membrane (N/m)", size=3, min=1., max=1.e7,
                                     default=(1000., 1000., 100.), precision=3)
    flexural_unm: FloatVectorProperty(name="Bending (µN·m)", size=2, min=1.e-6, max=1.e9,
                                     default=(30., 30.), precision=4)
    warp_extension: _extension(0)
    weft_extension: _extension(1)
    warp_length: _length(0)
    weft_length: _length(1)

    thickness: FloatProperty(name="thickness", default=0.1, min=0.)
    friction: FloatProperty(name="friction", default=0.03, min=0.)
    weight: FloatProperty(name="weight", default=100., min=1.)
    # Display colour only: it is not part of the simulation payload, it is what
    # the pattern editor's "Solid" display mode fills the pattern with.
    color: FloatVectorProperty(
        name="Color",
        description="Colour this fabric's patterns are filled with in the pattern editor",
        subtype='COLOR',
        size=3,
        default=(0.85, 0.85, 0.9),
        min=0.0,
        max=1.0,
    )
    # cloth dynamic
    stretch: FloatVectorProperty(name="stretch", size=3, default=(1, 1, 1.),min=0.0,max=1.)
    bending: FloatVectorProperty(name="bending", size=3, default=(1, 1, 1.),min=0.01,max=1.)

    @property
    def project(self):
        return self.id_data


# define_temp_prop(Fabric, "project", None)

register, unregister = register_classes_factory((Fabric,))
