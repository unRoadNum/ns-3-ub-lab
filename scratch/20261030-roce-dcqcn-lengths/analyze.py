#!/usr/bin/env python3
"""Export complete per-case records and reproducible grouped length/fairness tables."""
import csv
import json
import pathlib
import statistics

ROOT=pathlib.Path(__file__).resolve().parent


def number(value,places=3):
    return '—' if value is None else f'{value:.{places}f}'


def span(values,places=3):
    values=[v for v in values if v is not None]
    if not values:return '—'
    lo,hi=min(values),max(values)
    return number(lo,places) if lo==hi else f'{lo:.{places}f}–{hi:.{places}f}'


def flatten(r):
    o=r['overrides']
    out={k:r.get(k) for k in ['case_id','block_id','profile','size_mib','bytes_per_flow',
                              'chunks','arrival','start_gap_ns','seed','run','status','returncode',
                              'elapsed_seconds','payload_goodput_gbps','long_window',
                              'pfc_pauses','cnp_received','switch_drops','duplicate_bytes',
                              'fct_max_min_ratio','comparison_status']}
    out.update(cnp_ns=int(o['CnpIntervalNs']),recovery_ns=int(o['RateIncreaseTimerNs']),
               rate_ai_mbps=int(o['RateAi'].removesuffix('Mbps')))
    gib=4*r['bytes_per_flow']/1024**3
    for name in ['pfc_pauses','cnp_received']:
        out[name+'_per_gib']=r.get(name,0)/gib
    for width in ['10us','100us']:
        w=r.get('window_'+width,{})
        for k in ['valid','start_ns','end_ns','bin_count','aggregate_gbps','jain','p10','empty_bin_fraction']:
            out[width+'_'+k]=w.get(k)
        for i,v in enumerate(w.get('per_flow_gbps',[None]*4)):
            out[f'{width}_flow{i}_gbps']=v
    for i,v in enumerate(r.get('per_flow_fct_ns',[None]*4)):
        out[f'flow{i}_fct_ns']=v
    return out


