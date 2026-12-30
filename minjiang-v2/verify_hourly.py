"""Independently check causal input boundaries, per-hour forecasts and template alignment."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from hourly_v2 import DEFAULT_DATA, HOUR, ROOT, feature_table, v1


def verify_perturbations(delay):
    hours = pd.date_range("2017-09-01","2018-01-20",freq="h")
    days = pd.date_range(hours[0],hours[-1],freq="D")
    targets = pd.date_range("2018-01-01","2018-01-19 23:00",freq="h")
    cutoff = pd.Timestamp("2018-01-07 07:00")
    source_cutoff = cutoff - pd.Timedelta(days=delay)
    names = sum(v1.BASINS.values(), [])
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        for altered in [False,True]:
            hourly = pd.DataFrame(1., index=hours,columns=names)
            flow = pd.DataFrame(3.,index=days,columns=["shuikou_dam","nanping","jianou","sanming","shaowu"])
            extra = pd.DataFrame({"location_id":1,"time":days,"river_discharge":5.})
            if altered:
                hourly.loc[hours > source_cutoff - 9*HOUR] = 100.
                day_limit = (source_cutoff - 32*HOUR).normalize()
                flow.loc[days > day_limit] = 200.
                extra.loc[days > day_limit,"river_discharge"] = 300.
            for var in ("precipitation","surface_pressure","temperature_2m","relative_humidity_2m"):
                hourly.rename_axis("time").to_csv(folder/f"openmeteo_hourly_{var}.csv")
            tidy = flow.rename_axis(index="date",columns="station").stack().rename("river_discharge_m3s")
            tidy.to_csv(folder/"glofas_daily_discharge.csv")
            extra.to_csv(folder/"extra.csv",index=False)
            _, x, origin, _ = feature_table(targets, folder, delay, [], folder/"extra.csv")
            if not altered:
                expected = x
            else:
                before = origin <= cutoff
                pd.testing.assert_frame_equal(x[before], expected[before])
                for prefix in ("routed_", "extra_q_", "temperature_2m_", "rain_", "flow_"):
                    group = x.columns.str.startswith(prefix)
                    if x.loc[~before,group].equals(expected.loc[~before,group]):
                        raise AssertionError(f"Inactive perturbation for {prefix}")


def paired_block_interval(y, winner, baseline):
    # Paired calendar months retain within-month time dependence.
    errors = pd.DataFrame({"selected":(winner-y)**2, "reference":(baseline-y)**2,
                           "n":np.ones(len(y))},index=y.index).groupby(y.index.to_period("M")).sum()
    months = errors.to_numpy()
    draws = np.random.default_rng(20261121).integers(len(months),size=(2000,len(months)))
    sums = months[draws].sum(axis=1)
    improvement = 1 - np.sqrt(sums[:,0]/sums[:,1])
    return [round(float(x), 3) for x in np.quantile(improvement, [.025, .975])*100]


def verify_policy(data_dir,out):
    policy = json.loads((out/"hourly_policy.json").read_text(encoding="utf-8"))
    truth = v1.read_target(v1.unique_file(data_dir,"B-*入库流量*.csv"))
    template = v1.read_csv(v1.unique_file(data_dir,"submit_example_B*.csv"))
    for delay, info in policy.items():
        folder = out/info["directory"]
        selected = info["model"]
        grid = pd.read_csv(folder/"hindcast_A.csv",parse_dates=["TIME","issue_time"]).set_index("TIME")
        pd.testing.assert_index_equal(grid.index, truth.index, check_names=False)
        np.testing.assert_array_equal((grid.index - grid.issue_time)/HOUR,grid.lead_hours)
        assert set(grid.lead_hours)==set(range(9,25)) and len(grid)==17544
        chosen = json.loads((folder/"selection.json").read_text(encoding="utf-8"))
        audit = json.loads((folder/"audit.json").read_text(encoding="utf-8"))
        assert chosen["last_selection"] < audit["A_first_issue"] and audit["A_last_fit"] < audit["A_first_issue"]
        assert audit["B_last_fit"] < audit["B_first_issue"]
        scores = pd.read_csv(folder/"evaluation.csv").set_index("model")
        err = grid.V_pred - truth
        np.testing.assert_allclose(np.sqrt(np.mean(err**2)), scores.loc[selected,"rmse"])
        np.testing.assert_allclose(err.abs().mean(),scores.loc[selected,"mae"])
        b = pd.read_csv(folder/"submission_B_full.csv",parse_dates=["TIME"]).set_index("TIME")
        actual = pd.read_csv(folder/"submission_B_template.csv",parse_dates=["TIME"]).set_index("TIME")
        assert b.index.equals(pd.date_range("2022","2023-12-31 23:00",freq="h")) and np.isfinite(b.V).all()
        pd.testing.assert_frame_equal(b.loc[pd.to_datetime(template.TIME)],actual)
        uncertainty = {col:paired_block_interval(truth,grid.V_pred,grid[col]) for col in ["v1_ridge","v1_hgb"]}
        print(f"delay={delay}, n={len(grid)}, locked={selected}, B-template={len(actual)}, "
              f"month-bootstrap 95% relative RMSE reduction interval (%): {uncertainty}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,default=DEFAULT_DATA)
    parser.add_argument("--out",type=Path,default=ROOT)
    args = parser.parse_args()
    for delay in (0,7):
        verify_perturbations(delay)
        print(f"delay={delay}: future perturbations of rainfall, surface weather, daily and extra flow passed")
    verify_policy(args.data,args.out)
