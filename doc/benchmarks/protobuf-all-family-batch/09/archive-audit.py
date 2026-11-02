"""Verify compact metadata only, using the baseline verifier's CSV path projection."""
from pathlib import Path
import hashlib
import json
import shutil
import tarfile

output = Path('doc/benchmarks/protobuf-all-family-batch/09')

def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

old = json.loads((output / 'inventory.json').read_text())
for name, item in old.items():
    path = output / name
    assert path.stat().st_size == item['bytes'] and digest(path) == item['sha256'], name
with tarfile.open(output / 'evidence.tar.gz') as archive:
    names = archive.getnames()
    assert not any(name.endswith('.pbtrace') for name in names)
    assert not any(name.startswith('validation/full-warmup-b-diagnostic/view') for name in names)
    excluded = ('control-source', 'control-cache', 'control-build', 'control-source.tar', 'control-tools.tar')
    assert not any(len(Path(name).parts) > 1 and Path(name).parts[0] == 'validation'
                   and Path(name).parts[1] in excluded for name in names)
    required = ['matched-matrix/run-complete.json', 'matched-matrix/acceptance.json',
                'matched-matrix/prelaunch-seal.json', 'matched-matrix/execution-start.json',
                'matched-matrix/launch-bindings.json',
                'validation/full-warmup-b-diagnostic/complete.json',
                'validation/first-stream-diagnostic/metadata-correction.json',
                'failed-raw-anchor-matrix/execution-stop.json',
                'superseded-logical-preparation/superseded-before-execution.json']
    for name in required:
        assert name in names, name
    oracle = json.load(archive.extractfile('matched-matrix/oracles-A/full-batch-views.json'))
    # Same projection as all_family_baseline.verify_full_view: raw source suffix
    # becomes CSV; trace kind/payload bytes are not CSV-view result fields.
    expected = [dict(path=str(Path(row['path']).with_suffix('.csv')),
                     sha256=row['sha256'], bytes=row['bytes'], records=row['records'])
                for row in oracle]
    for case in ('warmup-B', '1-B', '2-B', '3-B', '4-B', '5-B'):
        base = 'matched-matrix/logical-validation/' + case + '/'
        proof = json.load(archive.extractfile(base + 'complete.json'))
        view = json.load(archive.extractfile(base + 'verified-views.json'))
        assert proof['status'] == 'passed' and proof['temporary_view_removed'] is True
        assert view == expected, case
        assert len(view) == 736 and sum(row['records'] for row in view) == 265953028
        assert sum(row['bytes'] for row in view) == 11736029548
for name in ('report.md', 'review.md'):
    assert 'FINAL_' not in (output / name).read_text()
failure = json.loads((output / 'archive09-audit-first-failure.json').read_text())
assert failure['status'] == 'failed' and failure['measurement_and_logical_outcomes_unchanged'] is True
if Path(__file__).resolve() != (output / 'archive-audit.py').resolve():
    shutil.copy2(Path(__file__), output / 'archive-audit.py')
audit = dict(status='passed', artifact_hashes_verified=len(old), archive_members=len(names),
             fresh_complete_view_inventories_verified=6, streams_per_view=736,
             records_per_view=265953028, csv_bytes_per_view=11736029548,
             payload_exclusions_verified=True, failed_and_superseded_histories_present=True,
             placeholders_absent=True, initial_audit_failure_retained=True,
             oracle_projection='Same raw-to-CSV path and field projection as original full-view verifier',
             audit_script_sha256=digest(Path(__file__)),
             scope='Compact artifact audit after generation; no new simulation or performance sample')
(output / 'archive-audit.json').write_text(json.dumps(audit, indent=2) + '\n')
items = {path.name: dict(bytes=path.stat().st_size, sha256=digest(path))
         for path in sorted(output.iterdir()) if path.name != 'inventory.json'}
(output / 'inventory.json').write_text(json.dumps(items, indent=2) + '\n')
print(json.dumps(audit))
