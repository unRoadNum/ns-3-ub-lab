#!/usr/bin/env python3
"""Prepare, run, and analyze the RoCE incast sweep; standard library only."""
import argparse
import csv
import datetime
import importlib.util
import json
import math
import pathlib
import statistics
import subprocess
import time

ROOT = pathlib.Path(__file__).resolve().parent
REPO = ROOT.parents[1]
RESULTS = ROOT / 'results'
BINARY = REPO / 'build/scratch/ns3.44-roce-quick-example-default'
BASE = REPO / 'scratch/20261029-roce-demos/02-incast'
BIN_NS = 10000
DEFAULTS = dict(CnpIntervalNs='50000', AlphaGain='0.00390625',
                AlphaUpdateIntervalNs='55000', RateIncreaseTimerNs='55000',
                ByteCounterThreshold='10485760', FastRecoveryLimit='5',
                RateAi='40Mbps', HyperAiRate='100Mbps', InitialRate='0bps')
SCREEN = {
    'CnpIntervalNs': ['10000', '25000', '100000'],
    'AlphaGain': ['0.015625', '0.0625', '0.25'],
    'AlphaUpdateIntervalNs': ['5000', '10000', '25000'],
    'RateIncreaseTimerNs': ['5000', '10000', '25000'],
    'ByteCounterThreshold': ['65536', '262144', '1048576'],
    'FastRecoveryLimit': ['1', '3', '10'],
    'RateAi': ['400Mbps', '1Gbps', '2Gbps'],
    'HyperAiRate': ['400Mbps', '1Gbps', '2Gbps'],
    'InitialRate': ['25Gbps', '50Gbps'],
}


