#!/usr/bin/env python3
"""Length-dependent throughput, Jain and measured time series (PNG/SVG)."""
import importlib.util
import json
import pathlib
from matplotlib.ticker import NullLocator

ROOT=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('roce_plots',ROOT.parent/'20261030-roce-dcqcn-sweep/plot.py')
base=importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
base.RESULTS=ROOT/'results'
plt,np=base.plt,base.np
COLORS=['#0072B2','#D55E00','#009E73','#CC79A7','#E69F00','#56B4E9','#332288','#882255']


def range_plot(ax,rows,profiles,key,window=None):
    sizes=[.25,1,4,16,64,128]
    for n,profile in enumerate(profiles):
        points,lo,hi=[],[],[]
        for size in sizes:
            selected=[r for r in rows if r['profile']==profile and r['size_mib']==size]
            vals=[]
            for r in selected:
                if window:
                    w=r.get(window,{})
                    if not w.get('valid') or (window=='window_100us' and not r['long_window']):continue
                    value=w.get(key)
                else:value=r.get(key)
                if value is not None:vals.append(value)
            points.append(float(np.mean(vals)) if vals else np.nan)
            lo.append(min(vals) if vals else np.nan)
            hi.append(max(vals) if vals else np.nan)
        ax.plot(sizes,points,color=COLORS[n],ls='-' if n<4 else '--',marker='o',ms=3,lw=1.3,label=profile)
        ax.fill_between(sizes,lo,hi,color=COLORS[n],alpha=.10)
    ax.set_xscale('log',base=2)
    ax.set_xticks(sizes,[str(s) for s in sizes])
    ax.set_xlabel('每流总量（MiB）')
    base.style(ax)
    ax.xaxis.set_minor_locator(NullLocator())


def lengths(rows,profiles):
    rows=[r for r in rows if r['block_id']=='length' and r['status']=='success']
    fig,axes=plt.subplots(3,2,figsize=(14,11),layout='constrained',sharex=True,sharey='row')
    for col,arrival in enumerate(['sync','staggered']):
        selected=[r for r in rows if r['arrival']==arrival]
        range_plot(axes[0,col],selected,profiles,'payload_goodput_gbps')
        range_plot(axes[1,col],selected,profiles,'jain','window_100us')
        range_plot(axes[2,col],selected,profiles,'p10','window_100us')
        axes[0,col].set_title('同步启动' if arrival=='sync' else '按流长缩放的错峰启动')
        axes[0,col].set_ylim(0,105)
        axes[1,col].axhline(.98,color='#777777',ls=':',lw=1)
        axes[2,col].axhline(.95,color='#777777',ls=':',lw=1)
        axes[1,col].set_ylim(.96,1.003)
        axes[2,col].set_ylim(.94,1.003)
    axes[0,0].set_ylabel('操作 payload goodput（Gbps）')
    axes[1,0].set_ylabel('较长窗口平均 Jain')
    axes[2,0].set_ylabel('100 µs 分箱 Jain p10')
    handles,labels=axes[0,0].get_legend_handles_labels()
    fig.legend(handles,labels,loc='outside lower center',ncol=4,frameon=False,fontsize=9)
    fig.suptitle('流长 × 参数组合：线为三个随机运行的均值，阴影为最小至最大\nJain仅显示至少10个100 µs箱的窗口；c/t/a分别为CNP µs / 增速 µs / 增幅 Mbps',fontsize=12)
    base.export(fig,'length-throughput-jain')


def short_flows(rows,profiles):
    rows=[r for r in rows if r['block_id']=='length' and r['status']=='success']
    fig,axes=plt.subplots(2,2,figsize=(14,8),layout='constrained',sharex=True,sharey='row')
    for col,arrival in enumerate(['sync','staggered']):
        selected=[r for r in rows if r['arrival']==arrival]
        range_plot(axes[0,col],selected,profiles,'jain','window_10us')
        range_plot(axes[1,col],selected,profiles,'fct_max_min_ratio')
        axes[0,col].set_title('同步启动' if arrival=='sync' else '按流长缩放的错峰启动')
        axes[0,col].set_ylim(.88,1.003)
        upper=max(r['fct_max_min_ratio'] for r in rows if r.get('fct_max_min_ratio'))
        axes[1,col].set_ylim(1,1+(upper-1)*1.08)
    axes[0,0].set_ylabel('10 µs分箱对应窗口的平均 Jain（含瞬态）')
    axes[1,0].set_ylabel('最慢 / 最快每流 FCT')
    handles,labels=axes[0,0].get_legend_handles_labels()
    fig.legend(handles,labels,loc='outside lower center',ncol=4,frameon=False,fontsize=9)
    fig.suptitle('短流补充指标：10 µs分箱及对齐，窗口取共同活跃区间中段60%\n瞬态指标不证明长期收敛；各流FCT从自身提交到最后WR完成，三运行均值与范围',fontsize=12)
    base.export(fig,'transient-jain-fct')


