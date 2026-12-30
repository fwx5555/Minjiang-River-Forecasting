"""Draw post-evaluation figures for the selected hourly model."""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd

from forecast import ROOT, read_target, unique_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT/"results_proxy")
    parser.add_argument("--data", type=Path, default=ROOT/"private_data"/"mirror")
    args = parser.parse_args()
    truth = read_target(unique_file(args.data, "B-*入库流量*.csv"))
    predictions = pd.read_csv(args.out/"hindcast_A.csv", index_col="TIME", parse_dates=["TIME"])
    flow = pd.concat([truth.rename("observed"), predictions.V_pred.rename("forecast")], axis=1)
    peak = flow.observed.idxmax()
    event = flow.loc[peak-pd.Timedelta(days=3):peak+pd.Timedelta(days=3)]
    leads = pd.read_csv(args.out/"diagnostics.csv").dropna(subset=["lead"])
    plt.rcParams.update({"font.family": ["Microsoft YaHei", "DejaVu Sans"],
                         "axes.spines.top": False, "axes.spines.right": False,
                         "axes.unicode_minus": False, "font.size": 10})
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(12, 4), gridspec_kw={"width_ratios":[1.7, 1]},
                                  layout="constrained")
    ax.plot(event.index, event.observed, label="入库流量标签", color="#34475a", linewidth=1.2)
    ax.plot(event.index, event.forecast, label="按起报时刻预测", color="#007e83", linewidth=2)
    ax.scatter([peak], [flow.at[peak, "observed"]], color="#34475a", s=25)
    ax.set_title("A 榜回测最高流量前后 3 天", loc="left", weight="bold")
    ax.set_ylabel("入库流量（m³/s）")
    ax.xaxis.set_major_locator(mdates.DayLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d"))
    ax.set_xlabel(str(peak.year)+" 年")
    ax.legend(frameon=False, loc="upper left")
    bx.plot(leads.lead, leads.rmse, marker="o", markersize=3.5, color="#007e83", linewidth=2)
    bx.set_title("全测试期，按预见期拆分", loc="left", weight="bold")
    bx.set_xlabel("从起报到目标时刻（小时）")
    bx.set_ylabel("RMSE（m³/s）")
    bx.set_xticks([9, 12, 15, 18, 21, 24])
    for axis in (ax, bx):
        axis.grid(axis="y", color="#dce5e8", linewidth=0.7)
        axis.set_axisbelow(True)
    fig.savefig(args.out/"hourly_review.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    main()
