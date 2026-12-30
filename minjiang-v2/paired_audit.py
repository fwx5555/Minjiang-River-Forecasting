"""Paired block bootstrap and independent metric reconstruction from saved forecasts."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent


def paired(truth, old, new, hours_per_day):
    errors = np.column_stack((old-truth, new-truth)) ** 2
    per_day = errors.reshape(-1,hours_per_day,2).mean(axis=1)
    n = len(per_day)
    rng = np.random.default_rng(2026)
    delta = []
    for _ in range(2000):
        starts = rng.integers(0,n,size=(n+13)//14)
        ids = ((starts[:,None] + np.arange(14)) % n).ravel()[:n]
        a,b = np.sqrt(per_day[ids].mean(axis=0))
        delta.append(b-a)
    baseline,current = np.sqrt(errors.mean(axis=0))
    lo,hi = np.percentile(delta,[2.5,97.5])
    return dict(baseline_rmse=baseline,selected_rmse=current,
                difference=current-baseline,low95=lo,high95=hi)


def main():
    files = ROOT.parent/"minjiang-forecast/private_data/mirror"
    labels = pd.read_csv(next(files.rglob("B-*入库流量*.csv")),parse_dates=["TIME"]).set_index("TIME").V
    policy = json.loads((ROOT/"hourly_policy.json").read_text())
    rows = []
    for delay, decision in policy.items():
        out = ROOT/decision["directory"]
        forecast = pd.read_csv(out/"hindcast_A.csv",parse_dates=["TIME","issue_time"]).set_index("TIME")
        assert len(forecast)==17544 and forecast.index.equals(labels.index)
        assert np.array_equal((forecast.index-forecast.issue_time)/pd.Timedelta(hours=1),forecast.lead_hours)
        time = json.loads((out/"selection.json").read_text(encoding="utf-8"))
        assert pd.Timestamp(time["last_selection"]) < forecast.issue_time.min()
        for name in ["v1_ridge","v1_hgb"]:
            rows.append(dict(task="hourly", delay=delay, reference=name,
                             **paired(labels.to_numpy(),forecast[name],forecast.V_pred,24)))
    daily = pd.read_csv(ROOT/"daily_results/predictions.csv",parse_dates=["target_date"]).set_index("target_date")
    q = pd.read_csv(ROOT.parent/"minjiang-original/data/glofas_daily_discharge.csv",parse_dates=["date"])
    truth = q.loc[q.station.eq("nanping")].set_index("date").river_discharge_m3s.loc[daily.index]
    rows.append(dict(task="daily",delay=0,reference="group_ridge",
                     **paired(truth,daily.group_ridge,daily.routing_ridge,1)))
    result = pd.DataFrame(rows)
    (ROOT/"audit").mkdir(exist_ok=True)
    result.to_csv(ROOT/"audit/paired_rmse.csv", index=False)
    print(result.to_string(index=False))


if __name__ == "__main__":
    main()
