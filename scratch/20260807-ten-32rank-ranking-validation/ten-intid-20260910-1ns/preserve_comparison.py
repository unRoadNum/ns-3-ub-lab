import csv
import hashlib
import io
import json
from collections import defaultdict
from itertools import combinations
from pathlib import Path

root = Path(__file__).resolve().parent
source = root.parent / 'ack-tail-comparison-20260907' / 'comparison.csv'
target = root / 'ten_v3_ub_comparison.csv'
assert not target.exists(), 'Refusing to overwrite existing CSV'
rows = []
for old in csv.DictReader(io.StringIO(source.read_text(encoding='utf-8-sig'))):
    if old['time_step_ns'] != '1':
        continue
    case = old['case_id']
    summary = json.loads((root / case / 'ten_summary.json').read_text())
    record = json.loads((root.parent / 'execution-records' / (case + '.json')).read_text())
    params = summary['model_parameters']
    assert record['status'] == old['ub_status']
    assert summary['status'] == 'completed' and summary['model_version'] == 3
    assert summary['routing']['endpoint_selection_seed'] == int(old['endpoint_selection_seed'])
    assert params['endpoint_injection_seed'] == int(old['endpoint_injection_seed'])
    rows.append(dict(case_id=case, block_id=old['block_id'], algorithm=summary['algorithm']['id'],
        ub_status=old['ub_status'], ub_time_us=old['ub_time_us'] if old['ub_status']=='completed' else '',
        ten_status=summary['status'], ten_time_ns=summary['timing']['total_time_ns'],
        ten_wallclock_ms=summary['runtime']['wallclock_ms'], model_version=3,
        time_step_ns=params['time_step_ns'], mtu_bytes=params['mtu_bytes'], ack_packet_bytes=params['ack_packet_bytes'],
        endpoint_selection_seed=old['endpoint_selection_seed'], endpoint_injection_seed=old['endpoint_injection_seed']))
assert len(rows) == len({r['case_id'] for r in rows}) == 100
with target.open('x', encoding='utf-8', newline='') as handle:
    writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
saved = list(csv.DictReader(target.open(encoding='utf-8', newline='')))
assert saved == [{k: str(v) for k,v in r.items()} for r in rows]
complete = [r for r in saved if r['ub_status']=='completed']
assert len(complete)==98
groups=defaultdict(list)
for r in complete:
    groups[r['block_id']].append(r)
matched=total=0
for group in groups.values():
    for a,b in combinations(group,2):
        t=float(a['ten_time_ns'])-float(b['ten_time_ns'])
        u=float(a['ub_time_us'])-float(b['ub_time_us'])
        matched += ((t>0)-(t<0)) == ((u>0)-(u<0))
        total += 1
over=sum(float(r['ten_time_ns']) > 1000*float(r['ub_time_us']) for r in complete)
assert (matched,total,over)==(187,193,0)
print(json.dumps(dict(rows=len(saved), comparable=len(complete), matched_pairs=matched,
    comparable_pairs=total, overestimates=over, wallclock_98_ms=sum(float(r['ten_wallclock_ms']) for r in complete),
    source_sha256=hashlib.sha256(source.read_bytes()).hexdigest())))
