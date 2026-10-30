#!/usr/bin/env python3
"""Parallel length/parameter confirmation using the existing RoCE sweep execution path."""
import argparse
import concurrent.futures
import csv
import importlib.util
import json
import math
import pathlib
import time

ROOT = pathlib.Path(__file__).resolve().parent
REPO = ROOT.parents[1]
SOURCE = ROOT.parent/'20261030-roce-dcqcn-sweep/sweep.py'
spec = importlib.util.spec_from_file_location('incast_engine', SOURCE)
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)
engine.ROOT, engine.RESULTS = ROOT, ROOT/'results'
SIZES = [.25, 1, 4, 16, 64, 128]
FIXED = [(50,55,400), (10,5,40), (10,5,400), (5,2,40), (5,2,400), (20,10,100)]


def profile(cnp, timer, ai):
    return f'c{cnp}-t{timer}-a{ai}'


def overrides(cnp, timer, ai):
    return dict(CnpIntervalNs=str(cnp*1000), RateIncreaseTimerNs=str(timer*1000),
                RateAi=f'{ai}Mbps', AlphaGain='0.0625', AlphaUpdateIntervalNs='5000')


def window_metrics(bins, begin, end, width):
    lo = math.ceil((begin+.2*(end-begin))/width)*width
    hi = math.floor((begin+.8*(end-begin))/width)*width
    if hi <= lo:
        return dict(valid=False, start_ns=lo*10000, end_ns=hi*10000, bin_count=0)
    rates = [sum(v for k,v in b.items() if lo <= k < hi)*8/((hi-lo)*10000) for b in bins]
    samples, empty = [], 0
    for k in range(lo, hi, width):
        values = [sum(b.get(i,0) for i in range(k,k+width))*8/(width*10000) for b in bins]
        if sum(values):
            samples.append(engine.jain(values))
        else:
            empty += 1
    return dict(valid=True, start_ns=lo*10000, end_ns=hi*10000, bin_count=(hi-lo)//width,
                per_flow_gbps=rates, aggregate_gbps=sum(rates),
                jain=engine.jain(rates) if sum(rates) else None,
                p10=engine.quantile(samples,.1), empty_bin_fraction=empty/((hi-lo)//width))


def metrics(path):
    bins, duplicates = [{} for _ in range(4)], 0
    with path.open() as stream:
        for row in csv.DictReader(stream):
            src, destination = int(row['source']), int(row['destination'])
            assert 0 <= src < 4 and destination == 4
            k = int(row['bin_start_ns'])//10000
            bins[src][k] = bins[src].get(k,0)+int(row['unique_payload_bytes'])
            duplicates += int(row['duplicate_payload_bytes'])
    totals = [sum(b.values()) for b in bins]
    populated = [[k for k,v in b.items() if v] for b in bins]
    result = dict(unique_bytes=totals, duplicate_bytes=duplicates,
                  measurement_valid=all(populated), steady_aggregate_gbps=None,
                  jain=None, p10_bin_jain=None, long_window=False)
    if not all(populated):
        return result
    begin, end = max(min(k) for k in populated), min(max(k)+1 for k in populated)
    result.update(common_active_start_ns=begin*10000, common_active_end_ns=end*10000)
    for width, name in [(1,'window_10us'), (10,'window_100us')]:
        result[name] = window_metrics(bins, begin, end, width)
    w = result['window_100us']
    if w['valid']:
        result.update(steady_aggregate_gbps=w['aggregate_gbps'], jain=w['jain'],
                      p10_bin_jain=w['p10'], long_window=w['bin_count']>=10,
                      steady_start_ns=w['start_ns'], steady_end_ns=w['end_ns'])
    return result


def ledger(matrix, results):
    lines = ['# Run ledger', '', 'continue_full_matrix; independent simulation workers; aggregate files have one writer.', '',
             '| Case | Stage | Status | Exit | Wall s | Long window | Jain 100us |',
             '| --- | --- | --- | ---: | ---: | --- | ---: |']
    for row in matrix:
        r = results.get(row['case_id'], {})
        lines.append(f"| {row['case_id']} | {row['block_id']} | {r.get('status','pending')} | {r.get('returncode','')} | {r.get('elapsed_seconds','')} | {r.get('long_window','')} | {r.get('jain','')} |")
    (ROOT/'run-ledger.md').write_text('\n'.join(lines)+'\n')


def register(stage, configurations):
    """Use existing case writer, then add explicit length-study metadata before execution."""
    matrix = engine.read_json(ROOT/'matrix.yaml', [])
    known = {r['case_id'] for r in matrix}
    groups = {}
    for key, size, gap, chunks, run, cnp, timer, ai in configurations:
        if key in known:
            raise ValueError(f'already registered: {key}')
        groups.setdefault((size,gap,chunks,run), []).append(
            (key, 'CNP x recovery x AI x length/arrival', overrides(cnp,timer,ai)))
        known.add(key)
    for (size,gap,chunks,run), items in groups.items():
        engine.register(stage, items, size_mib=size, chunks=chunks, start_gap_ns=gap, rng_run=run)
    matrix = engine.read_json(ROOT/'matrix.yaml', [])
    for row in matrix:
        row['bytes_per_flow'] = int(row['size_mib']*1024**2)
        o = row['overrides']
        row['profile'] = profile(int(o['CnpIntervalNs'])//1000,
                                 int(o['RateIncreaseTimerNs'])//1000,
                                 int(o['RateAi'].removesuffix('Mbps')))
        row['arrival'] = 'staggered' if row['start_gap_ns'] else 'sync'
        row['role'] = 'control' if row['profile']=='c50-t55-a400' else 'treatment'
    (ROOT/'matrix.yaml').write_text(json.dumps(matrix,indent=2)+'\n')
    ledger(matrix, {r['case_id']:r for r in engine.read_json(ROOT/'results/summary.json', [])})


def prepare(stage):
    configs = []
    if stage=='canary':
        for size in [.25,64,128]:
            configs.append((f'canary-{size:g}m',size,0,16,1,5,2,40))
    elif stage=='screen':
        for c in [5,10,20,50]:
            for t in [2,5,10,25,55]:
                for a in [40,100,200,400,800]:
                    configs.append((f'screen-{profile(c,t,a)}',64,0,16,1,c,t,a))
    else:
        selection = engine.read_json(ROOT/'profiles.json', None)
        if selection is None:
            raise ValueError('select profiles after screen, before generating confirmations')
        for c,t,a in selection['profiles']:
            for size in (SIZES if stage=='length' else [.25,1,4]):
                for arrival in ['sync','staggered']:
                    gap = 0 if arrival=='sync' else min(2000000,int(size*1024**2*8/25/20))
                    for run in ([1,2,3] if stage=='length' else [1]):
                        chunks = 16 if stage=='length' else 1
                        key=f'{stage}-{profile(c,t,a)}-{size:g}m-{arrival}-r{run}'
                        configs.append((key,size,gap,chunks,run,c,t,a))
    register(stage, configs)


def select():
    rows = engine.read_json(ROOT/'results/summary.json', [])
    screen = [r for r in rows if r['block_id']=='screen']
    if len(screen)!=100:
        raise ValueError('all 100 screen cases must finish before selection')
    excluded = {profile(*p) for p in FIXED}
    eligible = [r for r in screen if r['profile'] not in excluded and r['status']=='success'
                and r['long_window'] and (r['steady_aggregate_gbps'] or 0)>=95
                and (r['jain'] or 0)>=.98 and (r['p10_bin_jain'] or 0)>=.95]
    fallback = None
    if len(eligible)<2:
        fallback = 'fewer than two profiles at95Gbps; use predeclared90Gbps threshold'
        eligible = [r for r in screen if r['profile'] not in excluded and r['status']=='success'
                    and r['long_window'] and (r['steady_aggregate_gbps'] or 0)>=90
                    and (r['jain'] or 0)>=.98 and (r['p10_bin_jain'] or 0)>=.95]
    if len(eligible)<2:
        raise ValueError('fewer than two profiles meet even the90Gbps fallback; record plan revision')
    first = max(eligible,key=lambda r:(r['payload_goodput_gbps'],-r['pfc_pauses'],-r['cnp_received']))
    second = max((r for r in eligible if r['case_id']!=first['case_id']),
                 key=lambda r:(r['p10_bin_jain'],-r['pfc_pauses'],r['payload_goodput_gbps']))
    profiles = [list(p) for p in FIXED]
    for r in [first,second]:
        o = r['overrides']
        profiles.append([int(o['CnpIntervalNs'])//1000,int(o['RateIncreaseTimerNs'])//1000,
                         int(o['RateAi'].removesuffix('Mbps'))])
    path=ROOT/'profiles.json'
    if path.exists():
        raise ValueError('profiles already selected')
    path.write_text(json.dumps(dict(profiles=profiles, selected_screen_cases=[first['case_id'],second['case_id']],
                                    eligible_count=len(eligible),fallback=fallback),indent=2)+'\n')
    print(path.read_text())


def run_one(row):
    # Engine's correctness checks are reused. Its performance flag uses 100us metrics;
    # the length-study classification below explicitly excludes transient-only windows.
    r = engine.run_case(row, metric_reader=metrics)
    demo = engine.load_demo()
    records = demo.records((ROOT/'results'/row['case_id']/'console.log').read_text(),'RESULT')
    fcts = []
    try:
        for source in range(4):
            own = [v for v in records if int(v['endpoint'])==source and v['status']=='SUCCESS']
            fcts.append(max(int(v['finish_ns']) for v in own)-min(int(v['submit_ns']) for v in own)
                        if len(own)==row['chunks'] else None)
    except (KeyError,ValueError,TypeError) as error:
        fcts = [None]*4
        r['fct_parse_error'] = str(error)
    r['per_flow_fct_ns'] = fcts
    r['fct_max_min_ratio'] = max(fcts)/min(fcts) if all(fcts) else None
    if r['status']!='success':
        comparison='inconclusive'
    elif not r['long_window']:
        comparison='transient_only'
    else:
        comparison='matched' if (r['steady_aggregate_gbps']>=95 and r['jain']>=.98
                                and (r['p10_bin_jain'] or 0)>=.95) else 'mismatched'
    r['comparison_status'] = comparison
    r['tuning_goal_matched'] = comparison=='matched'
    (ROOT/'results'/row['case_id']/'summary.json').write_text(json.dumps(r,indent=2)+'\n')
    return r


def run(stage, jobs):
    matrix = engine.read_json(ROOT/'matrix.yaml', [])
    if stage not in {r['block_id'] for r in matrix}:
        raise ValueError('stage is not registered')
    results = {r['case_id']:r for r in engine.read_json(ROOT/'results/summary.json', [])}
    # Recover only complete per-case records if a previous aggregate write was interrupted.
    for row in matrix:
        path=ROOT/'results'/row['case_id']/'summary.json'
        if row['case_id'] not in results and path.exists():
            r=json.loads(path.read_text())
            if 'per_flow_fct_ns' in r:
                results[row['case_id']]=r
    pending = [r for r in matrix if r['block_id']==stage and r['case_id'] not in results]
    started=time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        futures={pool.submit(run_one,row):row for row in pending}
        for future in concurrent.futures.as_completed(futures):
            try:
                r=future.result()
            except Exception as error:
                row=futures[future]
                r={**row,'status':'failed','returncode':None,
                   'failure_category':'runner_exception',
                   'runner_error':f'{type(error).__name__}: {error}',
                   'comparison_status':'inconclusive','per_flow_fct_ns':[None]*4}
                directory=ROOT/'results'/row['case_id']
                directory.mkdir(parents=True,exist_ok=True)
                (directory/'summary.json').write_text(json.dumps(r,indent=2)+'\n')
            results[r['case_id']]=r
            ordered=[results[row['case_id']] for row in matrix if row['case_id'] in results]
            (ROOT/'results/summary.json').write_text(json.dumps(ordered,indent=2)+'\n')
            ledger(matrix,results)
    report=dict(stage=stage,jobs=jobs,new_cases=len(pending),wall_seconds=round(time.monotonic()-started,3))
    (ROOT/'results'/f'{stage}-execution.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))
    return int(any(r['status']!='success' for r in results.values() if r['block_id']==stage))


def main():
    parser=argparse.ArgumentParser(__doc__)
    parser.add_argument('action',choices=['prepare','run','select'])
    parser.add_argument('--stage',choices=['canary','screen','length','single-wr'])
    parser.add_argument('--jobs',type=int,default=4)
    args=parser.parse_args()
    if args.action=='select':
        select()
        return 0
    if not args.stage or not 1<=args.jobs<=8:
        parser.error('stage and jobs in1..8 are required')
    if args.action=='prepare':
        prepare(args.stage)
        return 0
    return run(args.stage,args.jobs)


if __name__=='__main__':
    raise SystemExit(main())
