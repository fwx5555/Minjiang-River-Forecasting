"""Reproduce the hourly Minjiang hindcast and write the local B-format predictions."""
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


ROOT = Path(__file__).resolve().parent
HOUR = pd.Timedelta(hours=1)
BASINS = {
    "jianxi": ["jianyang", "jianou", "pucheng", "wuyishan"],
    "futunxi": ["shaowu", "guangze", "taining", "jiangle"],
    "shaxi": ["sanming", "yongan", "youxi"],
    "main": ["nanping"],
}


def unique_file(folder, pattern):
    matches = list(folder.rglob(pattern))
    if len(matches) != 1:
        raise ValueError(f"Expected one {pattern} under {folder}, found {matches}")
    return matches[0]


def read_csv(path, **kwargs):
    for encoding in ["utf-8-sig", "gb18030"]:
        try:
            return pd.read_csv(path, encoding=encoding, **kwargs)
        except UnicodeDecodeError:
            if encoding == "gb18030":
                raise


def read_target(path):
    df = read_csv(path, usecols=["TIME", "V"])
    stamps = pd.to_datetime(df.TIME, format="mixed", errors="raise")
    values = pd.to_numeric(df.V, errors="raise")
    if stamps.isna().any() or not stamps.eq(stamps.dt.floor("h")).all():
        raise ValueError(f"Invalid hourly timestamps in {path}")
    s = pd.Series(values.to_numpy(dtype=float), index=pd.DatetimeIndex(stamps)).sort_index()
    if s.index.has_duplicates:
        if s.groupby(level=0).nunique(dropna=False).gt(1).any():
            raise ValueError(f"Conflicting duplicate labels in {path}")
        s = s[~s.index.duplicated()]
    return s.replace([np.inf, -np.inf], np.nan)


def forecast_clock(target):
    """Issue once per 16 hours. Tile the target grid with nonoverlapping +9..+24 blocks."""
    delta = (target - pd.Timestamp("2014-01-01")) // HOUR
    lead = np.asarray(9 + delta % 16)
    origin = target - pd.to_timedelta(lead, unit="h")
    return origin, lead


def select_available(frame, origin, target):
    if frame.index.has_duplicates or not frame.index.is_monotonic_increasing:
        raise ValueError("Source timestamps must be unique and increasing")
    return frame.reindex(origin).set_axis(target)


def rain_features(path):
    rain = pd.read_csv(path, index_col="time", parse_dates=["time"]).sort_index()
    if rain.index.has_duplicates:
        raise ValueError("Duplicate hourly precipitation timestamps")
    rain = rain.asfreq("h")
    if (rain < 0).any().any():
        raise ValueError("Negative precipitation")
    cols = {}
    for basin, stations in BASINS.items():
        s = rain[stations].mean(axis=1, skipna=False)
        for hours in [6, 24, 48, 96, 168, 336]:
            cols[f"rain_{basin}_{hours}h"] = s.rolling(hours).sum()
    result = pd.DataFrame(cols)
    # The source has naive clocks. Allow 8 hours for UTC->China plus one full hour.
    result.index += 9 * HOUR
    return result


def discharge_features(path, origin, target):
    q = pd.read_csv(path, parse_dates=["date"])
    q = q.pivot(index="date", columns="station", values="river_discharge_m3s").sort_index().asfreq("D")
    # A daily aggregate becomes usable only AFTER the entire source day has ended.
    # An additional 8 h covers UTC dates. Operational release time is undocumented.
    available_date = (origin - 32 * HOUR).normalize()
    cols = {}
    for name, s in q.items():
        cols[f"flow_{name}"] = s
        cols[f"flow_{name}_delta"] = s.diff()
        cols[f"flow_{name}_avg3"] = s.rolling(3).mean()
    return select_available(pd.DataFrame(cols), available_date, target)


