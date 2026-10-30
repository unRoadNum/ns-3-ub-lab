#!/usr/bin/env python3
"""Run the feedback/recovery timing follow-up using the existing sweep observer and metrics."""
import argparse
import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent
SOURCE = ROOT.parent / '20261030-roce-dcqcn-sweep' / 'sweep.py'
spec = importlib.util.spec_from_file_location('incast_sweep', SOURCE)
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)
engine.ROOT = ROOT
engine.RESULTS = ROOT / 'results'


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('action', choices=['prepare', 'run'])
    parser.add_argument('--stage', required=True)
    args = parser.parse_args()
    if args.action == 'prepare':
        if args.stage != 'timer-screen':
            parser.error('confirmation inputs are registered before execution; use run')
        items = []
        for cnp in (50, 25, 10, 5):
            for recovery in (55, 25, 10, 5, 2):
                for ai in (40, 400):
                    overrides = dict(AlphaGain='0.0625', AlphaUpdateIntervalNs='5000',
                                     CnpIntervalNs=str(cnp * 1000),
                                     RateIncreaseTimerNs=str(recovery * 1000),
                                     RateAi=f'{ai}Mbps')
                    items.append((f'cnp{cnp}-timer{recovery}-ai{ai}',
                                  'CnpIntervalNs x RateIncreaseTimerNs x RateAi', overrides))
        engine.register(args.stage, items, chunks=16)
        return 0
    matrix = engine.read_json(ROOT / 'matrix.yaml', [])
    if args.stage not in {row['block_id'] for row in matrix}:
        parser.error('stage is not registered in matrix.yaml')
    return int(engine.run(args.stage))


if __name__ == '__main__':
    raise SystemExit(main())
