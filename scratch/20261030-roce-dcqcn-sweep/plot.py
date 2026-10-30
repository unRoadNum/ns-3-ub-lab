#!/usr/bin/env python3
"""Render measured receiver throughput and fairness; requires Matplotlib and NumPy."""
import csv
import json
import pathlib

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import AutoMinorLocator
from matplotlib import font_manager
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent
RESULTS = ROOT/'results'
COLORS = ['#0072B2','#D55E00','#009E73','#CC79A7']
STYLES = ['-','--','-.',':']
FONT = 'PingFang HK' if 'PingFang HK' in {f.name for f in font_manager.fontManager.ttflist} else 'DejaVu Sans'
plt.rcParams.update({'font.family':[FONT,'DejaVu Sans'], 'font.size':10,
                     'axes.linewidth':1, 'svg.fonttype':'path', 'axes.unicode_minus':False})


def load(case_id, width=100000):
    rows=list(csv.DictReader((RESULTS/case_id/'flow.csv').open()))
    count=max(int(r['bin_end_ns']) for r in rows)//width+1
    values=np.zeros((4,count),dtype=np.float64)
    for r in rows:
        values[int(r['source']),int(r['bin_start_ns'])//width] += int(r['unique_payload_bytes'])*8/width
    x=(np.arange(count)+.5)*width/1e6
    return x,values


def style(ax):
    ax.grid(False)
    for spine in ax.spines.values():
        spine.set_visible(True)
    ax.tick_params(axis='both',which='both',direction='in',top=True,right=True,labeltop=False,labelright=False)
    ax.tick_params(which='major',length=5,width=1)
    ax.tick_params(which='minor',length=2.5,width=.8)
    ax.xaxis.set_minor_locator(AutoMinorLocator(2))
    ax.yaxis.set_minor_locator(AutoMinorLocator(2))


def export(fig,name):
    fig.savefig(RESULTS/(name+'.png'),dpi=180,bbox_inches='tight',facecolor='white')
    fig.savefig(RESULTS/(name+'.svg'),bbox_inches='tight',facecolor='white')
    plt.close(fig)


def plot_pair(control,best):
    fig,axes=plt.subplots(3,2,figsize=(13,9),layout='constrained',sharex='col',sharey='row')
    for col,(r,title) in enumerate([(control,'原参数 · 长流对照'),(best,'扫描选出的参数')]):
        x,flows=load(r['case_id'])
        for i in range(4):
            axes[0,col].plot(x,flows[i],color=COLORS[i],ls=STYLES[i],lw=1.4,label=f'流 {i} → 4')
        axes[0,col].axhline(100*4096/4178/4,color='#555555',ls=(0,(5,3)),lw=1,label='payload 公平参考 24.51')
        axes[0,col].set_title(title+'\n'+f"窗口平均 {r['steady_aggregate_gbps']:.2f} Gbps，Jain={r['jain']:.4f}")
        aggregate=flows.sum(axis=0)
        axes[1,col].plot(x,aggregate,color='#222222',lw=1.5)
        axes[1,col].axhline(100*4096/4178,color='#777777',ls='--',lw=1,label='满 PMTU payload 参考 98.04')
        denom=4*(flows*flows).sum(axis=0)
        fairness=np.divide(aggregate*aggregate,denom,out=np.full(len(x),np.nan),where=denom>0)
        mask=(x*1e6>=r['common_active_start_ns'])&(x*1e6<r['common_active_end_ns'])
        fairness[~mask]=np.nan
        axes[2,col].plot(x,fairness,color='#0072B2',lw=1.4)
        axes[2,col].axhline(.98,color='#777777',ls='--',lw=1)
        for row in range(3):
            ax=axes[row,col]
            ax.axvspan(r['steady_start_ns']/1e6,r['steady_end_ns']/1e6,color='#BBBBBB',alpha=.18)
            ax.set_xlim(0,x[-1]+.05)
            style(ax)
        axes[0,col].set_ylim(bottom=0)
        axes[1,col].set_ylim(0,105)
        axes[2,col].set_ylim(.8,1.005)
        axes[2,col].set_xlabel('仿真时间（ms）')
    axes[0,0].set_ylabel('每流唯一到达 payload（Gbps）')
    axes[1,0].set_ylabel('聚合 payload（Gbps）')
    axes[2,0].set_ylabel('100 µs 分箱 Jain 指数')
    axes[0,0].legend(frameon=False,ncol=3,fontsize=8,loc='lower left')
    axes[1,0].legend(frameon=False,fontsize=8,loc='lower right')
    fig.suptitle('4×100 Gbps → 100 Gbps：每流 64 MiB（同一 QP 上 16×4 MiB Write）\n100 µs 时间分箱；灰色区间为共同活跃窗口的中段 60%',fontsize=13)
    export(fig,'throughput-fair-share')


def plot_screen(rows,control):
    runs=[r for r in rows if r['block_id']=='pipeline-screen' and r['status']=='success']
    labels=[]
    for r in runs:
        changes=r['overrides']
        labels.append('长流对照' if not changes else ', '.join(f'{k}={v}' for k,v in changes.items()))
    fig,axes=plt.subplots(1,2,figsize=(13,max(7,len(runs)*.29)),layout='constrained',sharey=True)
    y=np.arange(len(runs))
    colors=['#0072B2' if r['tuning_goal_matched'] else '#999999' for r in runs]
    axes[0].scatter([r['steady_aggregate_gbps'] for r in runs],y,c=colors,s=27)
    axes[0].axvline(control['steady_aggregate_gbps'],ls='--',color='#555555',lw=1)
    axes[0].set_yticks(y,labels,fontsize=8)
    axes[0].invert_yaxis()
    axes[0].set_xlabel('共同活跃窗口中段的聚合 payload（Gbps）')
    axes[1].scatter([r['p10_bin_jain'] for r in runs],y,c=colors,s=27)
    axes[1].axvline(.95,ls='--',color='#555555',lw=1)
    axes[1].set_xlim(0,1.02)
    axes[1].set_xlabel('100 µs 分箱 Jain 的第 10 百分位')
    for ax in axes:
        style(ax)
    fig.suptitle('DCQCN 逐项扫描：蓝色为同时达到吞吐与公平性目标的配置',fontsize=12)
    export(fig,'parameter-screen')


def plot_staggered(r):
    x,flows=load(r['case_id'])
    fig,axes=plt.subplots(2,1,figsize=(12,7),layout='constrained',sharex=True)
    for i in range(4):
        axes[0].plot(x,flows[i],color=COLORS[i],ls=STYLES[i],lw=1.5,label=f'流 {i}（{2*i} ms 启动）')
    active=(flows>0).astype(int)
    # Reference membership is workload arrival through final unique payload, not nonzero bins.
    for i in range(4):
        nonzero=np.flatnonzero(flows[i]>0)
        active[i,:]=0
        active[i,nonzero[0]:nonzero[-1]+1]=1
    count=active.sum(axis=0)
    share=np.divide(100*4096/4178,count,out=np.full(len(x),np.nan),where=count>0)
    axes[0].plot(x,share,color='#555555',ls='--',lw=1.2,label='随活跃流数变化的 payload 公平参考')
    axes[1].plot(x,flows.sum(axis=0),color='#222222',lw=1.5)
    axes[1].axhline(100*4096/4178,color='#777777',ls='--',lw=1)
    for ax in axes:
        ax.axvspan(r['steady_start_ns']/1e6,r['steady_end_ns']/1e6,color='#BBBBBB',alpha=.18)
        ax.set_ylim(bottom=0)
        ax.set_xlim(0,x[-1]+.05)
        style(ax)
    axes[0].legend(frameon=False,ncol=3,fontsize=8)
    axes[0].set_ylabel('每流唯一到达 payload（Gbps）')
    axes[1].set_ylabel('聚合 payload（Gbps）')
    axes[1].set_xlabel('仿真时间（ms）')
    fig.suptitle(f"错峰加入验证：0 / 2 / 4 / 6 ms 启动四条长流\n每流总量 {r['size_mib']} MiB；100 µs 分箱",fontsize=13)
    export(fig,'staggered-fair-share')


def main():
    rows=json.loads((RESULTS/'summary.json').read_text())
    selected=json.loads((ROOT/'selection.json').read_text())
    index={r['case_id']:r for r in rows}
    control=index['pipeline-long-control']
    best=index[selected['selected_case']]
    plot_pair(control,best)
    plot_screen(rows,control)
    if selected['staggered_case'] in index and index[selected['staggered_case']]['status']=='success':
        plot_staggered(index[selected['staggered_case']])
    print('Plots:',*[str(p) for p in RESULTS.glob('*.png')],sep='\n')


if __name__=='__main__':
    main()