def grouped(rows):
    lines=['# 流长、到达方式与公平性（三个随机运行）','',
           '主矩阵每流16WR，RngRun1/2/3。吞吐与Jain给出三次范围；逐流吞吐给出三次均值。较长窗口要求中段窗口至少10个100µs箱；不足时为瞬态，不能称稳态。所有窗口取实测共同活跃区间中段20%–80%，按对应粒度向内对齐。','',
           '| Profile | MiB/流 | 启动 | N成功 | 操作goodput Gbps | 较长窗口 Jain | 100µs箱 p10 | 10µs分箱对应窗口 Jain | 100µs窗口箱数 | PFC次 | CNP次 |',
           '| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    keys=sorted({(r['size_mib'],r['arrival'],r['profile']) for r in rows if r['block_id']=='length'})
    aggregate=[]
    for size,arrival,profile in keys:
        selected=[r for r in rows if r['block_id']=='length' and (r['size_mib'],r['arrival'],r['profile'])==(size,arrival,profile)]
        ok=[r for r in selected if r['status']=='success']
        stable=[r for r in ok if r.get('long_window')]
        item=dict(profile=profile,size_mib=size,arrival=arrival,runs=len(selected),successful_runs=len(ok),
                  long_window_runs=len(stable),case_ids=[r['case_id'] for r in selected])
        for key in ['payload_goodput_gbps','pfc_pauses','cnp_received']:
            vals=[r[key] for r in ok]
            item[key]=dict(mean=statistics.mean(vals),minimum=min(vals),maximum=max(vals)) if vals else None
        for key in ['jain','p10']:
            vals=[r['window_100us'][key] for r in stable if r['window_100us'][key] is not None]
            item['long_'+key]=dict(mean=statistics.mean(vals),minimum=min(vals),maximum=max(vals)) if vals else None
        item['long_per_flow_gbps_mean']=[statistics.mean(r['window_100us']['per_flow_gbps'][i] for r in stable) for i in range(4)] if stable else None
        aggregate.append(item)
        fields=[profile,f'{size:g}',arrival,str(len(ok)),span([r['payload_goodput_gbps'] for r in ok]),
                span([r['jain'] for r in stable],6),span([r['p10_bin_jain'] for r in stable],6),
                span([r.get('window_10us',{}).get('jain') for r in ok],6),
                span([r.get('window_100us',{}).get('bin_count',0) for r in ok],0),
                span([r['pfc_pauses'] for r in ok],0),span([r['cnp_received'] for r in ok],0)]
        lines.append('| '+' | '.join(fields)+' |')
    lines+=['','## 较长窗口每流平均吞吐','','每个单元是三个随机运行的均值，单位Gbps。对应窗口平均Jain由逐次四流均值计算；此处不把三次均值重新混为一次Jain。','',
            '| Profile | MiB/流 | 启动 | 较长窗口次数 | 流0 | 流1 | 流2 | 流3 |',
            '| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |']
    for item in aggregate:
        values=item['long_per_flow_gbps_mean']
        if values:
            lines.append('| '+' | '.join([item['profile'],f"{item['size_mib']:g}",item['arrival'],str(item['long_window_runs'])]+[number(v,5) for v in values])+' |')
    (ROOT/'length-summary.md').write_text('\n'.join(lines)+'\n')
    (ROOT/'results/grouped-summary.json').write_text(json.dumps(aggregate,indent=2)+'\n')


def single_wr(rows):
    lines=['# 单WR与16WR流水的敏感性','','同一profile/流长/到达方式，RngRun1，差异包含分块和流水语义。不能将此差异归因于DCQCN参数。','',
           '| Profile | MiB/流 | 启动 | 1WR goodput Gbps | 16WR goodput Gbps | 1WR FCT比 | 16WR FCT比 |',
           '| --- | ---: | --- | ---: | ---: | ---: | ---: |']
    index={(r['profile'],r['size_mib'],r['arrival']):r for r in rows if r['block_id']=='length' and r['run']==1}
    for r in rows:
        if r['block_id']!='single-wr':continue
        ref=index[(r['profile'],r['size_mib'],r['arrival'])]
        lines.append('| '+' | '.join([r['profile'],f"{r['size_mib']:g}",r['arrival'],number(r.get('payload_goodput_gbps')),
                                      number(ref.get('payload_goodput_gbps')),number(r.get('fct_max_min_ratio')),
                                      number(ref.get('fct_max_min_ratio'))])+' |')
    (ROOT/'single-wr-summary.md').write_text('\n'.join(lines)+'\n')


def main():
    rows=json.loads((ROOT/'results/summary.json').read_text())
    flat=[flatten(r) for r in rows]
    # This compact numeric artifact is versioned; raw CSV/logs remain in results/.
    with (ROOT/'all-results.csv').open('w',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(flat[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(flat)
    lines=['# 全部运行数值','','完整逐例字段及逐流吞吐/FCT见 [all-results.csv](all-results.csv)。筛选与确认分阶段，任何性能未匹配或观测窗口不足均保留。','',
           '| Case | Stage | Profile | MiB | 启动 | Run | 状态 | goodput Gbps | long Jain | 100µs p10 | 10µs Jain | 比较 |',
           '| --- | --- | --- | ---: | --- | ---: | --- | ---: | ---: | ---: | ---: | --- |']
    for r in rows:
        fields=[f"[{r['case_id']}](cases/{r['case_id']}/experiment-spec.md)",r['block_id'],r['profile'],f"{r['size_mib']:g}",r['arrival'],str(r['run']),r['status'],
                number(r.get('payload_goodput_gbps')),number(r.get('jain') if r.get('long_window') else None,6),
                number(r.get('p10_bin_jain'),6),number(r.get('window_10us',{}).get('jain'),6),r['comparison_status']]
        lines.append('| '+' | '.join(fields)+' |')
    (ROOT/'summary-table.md').write_text('\n'.join(lines)+'\n')
    grouped(rows)
    single_wr(rows)
    print('exported',len(rows),'rows')


if __name__=='__main__':
    main()
