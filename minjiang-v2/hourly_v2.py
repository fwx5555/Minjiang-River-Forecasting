"""Minjiang inflow: strictly chronological validation, A backtest and B predictions."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

import forecast_v1 as v1


ROOT = Path(__file__).resolve().parent
DEFAULT_DATA = ROOT.parent / "minjiang-forecast" / "private_data" / "mirror"
DEFAULT_PROXY = ROOT.parent / "minjiang-original" / "data"
TARGET = pd.date_range("2014-01-01", "2023-12-31 23:00", freq="h")
HOUR = pd.Timedelta(hours=1)
VALID_START = pd.Timestamp("2018-01-01")
A_START = pd.Timestamp("2020-01-01")
B_START = pd.Timestamp("2022-01-01")


def feature_table(target, proxy, delay, stations, extra_flow=None):
    base, origin, lead = v1.build_features(target, proxy, stations, delay)
    cut = origin - pd.Timedelta(days=delay)
    cols = {}
    # Daily discharge estimates have different ages within the 16 h issue cycle.
    day = (cut - 32 * HOUR).normalize()
    stale = ((target - day) / HOUR).to_numpy() - delay * 24
    cols["age_daily_h"] = stale
    for station in ("shuikou_dam", "nanping", "jianou", "sanming", "shaowu"):
        q = base[f"flow_{station}"]
        delta = base[f"flow_{station}_delta"]
        cols[f"sqrt_q_{station}"] = np.sqrt(q.clip(lower=0))
        cols[f"log_q_{station}"] = np.log1p(q.clip(lower=0))
        cols[f"rising_{station}"] = delta.clip(lower=0)
        cols[f"age_trend_{station}"] = delta * (stale - 48) / 24
        cols[f"excess_{station}"] = (q - base[f"flow_{station}_avg3"]).clip(lower=0)
    rain = pd.read_csv(proxy/"openmeteo_hourly_precipitation.csv", index_col="time",
                       parse_dates=["time"]).sort_index().asfreq("h")
    for basin, stations_in_basin in v1.BASINS.items():
        raw = rain[stations_in_basin]
        mean = raw.mean(axis=1, skipna=False)
        recent = base[f"rain_{basin}_24h"]
        older = (base[f"rain_{basin}_336h"] - recent).clip(lower=0)
        cols[f"rain_wet_{basin}"] = recent * np.sqrt(1 + older)
        cols[f"rain_wet2_{basin}"] = (base[f"rain_{basin}_48h"]-recent) * np.sqrt(1+older)
        cols[f"rain_intense_{basin}"] = (recent-15).clip(lower=0)
        cols[f"rain_lead_{basin}"] = recent * (lead-16)/16
        smoothed = {}
        for halflife in [12, 36, 120, 504]:
            smoothed[f"rain_decay_{basin}_{halflife}"] = mean.ewm(
                halflife=halflife, adjust=False, min_periods=halflife).mean()
        # Two linear reservoirs in series. Propagate the known rainfall forward
        # with zero NEW input, using the target's exact lead and source delay.
        for hours in [18, 48, 120]:
            decay = np.exp(-1/hours)
            first = mean.ewm(alpha=1-decay, adjust=False, min_periods=hours).mean()
            second = first.ewm(alpha=1-decay, adjust=False, min_periods=hours).mean()
            states = pd.DataFrame({"s1":first, "s2":second})
            states.index += 9 * HOUR
            known = v1.select_available(states, cut, target)
            ahead = lead + 9 + 24*delay
            cols[f"routed_{basin}_{hours}"] = decay**ahead * (
                known.s2 + ahead*(1-decay)*known.s1)
        smoothed[f"rain_max_{basin}"] = raw.rolling(24).sum().max(axis=1)
        hourly = pd.DataFrame(smoothed)
        hourly.index += 9 * HOUR
        aligned = v1.select_available(hourly, cut, target)
        cols.update({c: aligned[c] for c in aligned})
    # Local surface weather provides causal wetness and evaporation proxies.
    for var in ["temperature_2m", "relative_humidity_2m", "surface_pressure"]:
        weather = pd.read_csv(proxy/f"openmeteo_hourly_{var}.csv", index_col="time",
                              parse_dates=["time"]).sort_index().asfreq("h").mean(axis=1)
        hourly = pd.DataFrame({f"{var}_{n}h": weather.rolling(n).mean() for n in [24,168]})
        hourly.index += 9 * HOUR
        aligned = v1.select_available(hourly, cut, target)
        cols.update({c: aligned[c] for c in aligned})
    if extra_flow is not None:
        hourly = pd.read_csv(extra_flow, usecols=["location_id","time","river_discharge"],
                             parse_dates=["time"])
        daily = hourly.pivot(index="time",columns="location_id",values="river_discharge")
        daily = daily.sort_index().asfreq("D")
        daily.columns = ["extra_q_"+str(c) for c in daily.columns]
        features = pd.concat([daily, daily.diff().add_suffix("_change"),
                              daily.rolling(5).mean().add_suffix("_mean5")], axis=1)
        aligned = v1.select_available(features, day, target)
        cols.update({c: aligned[c] for c in aligned})
    return base, pd.concat([base, pd.DataFrame(cols, index=target)], axis=1), origin, lead


def booster():
    return HistGradientBoostingRegressor(max_iter=190, max_leaf_nodes=15,
             min_samples_leaf=80, l2_regularization=15, learning_rate=0.055,
             early_stopping=False, random_state=2026)


def candidates(base, x, labels, train, evaluation):
    y = labels.loc[train]
    pred = v1.models(base.loc[train], y, base.loc[evaluation], ["mean", "seasonal", "ridge", "hgb"])
    q = x["flow_shuikou_dam"].fillna(0).clip(lower=0)
    scale = (1 + q / 800)**0.55
    xt, xe = x.loc[train], x.loc[evaluation]
    linear = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), Ridge(alpha=800))
    linear.fit(xt, y, ridge__sample_weight=1 / scale.loc[train])
    pred["hydro_linear"] = linear.predict(xe).clip(0)
    residual = booster().fit(xt, y - linear.predict(xt))
    pred["hydro_residual"] = (linear.predict(xe) + residual.predict(xe)).clip(0)
    relative = booster().fit(xt, y / scale.loc[train])
    pred["flow_scaled_tree"] = (relative.predict(xe) * scale.loc[evaluation].to_numpy()).clip(0)
    pred["hydro_ensemble"] = (pred["flow_scaled_tree"] + pred["hydro_residual"] + pred["hydro_linear"]) / 3
    return pred


def masks(target, origin, labels, start, stop):
    ev = (target >= start) & (target < stop)
    first_issue = origin[ev].min()
    train = (target < first_issue) & labels.notna()
    return train, ev


def statistics(y, predictions, cutoff):
    return pd.DataFrame([dict(model=name, **v1.metrics(y, pred, cutoff)) for name, pred in predictions.items()])


def fingerprint(args):
    paths = [ROOT/"hourly_v2.py", ROOT/"forecast_v1.py",
             v1.unique_file(args.data, "A-*入库流量*.csv"),
             args.proxy/"glofas_daily_discharge.csv"]
    paths += [args.proxy/f"openmeteo_hourly_{v}.csv" for v in
              ("precipitation","temperature_2m","relative_humidity_2m","surface_pressure")]
    paths += args.stations
    if args.extra_flow is not None:
        paths.append(args.extra_flow)
    return {str(p.name): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def run(args):
    args.out.mkdir(parents=True, exist_ok=True)
    a_labels = v1.read_target(v1.unique_file(args.data, "A-*入库流量*.csv"))
    labels = a_labels.reindex(TARGET)
    base, x, origin, lead = feature_table(TARGET, args.proxy, args.delay_days,
                                          args.stations, args.extra_flow)
    lock = args.out / "selection.json"
    sig = fingerprint(args)
    if args.stage == "validate":
        last_exclusive = origin[TARGET == A_START][0]
        train, ev = masks(TARGET, origin, labels, VALID_START, last_exclusive)
        pred = candidates(base, x, labels, train, ev)
        scores = statistics(labels[ev], pred, labels[train].quantile(.95))
        scores.to_csv(args.out/"validation.csv", index=False)
        winner = scores.loc[scores.rmse.idxmin(), "model"]
        selection = dict(winner=winner, delay_days=args.delay_days, sha256=sig,
                         last_fit=str(TARGET[train].max()), last_selection=str(TARGET[ev].max()),
                         first_A_issue=str(last_exclusive))
        lock.write_text(json.dumps(selection, ensure_ascii=False, indent=2), encoding="utf-8")
        print(scores.to_string(index=False))
        return
    selection = json.loads(lock.read_text(encoding="utf-8"))
    if selection["sha256"] != sig or selection["delay_days"] != args.delay_days:
        raise ValueError("Inputs or code changed after validation; run validate first")
    winner = selection["winner"]
    train, ev = masks(TARGET, origin, labels, A_START, B_START)
    pred = candidates(base, x, labels, train, ev)
    # Evaluation targets are opened only after model selection and after predicting A.
    b_labels = v1.read_target(v1.unique_file(args.data, "B-*入库流量*.csv"))
    y = b_labels.reindex(TARGET[ev])
    if y.isna().any():
        raise ValueError("Incomplete A evaluation labels")
    threshold = labels[train].quantile(.95)
    stat = statistics(y, pred, threshold)
    stat.to_csv(args.out/"evaluation.csv", index=False)
    selected = pred[winner]
    predictions = pd.DataFrame({"TIME":TARGET[ev],"issue_time":origin[ev],"lead_hours":lead[ev],
                                "V_pred":selected,"v1_ridge":pred["ridge"],"v1_hgb":pred["hgb"]})
    predictions.to_csv(args.out/"hindcast_A.csv", index=False)
    # Paired errors grouped by year and forecast horizon.
    detail = []
    groups = {str(year): y.index.year == year for year in [2020,2021]}
    groups.update({f"+{h}h": lead[ev] == h for h in range(9,25)})
    for group, mask in groups.items():
        for name in dict.fromkeys([winner, "ridge", "hgb"]):
            detail.append(dict(group=group, model=name, **v1.metrics(y[mask], pred[name][mask], threshold)))
    pd.DataFrame(detail).to_csv(args.out/"breakdown.csv", index=False)
    labels = pd.concat([a_labels, b_labels]).reindex(TARGET)
    train_b, ev_b = masks(TARGET, origin, labels, B_START, pd.Timestamp("2024"))
    pred_b = candidates(base, x, labels, train_b, ev_b)[winner]
    grid = pd.DataFrame({"TIME":TARGET[ev_b], "V":pred_b}).set_index("TIME")
    template = v1.read_csv(v1.unique_file(args.data, "submit_example_B*.csv"))
    times = pd.to_datetime(template.TIME, format="mixed")
    if times.duplicated().any() or not times.isin(grid.index).all() or not np.isfinite(grid.V).all():
        raise ValueError("Invalid B grid, forecast or template")
    grid.to_csv(args.out/"submission_B_full.csv")
    grid.loc[times].to_csv(args.out/"submission_B_template.csv")
    summary = dict(winner=winner, A_last_fit=str(TARGET[train].max()),
                   A_first_issue=str(origin[ev].min()), B_last_fit=str(TARGET[train_b].max()),
                   B_first_issue=str(origin[ev_b].min()), n_B=len(grid), n_template=len(times),
                   test_label_sha256=hashlib.sha256(v1.unique_file(args.data,"B-*入库流量*.csv").read_bytes()).hexdigest(),
                   feature_count=x.shape[1])
    (args.out/"audit.json").write_text(json.dumps(summary,indent=2), encoding="utf-8")
    print(stat.to_string(index=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["validate","evaluate"])
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--proxy", type=Path, default=DEFAULT_PROXY)
    parser.add_argument("--delay-days", type=int, default=0)
    parser.add_argument("--out", type=Path, default=ROOT/"results")
    parser.add_argument("--stations", type=Path, nargs="*", default=[])
    parser.add_argument("--extra-flow", type=Path, help="Optional WPS/Open-Meteo daily flow file")
    with threadpool_limits(limits=3):
        run(parser.parse_args())
