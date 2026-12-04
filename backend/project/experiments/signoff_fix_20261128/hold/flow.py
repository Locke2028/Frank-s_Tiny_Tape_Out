"""Re-route physical-only, noninverting timing elements and regenerate signoff views."""
from pathlib import Path as File
from librelane.config import Variable
from librelane.common import Path
from librelane.steps import Step
from librelane.steps.odb import InsertECOBuffers,OdbpyStep
from librelane.flows import Flow
from librelane.flows.classic import Classic

@Step.factory.register()
class PadData(InsertECOBuffers):
    id="NPU.PadData"
    name="Insert selected data delay cells and legalize"
    config_vars=InsertECOBuffers.config_vars+[Variable("NPU_PADDING",Path,"ECO chain plan")]
    def get_script_path(self):return str(File(__file__).with_name("pad_odb.py"))
    def run(self,state_in,**kwargs):return OdbpyStep.run(self,state_in,**kwargs)

@Flow.factory.register()
class DataClosure(Classic):
    Steps=[PadData]+Classic.Steps[next(i for i,x in enumerate(Classic.Steps) if x.id=="OpenROAD.DetailedRouting"):]

if __name__=="__main__":
    from librelane.__main__ import cli
    cli()