def read_json(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def jain(values):
    denom = len(values) * sum(v*v for v in values)
    return sum(values)**2 / denom if denom else 0.0


def quantile(values, fraction):
    ordered = sorted(values)
    return ordered[int(fraction * (len(ordered)-1))] if ordered else None


def metrics(csv_path):
    bins = [{} for _ in range(4)]
    duplicates = 0
    with csv_path.open() as stream:
        for row in csv.DictReader(stream):
            source = int(row['source'])
            assert int(row['destination']) == 4 and 0 <= source < 4
            index = int(row['bin_start_ns']) // BIN_NS
            bins[source][index] = bins[source].get(index, 0) + int(row['unique_payload_bytes'])
            duplicates += int(row['duplicate_payload_bytes'])
    totals = [sum(b.values()) for b in bins]
    populated = [[k for k, v in b.items() if v] for b in bins]
    if not all(populated):
        return dict(unique_bytes=totals, duplicate_bytes=duplicates, measurement_valid=False)
    begin = max(min(keys) for keys in populated)
    end = min(max(keys)+1 for keys in populated)
    # Predeclared middle 60% of the common-active interval, then align to 100 us.
    lo = int(math.ceil((begin + .2*(end-begin))/10))*10
    hi = int(math.floor((begin + .8*(end-begin))/10))*10
    if hi <= lo:
        return dict(unique_bytes=totals, duplicate_bytes=duplicates, measurement_valid=False)
    rates = [sum(v for k, v in b.items() if lo <= k < hi)*8/((hi-lo)*BIN_NS) for b in bins]
    intervals = []
    for k in range(lo, hi, 10):
        current = [sum(b.get(i, 0) for i in range(k, k+10))*8/(10*BIN_NS) for b in bins]
        intervals.append(jain(current))
    return dict(unique_bytes=totals, duplicate_bytes=duplicates, measurement_valid=True,
                common_active_start_ns=begin*BIN_NS, common_active_end_ns=end*BIN_NS,
                steady_start_ns=lo*BIN_NS, steady_end_ns=hi*BIN_NS,
                steady_per_flow_gbps=rates, steady_aggregate_gbps=sum(rates),
                jain=jain(rates), p10_bin_jain=quantile(intervals, .1),
                median_bin_jain=statistics.median(intervals))


def register(stage, items, size_mib=64, chunks=1, start_gap_ns=0, rng_run=1):
    matrix_path = ROOT / 'matrix.yaml'
    matrix = read_json(matrix_path, [])  # JSON is also valid YAML 1.2.
    existing = {row['case_id'] for row in matrix}
    base = dict(line.split() for line in (BASE/'roce.conf').read_text().splitlines() if line and not line.startswith('#'))
    for case_id, changed, overrides in items:
        if case_id in existing:
            raise ValueError(f'Case already registered: {case_id}')
        config = {**base, **DEFAULTS, 'StopTimeNs': '200000000', **overrides}
        directory = ROOT/'cases'/case_id
        directory.mkdir(parents=True, exist_ok=False)
        (directory/'roce.conf').write_text(''.join(f'{k} {v}\n' for k,v in config.items()))
        (directory/'workload.txt').write_text('# source peer qpn peerQpn wr operation bytes dscp start_ns\n'+''.join(f'{i} 4 3 {i+3} {wr+1} WRITE {int(size_mib*1024*1024)//chunks} 0 {1000+i*start_gap_ns}\n' for i in range(4) for wr in range(chunks)))
        prediction = ('Runtime canary: four operations complete and unique receiver bytes equal requested bytes.' if stage == 'pilot' else
                      'Exploratory response: changing feedback/recovery balance may increase steady aggregate payload throughput; measure fairness rather than assuming it. A throughput increase with Jain below 0.98 does not meet the tuning goal.')
        row = dict(case_id=case_id, block_id=stage, role='control' if changed == 'none' else 'treatment',
                   case_dir=str(directory.relative_to(REPO)), changed_variable=changed,
                   overrides=overrides, size_mib=size_mib, chunks=chunks, operation_count=4*chunks, start_gap_ns=start_gap_ns, seed=1, run=rng_run,
                   fixed_controls=f'5 endpoints; 4x100G->100G; PMTU4096; original ECN/PFC/queue; SERIAL; same receiver bins; seed1/run{rng_run}',
                   prediction=prediction, reason='Compare feedback and recovery time scales or recovery strength on the same workload.',
                   falsification_signal='No improvement, imbalance, failed operation, missing bytes, or drops.',
                   metric_checks=[f'{4*chunks} successful completions', '8 local QPs released', 'exact receiver unique bytes', 'steady aggregate', 'Jain', '100us bin Jain'],
                   expected_artifacts=['console.log', 'flow.csv', 'summary.json'], parallel_group='serial', checkpoint_ids=[stage])
        command = [str(BINARY.relative_to(REPO)), f'--case-path={directory.relative_to(REPO)}', f'--flow-stats-file={(RESULTS/case_id/"flow.csv").relative_to(REPO)}', f'--flow-bin-ns={BIN_NS}', '--RngSeed=1', f'--RngRun={rng_run}']
        row['command'] = command
        (directory/'experiment-spec.md').write_text(f'# {case_id}\n\nPlanning mode: experiment-group.\n\n## Goal and control\n\nBlock: {stage}. Changed variable: {changed}. Overrides: `{json.dumps(overrides)}`.\n\n## Topology and workload\n\nFive endpoints, single switch, four flows from 0..3 to 4, each {size_mib} MiB in {chunks} equal pipelined WRITEs, flow starts at 1000 + source×{start_gap_ns} ns. Preconfigured RC QPs, static IPv4 routes. RoCE native case format; UB CSV/TP generation is not applicable.\n\n## Prediction\n\n{prediction}\n\n## Evidence and metrics\n\nUnique WRITE payload at destination PhyRxEnd, before RC acceptance, de-duplicated by flow/PSN; zero bins filled during analysis. Same observation settings for all cases. Completed bytes, drops and release counters provide separate checks. Steady interval is middle 60% of the common-active interval, aligned to 100 us.\n\n## Execution\n\nSee package run-ledger.md. Inputs are roce.conf and workload.txt.\n')
        matrix.append(row)
    matrix_path.write_text(json.dumps(matrix, indent=2)+'\n')
    (ROOT/'command-manifest.yaml').write_text(json.dumps([dict(case_id=r['case_id'], command=r['command'], cwd='.', timeout_seconds=120) for r in matrix], indent=2)+'\n')
    update_ledger(matrix)
    print(f'Registered {len(items)} {stage} cases before execution')


def update_ledger(matrix):
    summaries = read_json(RESULTS/'summary.json', [])
    done = {r['case_id']: r for r in summaries}
    lines = ['# Run ledger', '', 'Checkpoint policy: continue_full_matrix. Execute sequentially; preserve failures and mismatches.', '', '| Case | Status | Exit | Seconds | Steady Gbps | Jain |', '| --- | --- | ---: | ---: | ---: | ---: |']
    for row in matrix:
        r = done.get(row['case_id'], {})
        lines.append(f"| {row['case_id']} | {r.get('status',row.get('execution_status','pending'))} | {r.get('returncode','')} | {r.get('elapsed_seconds','')} | {r.get('steady_aggregate_gbps','')} | {r.get('jain','')} |")
    (ROOT/'run-ledger.md').write_text('\n'.join(lines)+'\n')


def load_demo():
    spec = importlib.util.spec_from_file_location('demo_runner', BASE.parent/'run.py')
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    return demo


def run_case(row, demo=None, metric_reader=None):
    """Run one registered case; write only its own directory, never aggregate files."""
    demo = demo or load_demo()
    directory = RESULTS/row['case_id']
    directory.mkdir(parents=True, exist_ok=False)
    start = time.monotonic()
    started = datetime.datetime.now().astimezone().isoformat(timespec='seconds')
    print('RUN', row['case_id'], flush=True)
    try:
        result = subprocess.run(row['command'], cwd=REPO, capture_output=True, text=True, timeout=120)
        output, code = result.stdout+result.stderr, result.returncode
    except subprocess.TimeoutExpired as error:
        output = ''.join(s.decode(errors='replace') if isinstance(s,bytes) else (s or '') for s in (error.stdout,error.stderr)) + '\nTIMEOUT\n'
        code = -1
    except OSError as error:
        output, code = str(error), -1
    (directory/'console.log').write_text(output)
    try:
        result_summary = demo.summarize('02-incast', output, code)
    except (KeyError, ValueError) as error:
        result_summary = demo.summarize('02-incast', '', code)
        result_summary['parse_error'] = f'{type(error).__name__}: {error}'
    result_summary.pop('ports', None)
    result_summary.pop('operations', None)
    result_summary.pop('prediction_matched', None)
    result_summary['checks'].pop('operations_4', None)
    operation_count = row.get('operation_count', 4 * row.get('chunks', 1))
    result_summary['checks']['planned_operations_observed'] = result_summary['planned_operations'] == operation_count
    r = {**row, **result_summary, 'returncode':code, 'started_at':started,
         'finished_at':datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
         'elapsed_seconds':round(time.monotonic()-start,3)}
    if (directory/'flow.csv').exists():
        try:
            r.update((metric_reader or metrics)(directory/'flow.csv'))
        except (KeyError, ValueError, TypeError, csv.Error, AssertionError) as error:
            r['measurement_error'] = f'{type(error).__name__}: {error}'
    r['measurement_valid'] = bool(r.get('measurement_valid') and r.get('unique_bytes') == [row['size_mib']*1024*1024]*4)
    correct = all(r['checks'][key] for key in ('all_operations_succeed', 'completed_bytes_match', 'owner_contexts_correct'))
    r['status'] = 'success' if code == 0 and correct and r['successful_operations']==operation_count and r['executions']==operation_count and r['released_local_qps']==8 and r['measurement_valid'] and r['switch_drops']==0 else 'failed'
    r['tuning_goal_matched'] = r['status']=='success' and (r.get('steady_aggregate_gbps') or 0)>=90 and (r.get('jain') or 0)>=.98 and (r.get('p10_bin_jain') or 0)>=.95
    r['comparison_status'] = 'matched' if r['tuning_goal_matched'] else ('mismatched' if r['status']=='success' else 'inconclusive')
    (directory/'summary.json').write_text(json.dumps(r,indent=2)+'\n')
    print(f"{r['status']}: {row['case_id']} wall={r['elapsed_seconds']}s goodput={r.get('payload_goodput_gbps')} steady={r.get('steady_aggregate_gbps')} Jain={r.get('jain')} goal={r['tuning_goal_matched']}",flush=True)
    return r


def run(stage):
    demo = load_demo()
    matrix = read_json(ROOT/'matrix.yaml', [])
    summaries = read_json(RESULTS/'summary.json', [])
    completed = {r['case_id'] for r in summaries}
    for row in matrix:
        if row['block_id'] != stage or row['case_id'] in completed or row.get('execution_status') in ('skipped', 'interrupted'):
            continue
        r = run_case(row, demo)
        summaries.append(r)
        (RESULTS/'summary.json').write_text(json.dumps(summaries,indent=2)+'\n')
        update_ledger(matrix)
    failures=[r['case_id'] for r in summaries if r['block_id']==stage and r['status']!='success']
    return bool(failures)


def main():
    parser=argparse.ArgumentParser(__doc__)
    parser.add_argument('action',choices=['prepare','run'])
    parser.add_argument('--stage',choices=['pilot','screen','pipeline-pilot','pipeline-screen','refine','confirm','ai-refine','final-confirm','rng-confirm','late-long-confirm'],required=True)
    args=parser.parse_args()
    if args.action=='prepare':
        if args.stage in ('refine','confirm','ai-refine','final-confirm','rng-confirm','late-long-confirm'):
            parser.error('this stage is already registered in matrix.yaml; run the existing stage')
        if args.stage=='pilot':
            register('pilot',[('pilot-8m','none',{})],size_mib=8)
        elif args.stage=='pipeline-pilot':
            register(args.stage,[('pipeline-pilot-16m','none',{})],size_mib=16,chunks=4)
        else:
            prefix='pipeline-' if args.stage=='pipeline-screen' else ''
            items=[(prefix+'long-control','none',{})]
            for key,values in SCREEN.items():
                items.extend((f'{prefix}screen-{key.lower()}-{i+1}',key,{key:value}) for i,value in enumerate(values))
            register(args.stage,items,chunks=16 if args.stage=='pipeline-screen' else 1)
        return 0
    return int(run(args.stage))


if __name__=='__main__':
    raise SystemExit(main())
