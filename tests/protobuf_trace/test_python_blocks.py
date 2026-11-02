"""Rows and validated field batches share completion, recovery and selection."""

import csv
import io
import sys
import unittest

from test_families import TOOLS

sys.path.insert(0, str(TOOLS))
from trace_analysis.api import open_trace, open_recovery_trace, export_trace
from trace_analysis import test_batch_trace as batch_fixtures
from trace_analysis import test_protobuf_trace as original_fixtures
from trace_analysis import test_queue_batch_experiment as queue_fixtures
from trace_analysis.trace_types import TraceFormatError
from trace_analysis.trace_export import _csv_fields


class PythonFieldBatchTest(unittest.TestCase):
    setUp = batch_fixtures.BatchTraceTest.setUp
    archive = batch_fixtures.BatchTraceTest.archive

    def port(self):
        return self.classes['PortBatch'](count=3,first_time_ps=0,delta_ps=[0,-1],
                                        port_id=99,events=[1,2,1],packet_size_bytes=[0,2**32-1,7])

    def test_original_rows_complete_all_three_rows_before_footer(self):
        path = self.archive(3, [(1,3,self.port())])
        with open_trace(path) as reader:
            self.assertEqual([r.fields['time_ps'] for r in reader], [0,0,-1])
            self.assertEqual(reader.status.records_read,3)
            self.assertEqual(reader.status.state,'complete')

    def test_row_batch_interleaving_does_not_replay_consumed_rows(self):
        raw = self.classes['PortRecord'](time_ps=9,event=2,port_id=0,packet_size_bytes=11)
        path = self.archive(3,[(1,3,self.port()),(0,1,raw)])
        with open_trace(path) as reference:
            expected = [r.fields for r in reference]
            payload = reference.payload_bytes
        with open_trace(path) as reader:
            self.assertEqual(next(reader).fields,expected[0])
            batches = reader.iter_field_batches()
            self.assertEqual(next(batches),expected[1:3])
            self.assertEqual(reader.status.records_read,3)
            self.assertEqual(next(reader).fields,expected[3])
            self.assertEqual(list(batches),[])
            self.assertEqual(reader.payload_bytes,payload)
            self.assertEqual(reader.status.records_read,4)
            self.assertEqual(reader.status.state,'complete')

    def test_unread_tail_stays_unchecked_and_validate_remaining_finishes(self):
        path=self.archive(3,[(1,3,self.port())])
        with open_trace(path) as reader:
            self.assertEqual(len(next(reader.iter_field_batches())),3)
            self.assertEqual(reader.status.state,'unchecked')
            self.assertEqual(reader.validate_remaining().state,'complete')
            self.assertEqual(reader.status.records_read,3)

    def test_close_after_interleaving_cannot_expose_pending_rows(self):
        path=self.archive(3,[(1,3,self.port()),(1,3,self.port())])
        with open_trace(path) as reader:
            batches=reader.iter_field_batches()
            self.assertEqual(len(next(batches)),3)
            next(reader)
            self.assertEqual(reader.status.records_read,4)
            reader.close()
            with self.assertRaises(ValueError):next(batches)
            self.assertEqual(reader.status.records_read,4)

    def test_bad_last_row_exposes_no_row_and_recovery_stops_before_block(self):
        good=self.port();bad=self.port();bad.events[2]=0
        path=self.archive(3,[(1,3,good),(1,3,bad)])
        with open_trace(path) as reader:
            batches=reader.iter_field_batches();self.assertEqual(len(next(batches)),3)
            stop=reader.status.bytes_read
            for _ in range(2):
                with self.assertRaises(TraceFormatError):
                    if reader.status.state=='failed':reader.validate_remaining()
                    else:next(batches)
            self.assertEqual(reader.status.records_read,3)
            self.assertEqual(reader.status.state,'failed')
        with open_recovery_trace(path) as reader:
            self.assertEqual(sum(len(rows) for rows in reader.iter_field_batches()),3)
            self.assertEqual(reader.status.state,'partial')
            self.assertEqual(reader.status.stop_offset,stop)
        output=self.root/'filtered'
        with self.assertRaises(TraceFormatError):export_trace(files=[path],output_dir=output,max_records=1)
        self.assertFalse(output.exists())

    def test_frozen_v1_and_experimental_v2_rows_equal_batches(self):
        for fixture in (original_fixtures.ProtobufTraceTest('runTest'),
                        queue_fixtures.QueueBatchExperimentTest('runTest')):
            fixture.setUp();self.addCleanup(fixture.doCleanups)
            if isinstance(fixture,queue_fixtures.QueueBatchExperimentTest):fixture.write([fixture.good,fixture.good])
            with open_trace(fixture.path) as reader:expected=[r.fields for r in reader]
            with open_trace(fixture.path) as reader:
                self.assertEqual([r for batch in reader.iter_field_batches() for r in batch],expected)
                self.assertEqual(reader.status.state,'complete')
                self.assertEqual(reader.status.records_read,len(expected))

    def test_flat_csv_views_match_original_formatter_with_quoted_open_labels(self):
        label='future,\n"quoted"'
        frames={
            1:self.classes['TaskBatch'](count=2,first_time_ps=0,delta_ps=[-1],
                event_dictionary=[label],event_id=[0,0],presence=[0,0],task_id=[0,2**32-1]),
            2:self.classes['PacketBatch'](count=2,first_time_ps=0,delta_ps=[-1],
                event_dictionary=[label],event_id=[0,0],transport_dictionary=['future'],
                transport_id=[0,0],presence=[0,0]),
            3:self.port(),
            5:self.classes['QueueBatchExperiment'](count=2,encoding_flags=7,first_time_ps=0,
                delta_ps=[-1],event_dictionary=[label],event_id=[0,0],
                source_dictionary=['future'],source_id=[0,0],presence=[0,0],port_id=0),
        }
        for kind,batch in frames.items():
            path=self.archive(kind,[(1,batch.count,batch)])
            with open_trace(path) as reader:
                reference=io.StringIO(newline='')
                writer=csv.DictWriter(reference,fieldnames=reader.columns,lineterminator='\n')
                writer.writeheader()
                for record in reader:writer.writerow(_csv_fields(record))
            destination=self.root/('flat-'+str(kind))
            info=export_trace(files=[path],output_dir=destination)
            self.assertEqual(info['records_exported'],batch.count)
            self.assertEqual((destination/path.with_suffix('.csv').name).read_bytes(),
                             reference.getvalue().encode())


if __name__=='__main__':
    unittest.main()