def build_features(target, proxy, station_paths, proxy_delay_days=0):
    origin, lead = forecast_clock(target)
    doy = 2 * np.pi * (target.dayofyear - 1) / 365.25
    hod = 2 * np.pi * target.hour / 24
    calendar = pd.DataFrame(dict(season_sin=np.sin(doy), season_cos=np.cos(doy),
                                 hour_sin=np.sin(hod), hour_cos=np.cos(hod), lead=lead), index=target)
    parts = [calendar]
    if station_paths:
        from hourly_covariates import load_hourly_covariates
        canonical = pd.date_range(origin.min() - 14 * pd.Timedelta(days=1), origin.max(), freq="h")
        stations = load_hourly_covariates(station_paths, canonical)
        # Adapter timestamps already include its one-hour reporting delay.
        parts.append(select_available(stations, origin, target))
    if proxy:
        if proxy_delay_days < 0:
            raise ValueError("Proxy publication delay must be nonnegative")
        proxy_origin = origin - pd.Timedelta(days=proxy_delay_days)
        rain = rain_features(proxy / "openmeteo_hourly_precipitation.csv")
        parts += [select_available(rain, proxy_origin, target),
                  discharge_features(proxy / "glofas_daily_discharge.csv", proxy_origin, target)]
    return pd.concat(parts, axis=1), origin, lead


def models(x, y, xout, names):
    """Fit only requested candidates, using identical labels and chronological boundaries."""
    result = {}
    if "mean" in names:
        result["mean"] = np.full(len(xout), y.mean())
    if "seasonal" in names:
        by_month = y.groupby(y.index.month).mean()
        result["seasonal"] = xout.index.month.map(by_month).to_numpy()
    for name in names:
        if name in ("mean", "seasonal"):
            continue
        cols = x.columns
        if name == "ridge":
            model = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), Ridge(alpha=100))
        else:
            if name == "hgb_no_proxy":
                cols = [c for c in cols if not c.startswith(("rain_", "flow_"))]
            model = HistGradientBoostingRegressor(max_iter=180, max_leaf_nodes=15,
                        min_samples_leaf=80, learning_rate=0.06, l2_regularization=10,
                        early_stopping=False, random_state=42)
        model.fit(x[cols], y)
        result[name] = np.maximum(model.predict(xout[cols]), 0)
    return result


def metrics(y, pred, threshold):
    valid = y.notna().to_numpy()
    err = pred[valid] - y.to_numpy()[valid]
    if not len(err) or not np.isfinite(err).all():
        raise ValueError("Empty or non-finite evaluation")
    rmse = float(np.sqrt(np.mean(err**2)))
    peak = y.to_numpy()[valid] >= threshold
    return dict(n=len(err), rmse=rmse, mae=float(np.mean(abs(err))),
                score=1/(1+rmse), peak_n=int(peak.sum()),
                peak_rmse=float(np.sqrt(np.mean(err[peak]**2))) if peak.any() else None)


