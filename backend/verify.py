"""Compare generated deliverables without rounding or hiding design changes."""
import hashlib
import json
import re
from pathlib import Path


def signoff_scope():
    return load(Path(__file__).resolve().parent / 'project/experiments/signoff_fix_20261128/sta/signoff_scope.json')


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def load(path):
    return json.loads(Path(path).read_text())


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')


def normalized(data, name, roots=()):
    if name.endswith('.gds'):
        result = bytearray(data)
        i = 0
        while i < len(result):
            size = int.from_bytes(result[i:i+2], 'big')
            if size < 4 or i + size > len(result):
                raise ValueError('Malformed GDS record')
            if result[i+2] in (1, 5):
                if size != 28:
                    raise ValueError('Malformed GDS timestamp record')
                result[i+4:i+size] = bytes(size-4)
            i += size
        return bytes(result)
    if name.endswith(('.odb', '.png')):
        return data
    text = data.decode('utf-8')
    for root in sorted(map(str, roots), key=len, reverse=True):
        text = text.replace(root, '<PROJECT>')
    for tag in ('ff_metal_batch3_core', 'final_version'):
        text = text.replace('/'+tag, '/FINAL_TAG').replace('/full_'+tag, '/full_FINAL_TAG')
    if name.endswith('.sdf'):
        text = re.sub(r'\(DATE "[^"]*"\)', '(DATE "<DATE>")', text)
    if name.endswith('.spef'):
        text = re.sub(r'(?m)^\*DATE .*$', '*DATE "<DATE>"', text)
    if name.endswith('.mag'):
        text = re.sub(r'(?m)^timestamp \d+$', 'timestamp <TIMESTAMP>', text)
    return text.encode()


def verify_design(final, reference, project, reports):
    expected = load(reference / 'final_manifest.json')
    actual_names = {str(p.relative_to(final)) for p in final.rglob('*') if p.is_file()}
    if actual_names != set(expected):
        raise ValueError('Final file inventory changed: missing=%r extra=%r' %
                         (sorted(set(expected)-actual_names), sorted(actual_names-set(expected))))
    rows = []
    for name, ref in expected.items():
        path = final / name
        content_hash = hashlib.sha256(normalized(path.read_bytes(), name, (project,))).hexdigest()
        rows.append({'file':name, 'raw_sha256':digest(path), 'raw_equal':digest(path)==ref['sha256'],
                     'normalized_sha256':content_hash, 'normalized_equal':content_hash==ref['normalized_sha256'],
                     'comparison':ref['comparison']})
    save(reports / 'final_file_comparison.json', rows)
    required = [r for r in rows if r['comparison'] != 'inherited_metrics']
    if not all(r['normalized_equal'] for r in required):
        raise ValueError('Final design content changed: '+str([r['file'] for r in required if not r['normalized_equal']]))
    current = load(final / 'metrics.json')
    original = load(reference / 'final_metrics.json')
    initial = load(project / 'experiments/signoff_fix_20261128/bridge/runs/final_version/01-npu-fixedmetalcells/state_in.json')['metrics']
    original_initial = load(reference / 'fixed_metal_initial_metrics.json')
    differences = []
    for key in sorted(set(current)|set(original)):
        if (key in current)!=(key in original) or current.get(key)!=original.get(key):
            inherited = ((key in current)==(key in initial) and current.get(key)==initial.get(key)
                         and (key in original)==(key in original_initial) and original.get(key)==original_initial.get(key))
            differences.append({'metric':key, 'new':current.get(key), 'reference':original.get(key),
                                'new_present':key in current, 'reference_present':key in original,
                                'unchanged_from_respective_initial_states':inherited})
    save(reports / 'inherited_metrics.json', differences)
    if not all(r['unchanged_from_respective_initial_states'] for r in differences):
        raise ValueError('A final metric differs beyond inherited historical routing statistics')
    return {'files':len(rows), 'raw_identical':sum(r['raw_equal'] for r in rows),
            'normalized_identical':sum(r['normalized_equal'] for r in rows),
            'design_content_equal':True, 'historical_metric_differences':len(differences)}


def verify_sta(folder, reference, reports):
    scope = signoff_scope()
    excluded = set(scope['excluded_cases'])
    actual = load(folder / 'rows.json')
    expected = [r for r in load(reference / 'sta_rows.json') if r['case'] not in excluded]
    if len(expected) != scope['expected_points']:
        raise ValueError('Reference point count differs from the declared final signoff scope')
    key = lambda row: (row['frequency'], row['case'], row['corner'])
    keys = list(map(key, actual))
    if len(keys)!=len(set(keys)) or set(keys)!=set(map(key,expected)):
        raise ValueError('Missing, duplicated or additional STA points')
    old = {key(row):row for row in expected}
    differences = []
    for row in actual:
        content = {k:v for k,v in row.items() if k not in ('signature','applied_sdc_sha256')}
        if content != old[key(row)]:
            differences.append({'point':key(row),'new':content,'reference':old[key(row)]})
    save(reports / 'sta_numeric_differences.json', differences)
    expected_hashes = {name:sha for name,sha in load(reference / 'sta_report_hashes.json').items()
                       if Path(name).parts[1] not in excluded}
    if len(expected_hashes) != scope['expected_reports']:
        raise ValueError('Reference report count differs from the declared final signoff scope')
    actual_names = {str(p.relative_to(folder)) for p in folder.rglob('*.rpt')}
    mismatches = []
    for name, wanted in expected_hashes.items():
        path = folder / name
        if not path.exists() or digest(path)!=wanted:
            mismatches.append(name)
    save(reports / 'sta_report_comparison.json', {'expected':len(expected_hashes), 'actual':len(actual_names),
         'different':mismatches, 'missing':sorted(set(expected_hashes)-actual_names),
         'extra':sorted(actual_names-set(expected_hashes))})
    if differences or mismatches or actual_names!=set(expected_hashes):
        raise ValueError('STA numerical results or detailed reports differ from ff_metal_batch3_core')
    if not all(r['passed'] for r in actual):
        raise ValueError('A final signoff point failed')
    return {'points':len(actual), 'passing':sum(r['passed'] for r in actual),
            'accepted_points':len(actual), 'accepted_passing':sum(r['passed'] for r in actual),
            'reference_equal':True, 'raw_reports_identical':len(expected_hashes),
            'scope':scope, 'failures':[key(r) for r in actual if not r['passed']]}
