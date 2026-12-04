"""Regenerate global routing guides after a widespread placement ECO."""
from pathlib import Path
import sys
from librelane.flows import Flow
from librelane.config import Variable
from librelane.common import Path as ConfigPath
from librelane.flows.classic import Classic
from librelane.steps import Step
from librelane.steps.odb import InsertECOBuffers, OdbpyStep


@Step.factory.register()
class ClearRoutes(InsertECOBuffers):
    id = "NPU.ClearRoutes"
    config_vars = InsertECOBuffers.config_vars + [Variable("NPU_REFINE_PLACEMENT", bool,
        "Refine combinational placement before generating new routing guides.", default=False),
        Variable("NPU_GLOBAL_REFINE", bool, "Run incremental global placement for movable logic.", default=False)]

    def get_script_path(self):
        return str(Path(__file__).with_name("clear_routes.py"))

    def run(self, state_in, **kwargs):
        return OdbpyStep.run(self, state_in, **kwargs)


@Flow.factory.register()
class FreshRoutes(Classic):
    Steps = ([ClearRoutes, Step.factory.get("OpenROAD.GlobalRouting")] +
             Classic.Steps[next(i for i, s in enumerate(Classic.Steps)
                                if s.id == "OpenROAD.DetailedRouting"):])


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hold"))
from flow import PadData


@Flow.factory.register()
class TuneFresh(Classic):
    Steps = [PadData] + FreshRoutes.Steps


@Step.factory.register()
class ClearChanged(InsertECOBuffers):
    id = "NPU.ClearChanged"
    config_vars = InsertECOBuffers.config_vars + [Variable("NPU_REFERENCE_ODB",ConfigPath,
        "Detailed-routed ODB before the selected ECO.")]

    def get_script_path(self):
        return str(Path(__file__).with_name("dirty_routes.py"))

    def run(self, state_in, **kwargs):
        return OdbpyStep.run(self,state_in,**kwargs)


@Flow.factory.register()
class LocalRoute(Classic):
    Steps = [PadData, ClearChanged] + FreshRoutes.Steps[1:]


@Step.factory.register()
class FixedMetalCells(PadData):
    id = "NPU.FixedMetalCells"
    name = "Change cells with matching routed contacts"

    def get_script_path(self):
        return str(Path(__file__).with_name("fixed_metal.py"))


@Flow.factory.register()
class FixedMetal(Classic):
    Steps = [FixedMetalCells] + FreshRoutes.Steps[next(i for i, step in enumerate(FreshRoutes.Steps)
                                                      if step.id == "OpenROAD.CheckAntennas"):]


if __name__ == "__main__":
    from librelane.__main__ import cli
    cli()
