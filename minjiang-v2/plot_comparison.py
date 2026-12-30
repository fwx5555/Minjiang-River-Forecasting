"""Draw the two tasks on separate axes; each window centers on its largest test label."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd


ROOT = Path(__file__).resolve().parent


def plot(ax, truth, forecasts, span, title):
    peak = truth.idxmax()
    event = slice(peak-span,peak+span)
    ax.plot(truth.loc[event], color="#354456", lw=1.7,label="目标值")
    for (name,pred),color in zip(forecasts,["#bb762a","#007c80"]):
        ax.plot(pred.loc[event],label=name,color=color,lw=1.6)
    ax.set(title=title, ylabel="流量（m³/s）",xlabel=f"{peak.year} 年")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d"))
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=2 if span.days>4 else 1))
    ax.legend(frameon=False)
    ax.grid(axis="y",alpha=.2)


def main():
    plt.rcParams.update({"font.family":["Microsoft YaHei","DejaVu Sans"],"axes.spines.top":False,
                         "axes.spines.right":False,"axes.unicode_minus":False})
    f,axs=plt.subplots(1,2,figsize=(12,4), layout="constrained")
    day=pd.read_csv(ROOT/"daily_results/predictions.csv",index_col="target_date",parse_dates=True)
    q=pd.read_csv(ROOT.parent/"minjiang-original/data/glofas_daily_discharge.csv",parse_dates=["date"])
    y=q[q.station=="nanping"].set_index("date").river_discharge_m3s.loc[day.index]
    plot(axs[0],y,[("组员 Ridge",day.group_ridge),("新版 Ridge",day.routing_ridge)],
         pd.Timedelta(days=8),"南平次日日均流量 · 测试期最高峰")
    hour=pd.read_csv(ROOT/"results/hindcast_A.csv",index_col="TIME",parse_dates=True)
    source=next((ROOT.parent/"minjiang-forecast/private_data/mirror").rglob("B-*入库流量*.csv"))
    truth=pd.read_csv(source,usecols=["TIME","V"],index_col="TIME",parse_dates=True).V
    plot(axs[1],truth,[("上轮 Ridge",hour.v1_ridge),("新版集成",hour.V_pred)],
         pd.Timedelta(days=3),"逐时入库流量 · A 榜回测最高峰")
    f.savefig(ROOT/"audit/peak_comparison.png",dpi=150)
    plt.close(f)


if __name__=="__main__":
    main()
