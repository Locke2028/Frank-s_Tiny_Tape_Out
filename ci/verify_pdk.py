#!/usr/bin/env python3
"""Check the acquired PDK identity and every recorded backend view."""
import argparse,hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
p=argparse.ArgumentParser();p.add_argument('--pdk-root',required=True);args=p.parse_args()
r=Path(args.pdk_root).resolve();lock=json.loads((ROOT/'ci/environment.json').read_text());views=json.loads((ROOT/'backend/reference/pdk_view_hashes.json').read_text())
expected={'sky130A/SOURCES':lock['source_manifest_sha256'],'sky130A/.config/nodeinfo.json':lock['nodeinfo_sha256']};expected.update(views)
bad=[name for name,h in expected.items() if not (r/name).is_file() or sha(r/name)!=h]
if bad:raise SystemExit('PDK differs from the verified environment: '+repr(bad))
print(json.dumps({'status':'passed','revision':lock['pdk_revision'],'checked_files':len(expected)}))
