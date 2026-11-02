"""Production recorder stress: buffered owners, FD reopen and within-producer order."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_families import ROOT, TOOLS

sys.path.insert(0, str(TOOLS))
from trace_analysis.api import open_trace, export_trace
from trace_analysis.batch_trace import envelope


class BatchParallelRecorderTest(unittest.TestCase):
    def test_batched_reopen_stream_order_and_rank_archive_contract(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(os.environ.get('UB_BATCH_PARALLEL_FIXTURES', temporary)) / 'layout'
            result = subprocess.run(
                [str(ROOT/'build/utils/ns3.44-test-runner'), '--test-name=unified-bus-protobuf-trace',
                 '--tempdir=' + str(Path(temporary)/'test-runner'), '--verbose'],
                env={**os.environ, 'UB_PROTOBUF_TEST_OUTPUT': str(root/'ports'),
                     'UB_PROTOBUF_RANK_OUTPUT': str(root/'ranks')}, cwd=ROOT,
                capture_output=True, text=True, timeout=90)
            root.mkdir(parents=True, exist_ok=True)
            (root/'recorder.log').write_text(result.stdout+result.stderr)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            for encoding in ('protobuf','protobuf-batch'):
                for mode in ('reopen','concurrent'):
                    case = root/'ports'/('batch' if encoding.endswith('batch') else '')/mode
                    archive = case/('runlog/protobuf' if encoding.endswith('batch') else 'protobuf')
                    files = sorted(archive.glob('*.pbtrace'))
                    self.assertEqual(len(files), 4)
                    for path in files:
                        with open_trace(path) as reader:
                            rows = [r.fields for r in reader]
                            count = 1025 if encoding.endswith('batch') else 200
                            self.assertEqual([r['time_ps'] for r in rows], list(range(count)))
                            self.assertEqual([r['packet_size_bytes'] for r in rows], list(range(count)))
                            self.assertTrue(all(r['event']=='Port Tx' and r['port_id']==0 for r in rows))
                            self.assertEqual(reader.status.state,'complete')
                    if encoding.endswith('batch'):
                        self.assertEqual(export_trace(case,output_dir=case/'view')['records_exported'],4100)
                case = root/'ranks'/('batch' if encoding.endswith('batch') else '')
                archive = case/('runlog/protobuf' if encoding.endswith('batch') else 'protobuf')
                manifest = json.loads((archive/'manifest.json').read_text())
                self.assertEqual([r['rank'] for r in manifest['ranks']],[0,1,2])
                self.assertEqual(manifest['ranks'][1]['files'],[])
                paths = sorted(archive.glob('rank_*/*.pbtrace'))
                self.assertEqual(len(paths),2)
                self.assertEqual(paths[0].name,paths[1].name)
                for path in paths:
                    with open_trace(path) as reader:
                        self.assertEqual([r.fields['time_ps'] for r in reader],[42])
                        self.assertEqual(reader.status.state,'complete')
                if encoding.endswith('batch'):
                    self.assertEqual(export_trace(case,output_dir=case/'view')['records_exported'],2)

    def test_buffered_owner_pressure_preserves_every_producer_sequence(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(os.environ.get('UB_BATCH_PARALLEL_FIXTURES', temporary)) / 'budget'
            result = subprocess.run(
                [str(ROOT/'build/utils/ns3.44-test-runner'), '--test-name=unified-bus-trace-batch',
                 '--tempdir=' + str(Path(temporary)/'test-runner'), '--verbose'],
                env={**os.environ, 'UB_BATCH_BUDGET_OUTPUT': str(root)}, cwd=ROOT,
                capture_output=True, text=True, timeout=90)
            root.mkdir(parents=True, exist_ok=True)
            (root/'recorder.log').write_text(result.stdout+result.stderr)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            for mode in ('small', 'normal'):
                case = root/mode
                snapshot = json.loads((case/'budget.json').read_text())
                self.assertEqual(snapshot['records'], 16385)
                self.assertLessEqual(snapshot['sampled_owner_max_bytes'], snapshot['high_water_bytes'])
                # Queue's independent encoder is outside writer budget/scratch accounting.
                self.assertEqual(snapshot['normal_reserved_bytes'], 0)
                self.assertLessEqual(snapshot['peak_open_files'], 4)
                self.assertEqual(snapshot['final_current_bytes'], 0)
                if mode == 'normal':
                    self.assertLessEqual(snapshot['normal_peak_bytes'], 4*snapshot['high_water_bytes'])
                files = sorted((case/'runlog/protobuf').glob('*.pbtrace'))
                self.assertEqual(len(files), 32)
                count = 0
                column_blocks = 0
                for path in files:
                    with open_trace(path) as reader:
                        port = reader.stream.owner['port']
                        groups = {}
                        large = []
                        for record in reader:
                            row = record.fields
                            if row['priority'] is None:
                                self.assertEqual(sum(len(values) for values in groups.values()), 512)
                                large.append(row)
                            else:
                                self.assertEqual(row['event'], 'future event')
                                self.assertEqual(row['source'], 'future source')
                                self.assertEqual(row['port_id'], 99)
                                self.assertEqual(row['in_port'], 0)
                                groups.setdefault(row['priority'], []).append(row['time_ps'])
                            count += 1
                        self.assertEqual(reader.status.state, 'complete')
                    # Preserve actual order inside each producer's subsequence.
                    # Do not sort records or assert a global order between producers.
                    expected = ({port//8: list(range(port%8,4096,8))} if mode == 'normal' else
                                {thread:list(range((port-thread)%32,4096,32)) for thread in range(4)})
                    self.assertEqual(groups, expected, path.name)
                    self.assertEqual(len(large), int(port == 0))
                    if large: self.assertEqual(large[0]['event'], 'x'*(256*1024))
                    with open_trace(path) as framing:
                        while (length := framing._length()):
                            representation, _, _ = envelope(framing._read(length-1))
                            column_blocks += representation == 1
                self.assertEqual(count, 16385)
                if mode == 'normal': self.assertGreater(column_blocks, 0)
                info = export_trace(case, output_dir=case/'view')
                self.assertTrue(info['input_set_complete'])
                self.assertEqual(info['records_exported'], count)
                self.assertFalse((case/'partial-runlog/protobuf/manifest.json').exists())

    def test_queue_independent_buffer_preserves_owner_transfer_and_tail(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            result = subprocess.run(
                [str(ROOT/'build/utils/ns3.44-test-runner'),
                 '--test-name=unified-bus-trace-batch',
                 '--tempdir=' + str(root/'test-runner'), '--verbose'],
                env={**os.environ, 'UB_QUEUE_ROLLBACK_OUTPUT': str(root)},
                cwd=ROOT, capture_output=True, text=True, timeout=90)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            path = root/'runlog/protobuf/QueueTrace_node_0_port_3.pbtrace'
            with open_trace(path) as reader:
                rows = [record.fields for record in reader]
                self.assertEqual(reader.status.state, 'complete')
            self.assertEqual([row['time_ps'] for row in rows], list(range(2051)))
            self.assertEqual([row['total_bytes'] for row in rows], list(range(2051)))
            self.assertTrue(all(row['port_id'] == 99 and row['in_port'] == 0 for row in rows))
            info = export_trace(root, output_dir=root/'view')
            self.assertTrue(info['input_set_complete'])
            self.assertEqual(info['records_exported'], 2051)


if __name__ == '__main__':
    unittest.main()
