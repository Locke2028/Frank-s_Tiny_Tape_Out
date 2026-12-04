#!/usr/bin/env python3
"""Rebuild ff_metal_batch3_core from RTL and its recorded ECO recipe.

Run inside the exact LibreLane image pinned by the repository workflow.
No pre-built design output is used as a freshly generated result.
"""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import traceback
from verify import digest, load, save, signoff_scope, verify_design, verify_sta

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
BE = Path('experiments/backend_full_explore_20261126')
SIGNOFF = Path('experiments/signoff_fix_20261128')
TAG = 'final_version'


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def check_hashes(root, expected, label):
    bad = []
    for name, wanted in expected.items():
        path = root / name
        if not path.is_file() or digest(path) != wanted:
            bad.append(name)
    if bad:
        raise RuntimeError(label+' content mismatch: '+str(bad))
    return len(expected)


def prepare(out, pdk):
    project = out / 'project'
    replacements = {'@PROJECT_ROOT@':str(project), '@PDK_ROOT@':str(pdk), '@FINAL_RTL_ROOT@':str(REPO/'src')}
    for source in (HERE/'project').rglob('*'):
        if not source.is_file():
            continue
        target = project / source.relative_to(HERE/'project')
        target.parent.mkdir(parents=True, exist_ok=True)
        content = source.read_text()
        for old, new in replacements.items():
            content = content.replace(old, new)
        if '@PROJECT_ROOT@' in content or '@PDK_ROOT@' in content or '@FINAL_RTL_ROOT@' in content:
            raise ValueError('An input root token was not resolved: '+str(source))
        target.write_text(content)
    return project


def apply_delta(baseline, destination, delta):
    if digest(baseline) != delta['baseline_sha256']:
        raise RuntimeError('Fresh Classic DEF does not match. ECO is withheld; no reference layout is substituted.')
    text = baseline.read_text().splitlines(True)
    for operation in reversed(delta['operations']):
        before = ''.join(text[operation['start']:operation['end']]).encode()
        if hashlib.sha256(before).hexdigest() != operation['old_sha256']:
            raise RuntimeError('ECO source-chunk hash mismatch')
        text[operation['start']:operation['end']] = operation['new_lines']
    destination.write_text(''.join(text))
    if digest(destination) != delta['target_sha256']:
        raise RuntimeError('Consolidated ECO result does not match the recorded target')