def run(args):
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    files = [unique_file(args.data, p) for p in ["A-*入库流量*.csv", "B-*入库流量*.csv"]]
    a, b = map(read_target, files)
    if a.index.max() >= pd.Timestamp("2020-01-01") or b.index.min() < pd.Timestamp("2020-01-01") or b.index.max() >= pd.Timestamp("2022-01-01"):
        raise ValueError("Unexpected A/B target date coverage")
    target = pd.date_range("2014-01-01", "2023-12-31 23:00", freq="h")
    labels = pd.concat([a, b]).reindex(target)
    proxy = None if args.no_proxy else args.proxy
    x, origin, lead = build_features(target, proxy, args.stations, args.proxy_delay_days)
    candidates = ["mean", "seasonal", "ridge", "hgb"]
    if proxy:
        candidates.append("hgb_no_proxy")
    reports, detail, audit = [], [], {}
    chosen = None
    for phase, start, stop in [("validation", "2018", "2020"), ("test_A", "2020", "2022"), ("forecast_B", "2022", "2024")]:
        evaluation = (target >= pd.Timestamp(start)) & (target < pd.Timestamp(stop))
        if phase == "validation":
            # The hyperparameter/model choice must also be known before A's first issue.
            evaluation &= target < origin[target == pd.Timestamp(stop)][0]
        cutoff = origin[evaluation].min()
        # No fitted target may occur at or after the first issue of the next period.
        train = (target < cutoff) & labels.notna()
        train_y = labels[train]
        test_y = labels[evaluation]
        names = [chosen] if phase == "forecast_B" else candidates
        preds = models(x[train], train_y, x[evaluation], names)
        audit[phase] = dict(first_issue=str(cutoff), last_fit_label=str(train_y.index.max()),
                            train_n=len(train_y), requested_hours=int(evaluation.sum()),
                            available_labels=int(test_y.count()), last_target=str(test_y.index.max()))
        if phase == "forecast_B":
            submission = pd.DataFrame({"TIME": target[evaluation], "V": preds[chosen]})
            if not np.isfinite(submission.V).all() or submission.TIME.duplicated().any():
                raise ValueError("Invalid submission")
            template = unique_file(args.data, "submit_example_B*.csv")
            tmpl = read_csv(template)
            timecol = next((c for c in tmpl if c.strip().upper() == "TIME"), None)
            if timecol is None or list(tmpl.columns) != ["TIME", "V"]:
                raise ValueError("Unexpected B template columns")
            template_times = pd.DatetimeIndex(pd.to_datetime(tmpl[timecol], format="mixed"))
            if template_times.has_duplicates or not template_times.isin(target[evaluation]).all():
                raise ValueError("B template has duplicate or out-of-period timestamps")
            aligned = submission.set_index("TIME").loc[template_times].rename_axis("TIME")
            aligned.to_csv(out/"submission_B_template.csv", encoding="utf-8",
                           date_format="%Y-%m-%d %H:%M:%S")
            audit[phase]["template_missing_times"] = [
                str(t) for t in target[evaluation].difference(template_times)]
            submission.to_csv(out/"submission_B.csv", index=False, encoding="utf-8", date_format="%Y-%m-%d %H:%M:%S")
            continue
        threshold = train_y.quantile(0.95)
        for name, pred in preds.items():
            reports.append(dict(phase=phase, model=name, **metrics(test_y, pred, threshold)))
        if phase == "validation":
            chosen = min(reports, key=lambda row: row["rmse"])["model"]
            audit[phase]["last_selection_label"] = str(test_y.dropna().index.max())
        if phase == "test_A":
            pred = preds[chosen]
            for h in range(9, 25):
                mask = lead[evaluation] == h
                detail.append(dict(lead=h, **metrics(test_y[mask], pred[mask], threshold)))
            for year in [2020, 2021]:
                mask = test_y.index.year == year
                detail.append(dict(year=year, **metrics(test_y[mask], pred[mask], threshold)))
            pd.DataFrame({"TIME": target[evaluation], "issue_time": origin[evaluation],
                          "lead_hours": lead[evaluation], "V_pred": pred}).to_csv(out/"hindcast_A.csv", index=False)
    pd.DataFrame(reports).to_csv(out/"metrics.csv", index=False)
    pd.DataFrame(detail).to_csv(out/"diagnostics.csv", index=False)
    audit["selected_on_validation"] = chosen
    audit["proxy_extra_delay_days"] = args.proxy_delay_days if proxy else None
    audit["feature_columns"] = list(x.columns)
    audit["input_sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    (out/"audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(pd.DataFrame(reports).round(5).to_string(index=False))
    print(f"Validation winner: {chosen}. Local outputs: {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT/"private_data"/"mirror")
    parser.add_argument("--proxy", type=Path, default=ROOT.parent/"minjiang-original"/"data")
    parser.add_argument("--no-proxy", action="store_true")
    parser.add_argument("--proxy-delay-days", type=int, default=0,
                        help="Additional whole days after the proxy timestamps become eligible")
    parser.add_argument("--stations", type=Path, nargs="+", default=[])
    parser.add_argument("--out", type=Path, default=ROOT/"results_proxy")
    with threadpool_limits(limits=4):
        run(parser.parse_args())
