"""Typed metric ingestion is characterized against the existing CSV coercion."""

import sys
import unittest

from test_families import TOOLS

sys.path.insert(0, str(TOOLS))
from trace_analysis.cal_throughput import PortAccumulator
from trace_analysis.task_statistics import extract_packet_fields_csv, extract_task_fields_csv


class PythonMetricIngestionTest(unittest.TestCase):
    def test_original_task_packet_coercion_includes_zero_and_extremes(self):
        for time in (0, 1, -1, 2**53+1, 2**63-1, -(2**63)):
            for task in (0, 2**64-1):
                for event, extractor, expected in (
                    ('WQE Starts', extract_task_fields_csv, 'Starts'),
                    ('WQE Completes', extract_task_fields_csv, 'Completes'),
                    ('Mem Task Starts', extract_task_fields_csv, 'Starts'),
                    ('MEM Task Completes', extract_task_fields_csv, 'Completes'),
                    ('First Packet Sends', extract_packet_fields_csv, 'First Packet Sends'),
                    ('Last Packet ACKs', extract_packet_fields_csv, 'Last Packet ACKs'),
                ):
                    row = dict(time_ps=str(time), task_id=str(task), event=event)
                    self.assertEqual(extractor(row), dict(task_id=str(task),
                        timestamp=float(str(time))/1_000_000.0, event=expected))
        self.assertIsNone(extract_packet_fields_csv(dict(time_ps='0', task_id='', event='Last Packet ACKs')))
        self.assertEqual(extract_task_fields_csv(dict(time_ps=' ',time_ns='0',task_id='0',event='WQE Starts')),
                         dict(task_id='0',timestamp=0.0,event='Starts'))

    def test_numeric_port_ingestion_matches_original_csv_endpoint_accounting(self):
        rows = [dict(time_ps=time, event=event, packet_size_bytes=size)
                for time, event, size in ((0,'Port Rx',5), (0,'Port Tx',7),
                    (2**53+1,'Port Rx',11), (-1,'Port Tx',13),
                    (2**63-1,'Port Rx',17), (-(2**63),'Port Tx',19),
                    (0,'Port Rx',0), (1,'Port Tx',0))]
        for event, subtract_last in (('Port Rx',False),('Port Tx',True)):
            csv_input, typed = PortAccumulator(event,subtract_last), PortAccumulator(event,subtract_last)
            for row in rows:
                csv_input.add({key:str(value) for key,value in row.items()})
                typed.add_typed(row)
            self.assertEqual(typed.result(), csv_input.result())
            self.assertEqual(typed.first_packet_size, csv_input.first_packet_size)
            self.assertEqual(typed.last_packet_size, csv_input.last_packet_size)


if __name__ == '__main__':
    unittest.main()