def correct_fanout_report(out):
    # Same final correction performed by the archived STA results.py.
    rows = load(out/'rows.json')
    for row in rows:
        if row['rule_violations'] and row['rules']['max_fanout'] >= 0:
            folder = out/str(row['frequency'])/row['case']/row['corner']
            section = (folder/'sta.log').read_text().split('\nRULE max_fanout\n',1)[1].split('\nENDRULE',1)[0]
            for line in section.splitlines():
                fields = line.split()
                if len(fields) == 4 and fields[-1] == '(VIOLATED)':
                    row['rules']['max_fanout'] = int(fields[1])-int(fields[2])
                    save(folder/'parsed.json',row)
    save(out/'rows.json',rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pdk-root',type=Path,default=Path(os.environ.get('PDK_ROOT','/pdk')))
    parser.add_argument('--out',type=Path,default=REPO/'build/final_version')
    parser.add_argument('--prepare-only',action='store_true',help='Check input/PDK hashes and render runtime configs without invoking EDA tools')
    args = parser.parse_args()
    out, pdk = args.out.resolve(), args.pdk_root.resolve()
    if any(ch.isspace() for ch in str(out)+str(pdk)+str(REPO)):
        parser.error('EDA project and PDK paths must not contain whitespace')
    if out == REPO or out == HERE or HERE in out.parents or REPO/'src' in out.parents:
        parser.error('Use a separate generated output directory, normally build/final_version')
    report = out/'reports/reproduction.json'
    if out.exists():
        old = load(report) if report.exists() else {}
        if old.get('status') != 'prepared':
            parser.error('Output already exists; use a new --out path. No run is overwritten.')
    out.mkdir(parents=True,exist_ok=True)
    logs = out/'logs';logs.mkdir(exist_ok=True)
    reports = out/'reports';reports.mkdir(exist_ok=True)
    state = {'status':'running','started_utc':utc(),'target':'ff_metal_batch3_core','tag':TAG,
             'method':'Fresh Classic baseline, strict baseline hash, recorded consolidated ECO delta, fresh FixedMetal signoff, 614-point final STA scope.',
             'project_input_source':'repository sources and ECO recipe; no historical run outputs','stages':[],'checks':{},
             'scope':{'sta':signoff_scope(),
                      'uvm':'Sources and archived evidence are in UVM/; VCS is not executed by this backend workflow.',
                      'formal_sdf':'Archived formal/SDF evidence is not presented as a new GitHub commercial-tool run.',
                      'power':'No power VCD replay is claimed by this backend workflow.'}}
    def record():save(report,state)
    def run(label,command):
        item = {'name':label,'status':'running','started_utc':utc(),'command':list(map(str,command))}
        state['stages'].append(item);state['current_stage']=label;record()
        print('START '+label,flush=True)
        with (logs/(label+'.log')).open('w') as log:
            result = subprocess.run(list(map(str,command)),cwd=str(project),stdout=log,stderr=subprocess.STDOUT)
        item.update(status='passed' if result.returncode==0 else 'failed',returncode=result.returncode,finished_utc=utc());record()
        if result.returncode:
            print('\n'.join((logs/(label+'.log')).read_text(errors='replace').splitlines()[-35:]),flush=True)
            raise RuntimeError(label+' failed; inspect logs/'+label+'.log')
        print('DONE '+label,flush=True)
    record()
    try:
        state['checks']['backend_input_files'] = check_hashes(HERE,load(HERE/'reference/input_hashes.json'),'Backend input')
        state['checks']['final_rtl_files'] = check_hashes(REPO/'src',load(HERE/'reference/final_rtl_hashes.json'),'Final RTL')
        state['checks']['pdk_views'] = check_hashes(pdk,load(HERE/'reference/pdk_view_hashes.json'),'PDK view')
        project = prepare(out,pdk)
        state['project'] = str(project);state['pdk_root']=str(pdk)
        if args.prepare_only:
            state['status']='prepared';record();print(json.dumps(state,indent=2));return 0
        version = subprocess.check_output(['librelane','--version'],text=True).strip()
        if '3.0.14' not in version:
            raise RuntimeError('Expected LibreLane 3.0.14, got '+version)
        state['tool_versions'] = {'librelane':version,'opensta':subprocess.check_output(['sta','-version'],text=True).strip()}
        common = ['--manual-pdk','--pdk-root',pdk,'--pdk','sky130A','-j','1','--run-tag',TAG]
        run('classic',['librelane','--flow','Classic']+common+[project/BE/'config_final_version.json'])
        baseline_run = project/BE/'runs'/TAG
        stages = [p for p in baseline_run.iterdir() if p.is_dir() and p.name[:1].isdigit()]
        if len(stages)!=76:
            raise RuntimeError('Expected the recorded 76-stage Classic flow, got '+str(len(stages)))
        count = check_hashes(baseline_run,load(HERE/'reference/classic_design_hashes.json'),'Classic design checkpoints')
        state['checks']['classic']={'stages':len(stages),'byte_identical_files':count};record()
        delta = load(HERE/'eco_delta.json')
        base = baseline_run/'final/def/tt_um_tiny_bw_classifier.def'
        if digest(base)!=delta['baseline_sha256']:
            raise RuntimeError('Fresh baseline DEF hash differs; ECO replay withheld')
        state['checks']['baseline_def_sha256']=digest(base);record()
        run('final_rtl_synthesis',['librelane','--flow','Classic']+common+['--to','Yosys.Synthesis',project/SIGNOFF/'repair_v1.json'])
        synth = project/SIGNOFF/'runs'/TAG/'06-yosys-synthesis/tt_um_tiny_bw_classifier.nl.v'
        if digest(synth)!=load(HERE/'reference/final_synthesis_hash.json')['sha256']:
            raise RuntimeError('Final RTL synthesis differs from the reference')
        state['checks']['final_rtl_synthesis_equal']=True
        eco = project/SIGNOFF/'resume_20261129'/TAG
        apply_delta(base,eco/'merged.def',delta)
        run('eco_rebuild',['openroad','-exit',eco/'reload.tcl'])
        if (eco/'fresh_drc.rpt').read_text().strip():
            raise RuntimeError('Recorded ECO creates detailed-route DRC errors')
        state['checks']['eco_candidate_files'] = check_hashes(eco,load(HERE/'reference/candidate_hashes.json'),'ECO candidate')
        final_classic_state = next(baseline_run.glob('*-misc-reportmanufacturability/state_out.json'))
        initial = load(final_classic_state)
        initial.update(odb=str(eco/'candidate.odb'),nl=str(eco/'actual.v'),**{'def':str(eco/'merged.def')})
        initial['metrics']['route__drc_errors']=0
        save(eco/'state.json',initial)
        run('fixed_metal_signoff',[sys.executable,project/SIGNOFF/'bridge/fresh_flow.py','--flow','FixedMetal']+common+['--with-initial-state',eco/'state.json',project/SIGNOFF/'bridge/config_final_version.json'])
        final_run = project/SIGNOFF/'bridge/runs'/TAG
        if len([p for p in final_run.iterdir() if p.is_dir() and p.name[:1].isdigit()])!=30:
            raise RuntimeError('Expected 30 final FixedMetal stages')
        final = final_run/'final'
        metrics = load(final/'metrics.json')
        physical_keys = ['magic__drc_error__count','klayout__drc_error__count','design__lvs_error__count','antenna__violating__nets','design__critical_disconnected_pin__count']
        state['checks']['physical'] = {key:metrics[key] for key in physical_keys}
        if not all(float(value)==0 for value in state['checks']['physical'].values()):
            raise RuntimeError('A final physical signoff check failed')
        state['checks']['final_design'] = verify_design(final,HERE/'reference',project,reports);record()
        sta = out/'sta'
        run('sta_614',[sys.executable,project/SIGNOFF/'sta/evaluate.py','--mode','full','--jobs','1','--final',final,'--out',sta])
        correct_fanout_report(sta)
        state['checks']['sta'] = verify_sta(sta,HERE/'reference',reports);record()
        shutil.copytree(final,out/'final')
        state['status']='passed';state['finished_utc']=utc();state['final_artifacts']=str(out/'final');record()
        summary = ['# Exact final-design reproduction','',
            'Fresh RTL-to-Classic build, recorded ECO replay and FixedMetal signoff completed.',
            'All 61 Classic checkpoints, the baseline DEF, all 3 ECO candidate files and final RTL synthesis match their reference hashes.',
            'Final cell locations, routing, netlists, GDS geometry, parasitics and delay data match ff_metal_batch3_core.',
            'All 614 final-signoff STA points pass and match the reference; all 19,034 detailed reports match byte-for-byte.',
            'The unc_hold_0.5 and joint_hold_stress families are not executed in final signoff. Historical expanded-matrix evidence is preserved; its violations are not claimed to be repaired.',
            'Only documented timestamps/paths are normalized for design comparison. Inherited historical routing metrics are reported separately.',
            'UVM sources/evidence are in UVM/. This cloud backend does not claim a new VCS/Formality/SDF/power run.',
            '', 'Machine-readable result: reports/reproduction.json', 'Fresh final deliverables: final/', 'Full stage logs: logs/ and project/']
        (reports/'SUMMARY.md').write_text('\n'.join(summary)+'\n')
        print(json.dumps(state,indent=2),flush=True)
        return 0
    except Exception as error:
        state['status']='failed';state['error']=str(error);state['traceback']=traceback.format_exc();state['finished_utc']=utc();record()
        print(state['traceback'],flush=True)
        return 1


if __name__=='__main__':
    raise SystemExit(main())
