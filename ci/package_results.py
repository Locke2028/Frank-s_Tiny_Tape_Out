#!/usr/bin/env python3
"""Package only the fresh, verified results into Tiny Tapeout artifacts."""
import argparse,hashlib,json,os,re,shutil,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];TOP='tt_um_tiny_bw_classifier'
sys.path.insert(0,str(ROOT/'backend'))
from verify import signoff_scope
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):p.write_text(json.dumps(v,indent=2)+'\n')
p=argparse.ArgumentParser();p.add_argument('--run',default='build/final_version');p.add_argument('--out',default='build/submission');args=p.parse_args()
run=Path(args.run).resolve();out=Path(args.out).resolve()
if ROOT not in run.parents or ROOT not in out.parents:raise SystemExit('Generated paths must be under the repository')
if out.exists():raise SystemExit('Refusing to overwrite existing submission output')
result=json.loads((run/'reports/reproduction.json').read_text());pre=json.loads((run/'precheck/summary.json').read_text())
if result.get('status')!='passed' or not pre.get('passed') or pre.get('checks_passed')!=15:raise SystemExit('A fresh successful backend and all 15 prechecks are required')
scope=signoff_scope();sta=result['checks']['sta']
if (sta.get('scope')!=scope or sta.get('points')!=scope['expected_points']
    or sta.get('passing')!=scope['expected_points'] or sta.get('raw_reports_identical')!=scope['expected_reports']
    or not sta.get('reference_equal') or sta.get('failures')):
 raise SystemExit('All points and reports in the current final signoff scope must pass and match')
final=run/'final';out.mkdir(parents=True);sub=out/'tt_submission';sub.mkdir()
manifest={}
for view,suffix,dest in [('gds','.gds','.gds'),('lef','.lef','.lef'),('pnl','.pnl.v','.v')]:
 source=final/view/(TOP+suffix);target=sub/(TOP+dest)
 if sha(source)!=pre['inputs'][view]['sha256']:raise SystemExit('Precheck did not examine the final submitted '+view)
 shutil.copyfile(source,target);manifest[target.name]={'source':str(source.relative_to(ROOT)),'sha256':sha(target)}
# KLayout is supplied by the fixed image; this converts only the fresh GDS.
import klayout.db as kdb
layout=kdb.Layout();layout.read(str(sub/(TOP+'.gds')));layout.write(str(sub/(TOP+'.oas')))
manifest[TOP+'.oas']={'source':TOP+'.gds','sha256':sha(sub/(TOP+'.oas'))}
lock=json.loads((ROOT/'ci/environment.json').read_text());save(sub/'pdk.json',{'PDK':'sky130A','PDK_VERSION':lock['pdk_revision'],'STD_CELL_LIBRARY':'sky130_fd_sc_hd'})
commit=os.environ.get('GITHUB_SHA','')
if not commit:commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=str(ROOT),text=True).strip()
if not re.fullmatch('[0-9a-f]{40}',commit):raise SystemExit('Expected a real 40-character git commit')
repo=os.environ.get('GITHUB_REPOSITORY','Locke2028/Frank-s_Tiny_Tape_Out');server=os.environ.get('GITHUB_SERVER_URL','https://github.com');runid=os.environ.get('GITHUB_RUN_ID','')
save(sub/'commit_id.json',{'app':'Tiny NPU exact backend and ECO reproduction','repo':server+'/'+repo,'commit':commit,'workflow_url':server+'/'+repo+'/actions/runs/'+runid if runid else ''})
for name in ['info.yaml','LICENSE']:shutil.copyfile(ROOT/name,out/name)
shutil.copytree(ROOT/'docs',out/'docs')
render=run/'gds_render';render.mkdir();shutil.copyfile(final/'render'/(TOP+'.png'),render/'gds_render.png')
save(run/'reports/submission_manifest.json',manifest)
summary=run/'reports/github_summary.md'
summary.write_text('# Final Tiny NPU build\n\n- Fresh Classic + ECO + FixedMetal design matches the reference.\n- All 19,034 detailed STA reports match byte-for-byte.\n- Timing: 614/614 final signoff points pass.\n- The two additional 0.5 ns hold stress families are not executed; historical expanded-matrix evidence is preserved, not repaired.\n- Tiny Tapeout precheck: 15/15 pass.\n- Template RTL and gate-level tests are skipped; no new hosted UVM/commercial verification run is claimed.\n\nArtifacts: `final_version-results`, `tt_submission`, `gds_render`.\n')
print(json.dumps({'status':'passed','submission':str(out),'files':manifest},indent=2))
