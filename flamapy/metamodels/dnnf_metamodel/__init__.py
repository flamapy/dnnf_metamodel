from flamapy.core.exceptions import FlamaException
from flamapy.core.manifest import PluginManifest, OperationCapability
from flamapy.core.models.language_level import LanguageLevel, MajorLevel, MinorLevel
from flamapy.metamodels.dnnf_metamodel.models.dnnf_model import locate_d4

# d-DNNF compilation scales further than BDDs for counting. The cost is a placeholder: the
# 2026-11-06 calibration machine had no d4, so this plugin is the one without measured curves.
# It declares no ``calibration``, so the planner only picks it when no calibrated plugin can
# run the operation.
# d4 is a native binary with no PyPI distribution (see models.locate_d4): without it the
# operations fail (the transformation, which only writes the DIMACS file, still runs), so the
# manifest declares the plugin unavailable and the planner never routes to it. The check runs
# once, when the plugin is imported: set FLAMAPY_D4_PATH before that.


def _d4_available() -> bool:
    try:
        locate_d4()
    except FlamaException:
        return False
    return True


_D4_AVAILABLE = _d4_available()

# Costs are estimated milliseconds from the 2026-12-20 calibration: 1,597 models (the SoSyM
# benchmark corpus plus betty synthetic models, 3-18,616 features) on Linux, 300 s cap per step.
# Each value is the 90th percentile of its size bin, counting a failure as the cap, and never
# decreases with the size; the failure curves give the share of the bin that did not finish.
# d4 compiles and counts in every operation, so its time is in the operation curves; building the
# model only writes the CNF.
MANIFEST = PluginManifest(
    name='dnnf',
    calibration='2026-12-20',
    extension='dnnf',
    available=_D4_AVAILABLE,
    unavailable_reason='the d4 compiler is not installed (set FLAMAPY_D4_PATH or put d4 on PATH)',
    supported_level=LanguageLevel(MajorLevel.BOOLEAN, {MinorLevel.GROUP_CARDINALITY}),
    transformation_cost_curve=((25, 1), (50, 2), (100, 3), (200, 6), (500, 24), (2000, 120),
                               (5000, 130), (10000, 460), (18616, 1700)),
    operations={
        'satisfiable': OperationCapability(
            cost_curve=((25, 22), (100, 23), (200, 29), (500, 42), (1000, 270), (2000, 6200),
                        (5000, 290000), (18616, 300000)),
            failure_curve=((1000, 0.0), (2000, 0.01), (5000, 0.1), (18616, 0.27))),
        'configurations_number': OperationCapability(
            cost_curve=((100, 22), (200, 27), (500, 35), (1000, 210), (2000, 6100),
                        (5000, 290000), (18616, 300000)),
            failure_curve=((1000, 0.0), (2000, 0.01), (5000, 0.1), (18616, 0.27))),
    },
)
