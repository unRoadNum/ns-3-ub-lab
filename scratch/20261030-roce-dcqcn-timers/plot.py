#!/usr/bin/env python3
"""Plot the timing factorial and measured fair-share traces with existing plotting helpers."""
import importlib.util
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    'incast_plots', ROOT.parent / '20261030-roce-dcqcn-sweep' / 'plot.py')
plots = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plots)
plots.RESULTS = ROOT / 'results'
np, plt = plots.np, plots.plt


def screen(rows):
    index = {row['case_id']: row for row in rows}
    cnps, timers = [50, 25, 10, 5], [55, 25, 10, 5, 2]
    fig, axes = plt.subplots(2, 3, figsize=(13, 7), layout='constrained')
    metrics = [('steady_aggregate_gbps', '窗口聚合 payload（Gbps）', 'viridis', 0, 100),
               ('p10_bin_jain', '100 µs 分箱 Jain p10', 'viridis', 0, 1),
               ('pfc_pauses', 'PFC 暂停次数（颜色为 log10(1+次数)）', 'magma', 0, 4)]
    for row, ai in enumerate([40, 400]):
        for col, (key, title, cmap, vmin, vmax) in enumerate(metrics):
            values = np.array([[index[f'cnp{c}-timer{t}-ai{ai}'][key]
                                for t in timers] for c in cnps])
            color = np.log10(1 + values) if key == 'pfc_pauses' else values
            ax = axes[row, col]
            image = ax.imshow(color, cmap=cmap, vmin=vmin, vmax=vmax, aspect='auto')
            for i in range(len(cnps)):
                for j in range(len(timers)):
                    text = (f'{values[i,j]:.0f}' if key == 'pfc_pauses' else
                            f'{values[i,j]:.3f}' if key == 'p10_bin_jain' else
                            f'{values[i,j]:.1f}')
                    ax.text(j, i, text, ha='center', va='center', fontsize=9,
                            color='white' if color[i,j] < (vmin + vmax)/2 else 'black')
            ax.set_xticks(range(len(timers)), timers)
            ax.set_yticks(range(len(cnps)), cnps)
            ax.set_xlabel('增速间隔（µs）')
            ax.set_ylabel(f'RateAi={ai} Mbps\nCNP 间隔（µs）')
            if row == 0:
                ax.set_title(title, fontsize=10)
            ax.tick_params(direction='in', top=True, right=True)
            fig.colorbar(image, ax=ax, fraction=.045, pad=.02)
    fig.suptitle('固定 alpha gain=1/16、alpha 更新5 µs：CNP × 增速间隔 × 增幅\n每流64 MiB，同步启动；同一颜色范围比较40与400 Mbps增幅', fontsize=13)
    plots.export(fig, 'timer-screen')


def comparison(rows, selected):
    index = {row['case_id']: row for row in rows}
    choices = [(selected['control_staggered'], '上轮配置'),
               (selected['candidate_staggered'], '短反馈与短增速间隔')]
    fig, axes = plt.subplots(3, 2, figsize=(13, 9), layout='constrained', sharex='col', sharey='row')
    for col, (case, title) in enumerate(choices):
        r = index[case]
        x, flows = plots.load(case)
        for i in range(4):
            axes[0, col].plot(x, flows[i], color=plots.COLORS[i], ls=plots.STYLES[i],
                              lw=1.4, label=f'流{i}（{2*i} ms启动）')
        active = np.zeros_like(flows)
        for i in range(4):
            nonzero = np.flatnonzero(flows[i] > 0)
            active[i, nonzero[0]:nonzero[-1]+1] = 1
        count = active.sum(axis=0)
        share = np.divide(100*4096/4178, count, out=np.full(len(x), np.nan), where=count>0)
        axes[0, col].plot(x, share, color='#555555', ls='--', lw=1,
                          label='活跃流 payload 公平参考')
        total = flows.sum(axis=0)
        axes[1, col].plot(x, total, color='#222222', lw=1.4)
        axes[1, col].axhline(100*4096/4178, color='#777777', ls='--', lw=1)
        denom = 4*(flows*flows).sum(axis=0)
        fairness = np.divide(total*total, denom, out=np.full(len(x), np.nan), where=denom>0)
        common = (x*1e6 >= r['common_active_start_ns']) & (x*1e6 < r['common_active_end_ns'])
        fairness[~common] = np.nan
        axes[2, col].plot(x, fairness, color='#0072B2', lw=1.4)
        axes[2, col].axhline(.98, color='#777777', ls='--', lw=1)
        for row in range(3):
            ax = axes[row, col]
            ax.axvspan(r['steady_start_ns']/1e6, r['steady_end_ns']/1e6, color='#BBBBBB', alpha=.18)
            ax.set_xlim(0, x[-1]+.05)
            plots.style(ax)
        changes = r['overrides']
        axes[0, col].set_title(f"{title}：CNP={int(changes['CnpIntervalNs'])/1000:g} µs，"
                               f"增速={int(changes['RateIncreaseTimerNs'])/1000:g} µs，AI={changes['RateAi']}\n"
                               f"窗口 {r['steady_aggregate_gbps']:.2f} Gbps，Jain={r['jain']:.4f}", fontsize=10)
        axes[0, col].set_ylim(bottom=0)
        axes[1, col].set_ylim(0, 105)
        axes[2, col].set_ylim(.8, 1.005)
        axes[2, col].set_xlabel('仿真时间（ms）')
    axes[0, 0].set_ylabel('每流唯一到达 payload（Gbps）')
    axes[1, 0].set_ylabel('聚合 payload（Gbps）')
    axes[2, 0].set_ylabel('100 µs 分箱 Jain')
    axes[0, 0].legend(frameon=False, ncol=2, fontsize=8, loc='lower center')
    fig.suptitle('缩短反馈与增速间隔后的动态公平性：每流128 MiB，0/2/4/6 ms启动\n实际接收吞吐，100 µs分箱；灰色为共同活跃窗口的中段60%', fontsize=13)
    plots.export(fig, 'timer-fair-share')


def main():
    rows = json.loads((plots.RESULTS/'summary.json').read_text())
    screen(rows)
    path = ROOT/'selection.json'
    if path.exists():
        comparison(rows, json.loads(path.read_text()))


if __name__ == '__main__':
    main()