def screen(rows):
    rows=[r for r in rows if r['block_id']=='screen' and r['status']=='success']
    fig,axes=plt.subplots(1,2,figsize=(12,5),layout='constrained')
    for i,c in enumerate([5,10,20,50]):
        selected=[r for r in rows if int(r['overrides']['CnpIntervalNs'])==c*1000]
        for ax,key in zip(axes,['jain','p10_bin_jain']):
            ax.scatter([r['payload_goodput_gbps'] for r in selected],[r[key] for r in selected],
                       color=COLORS[i],marker=['o','s','^','D'][i],s=28,alpha=.8,label=f'CNP {c} µs')
            base.style(ax)
            ax.set_xlabel('操作 payload goodput（Gbps）')
    axes[0].set_ylabel('窗口平均 Jain')
    axes[1].set_ylabel('100 µs 分箱 Jain p10')
    axes[0].legend(frameon=False,fontsize=9)
    fig.suptitle('100组三因素筛选：64 MiB/流，同步启动，RngRun1',fontsize=12)
    base.export(fig,'screen-tradeoffs')


def time_series(rows,profiles):
    index={(r['profile'],r['size_mib'],r['arrival'],r['run']):r for r in rows if r['block_id']=='length'}
    chosen=[profiles[0],profiles[3],profiles[4],profiles[-1]]
    fig,axes=plt.subplots(3,4,figsize=(18,10),layout='constrained',sharex='col',sharey='row')
    for col,profile in enumerate(chosen):
        r=index[(profile,128,'staggered',1)]
        x,flows=base.load(r['case_id'])
        for i in range(4):axes[0,col].plot(x,flows[i],color=base.COLORS[i],ls=base.STYLES[i],lw=1.2,label=f'流{i}')
        axes[0,col].axhline(100*4096/4178/4,color='#555555',ls='--',lw=1)
        axes[1,col].plot(x,flows.sum(axis=0),color='#222222',lw=1.3)
        denom=4*(flows*flows).sum(axis=0)
        fairness=np.divide(flows.sum(axis=0)**2,denom,out=np.full(len(x),np.nan),where=denom>0)
        mask=(x*1e6>=r['common_active_start_ns'])&(x*1e6<r['common_active_end_ns'])
        fairness[~mask]=np.nan
        axes[2,col].plot(x,fairness,color='#0072B2',lw=1.2)
        w=r['window_100us']
        for row in range(3):
            axes[row,col].axvspan(w['start_ns']/1e6,w['end_ns']/1e6,color='#BBBBBB',alpha=.18)
            axes[row,col].set_xlim(0,x[-1]+.05)
            base.style(axes[row,col])
        axes[0,col].set_title(f"{profile}\n窗口Jain={w['jain']:.5f}，分箱p10={w['p10']:.5f}",fontsize=10)
        axes[0,col].set_ylim(bottom=0)
        axes[1,col].set_ylim(0,105)
        axes[2,col].set_ylim(.8,1.003)
        axes[2,col].set_xlabel('仿真时间（ms）')
    axes[0,0].legend(frameon=False,ncol=2,fontsize=8,loc='lower center')
    axes[0,0].set_ylabel('每流 payload（Gbps）')
    axes[1,0].set_ylabel('聚合 payload（Gbps）')
    axes[2,0].set_ylabel('100 µs 分箱 Jain')
    fig.suptitle('128 MiB/流错峰：实际到达吞吐与公平性，100 µs分箱\n虚线为四流payload公平参考24.51 Gbps，灰色为统计窗口',fontsize=12)
    base.export(fig,'selected-fair-share')


def main():
    rows=json.loads((ROOT/'results/summary.json').read_text())
    selected=json.loads((ROOT/'profiles.json').read_text())
    profiles=[f'c{c}-t{t}-a{a}' for c,t,a in selected['profiles']]
    screen(rows)
    lengths(rows,profiles)
    short_flows(rows,profiles)
    time_series(rows,profiles)


if __name__=='__main__':
    main()
