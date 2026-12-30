"""Verify the chronology, forward-only features and scored local forecast artifacts."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from forecast import BASINS, build_features


ROOT = Path(__file__).resolve().parent
HOUR = pd.Timedelta(hours=1)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def load_csv(path):
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return pd.read_csv(path, encoding=encoding)
        except UnicodeDecodeError:
            if encoding == "gb18030":
                raise


def table(path):
    df = load_csv(path)
    df["TIME"] = pd.to_datetime(df["TIME"], format="mixed")
    return df.set_index("TIME", verify_integrity=True)


def perturbation_check():
    # Changes start just AFTER the latest available source records at this origin.
    # Each source also has to change a later feature, to rule out an inert fixture.
    target = pd.date_range("2018-01-22", "2018-02-03 23:00", freq="h")
    hours = pd.date_range("2018-01-01", "2018-02-04", freq="h")
    cutoff = pd.Timestamp("2018-01-29 07:00")
    days = pd.date_range(hours[0], hours[-1], freq="D")
    locations = sum(BASINS.values(), [])
    with TemporaryDirectory() as temp:
        root = Path(temp)
        station_file = root / "rain.csv"
        for changed in (False, True):
            rain = pd.DataFrame(1.0, index=hours, columns=locations)
            discharge = pd.DataFrame(dict(date=days, station="nanping", river_discharge_m3s=40.0))
            station = pd.DataFrame(dict(NAME="雨量", SENID="101", TIME=hours, V=5.0))
            if changed:
                rain.loc[hours > cutoff - 9 * HOUR] = 1000
                discharge.loc[days > (cutoff - 32 * HOUR).normalize(), "river_discharge_m3s"] = 2000
                station.loc[hours > cutoff - HOUR, "V"] = 3000
            rain.rename_axis("time").to_csv(root / "openmeteo_hourly_precipitation.csv")
            discharge.to_csv(root / "glofas_daily_discharge.csv", index=False)
            station.to_csv(station_file, index=False)
            features, origin, _ = build_features(target, root, [station_file])
            if not changed:
                original = features
            else:
                early = origin <= cutoff
                check(early.any() and (~early).any(), "Fixture does not straddle cutoff")
                pd.testing.assert_frame_equal(original.loc[early], features.loc[early])
                for prefix in ("rain_", "flow_", "obs_"):
                    columns = features.columns.str.startswith(prefix)
                    check(columns.any(), f"Missing feature family {prefix}")
                    check(not original.loc[~early, columns].equals(features.loc[~early, columns]),
                          f"Perturbation did not affect later {prefix} features")


def find(root, pattern):
    files = list(root.rglob(pattern))
    check(len(files) == 1, f"Expected one {pattern!r} under {root}")
    return files[0]


def verify_outputs(data, out):
    audit = json.loads((out / "audit.json").read_text(encoding="utf-8"))
    metrics = pd.read_csv(out / "metrics.csv").set_index(["phase", "model"], verify_integrity=True)
    best = audit["selected_on_validation"]
    valid = metrics.loc["validation"]
    check(best == valid.rmse.idxmin(), "Chosen model differs from validation winner")
    labels = table(find(data, "B-*入库流量*.csv")).V
    earlier_labels = table(find(data, "A-*入库流量*.csv")).V
    selection_cutoff = pd.Timestamp(audit["test_A"]["first_issue"])
    eligible = earlier_labels.loc[(earlier_labels.index >= "2018") &
                                  (earlier_labels.index < selection_cutoff)].dropna()
    check(valid.n.eq(len(eligible)).all(), "Validation includes unavailable labels or omits available hours")
    if "last_selection_label" in audit["validation"]:
        check(pd.Timestamp(audit["validation"]["last_selection_label"]) == eligible.index.max(),
              "Incorrect last selection label")
    for phase in ("validation", "test_A", "forecast_B"):
        timing = audit[phase]
        check(pd.Timestamp(timing["last_fit_label"]) < pd.Timestamp(timing["first_issue"]),
              f"Training reaches the first forecast issue in {phase}")
    a = table(out / "hindcast_A.csv")
    a_hours = pd.date_range("2020-01-01", "2021-12-31 23:00", freq="h")
    check(a.index.equals(a_hours), "A timestamps must cover all 17,544 hours in order")
    issuance = pd.to_datetime(a.issue_time, format="mixed")
    lead = (a.index.to_series() - issuance) / HOUR
    check(np.array_equal(lead, a.lead_hours) and set(lead) == set(range(9, 25)), "Incorrect leads")
    check(issuance.min() == selection_cutoff, "Unexpected A start issue")
    unique_origins = pd.DatetimeIndex(issuance.unique())
    check(np.all(np.diff(unique_origins) == 16 * HOUR), "Unexpected issuance interval")
    check(np.isfinite(a.V_pred).all(), "Nonfinite A prediction")
    truth = labels.reindex(a.index)
    err = (a.V_pred - truth).dropna()
    row = metrics.loc[("test_A", best)]
    check(row.n == len(err), "Wrong number of scored A rows")
    rmse = np.sqrt(err.pow(2).mean())
    np.testing.assert_allclose([rmse, err.abs().mean(), 1 / (1 + rmse)],
                               [row.rmse, row.mae, row.score], rtol=1e-10)
    diagnostics = pd.read_csv(out / "diagnostics.csv")
    per_lead = diagnostics.dropna(subset=["lead"]).set_index("lead").sort_index()
    observed = err.pow(2).groupby(a.lead_hours).agg(["mean", "count"])
    np.testing.assert_array_equal(observed.index, per_lead.index)
    np.testing.assert_array_equal(observed["count"], per_lead.n)
    np.testing.assert_allclose(np.sqrt(observed["mean"]), per_lead.rmse)
    b = table(out / "submission_B.csv")
    b_hours = pd.date_range("2022-01-01", "2023-12-31 23:00", freq="h")
    check(b.index.equals(b_hours) and list(b) == ["V"] and np.isfinite(b.V).all(),
          "B column, values or full hourly coverage mismatch")
    template = table(find(data, "submit_example_B*.csv"))
    aligned = table(out / "submission_B_template.csv")
    pd.testing.assert_frame_equal(aligned, b.loc[template.index])
    missing = pd.to_datetime(audit["forecast_B"]["template_missing_times"])
    check(b.index.difference(template.index).equals(missing), "B template missing-hour audit mismatch")
    print(f"A: {len(err):,} scores, {best}, RMSE {rmse:.6f}, MAE {err.abs().mean():.6f}; "
          f"B: {len(b):,} full grid, {len(aligned):,} template.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "private_data" / "mirror")
    parser.add_argument("--out", type=Path, default=ROOT / "results_proxy")
    args = parser.parse_args()
    perturbation_check()
    print("Future-input perturbation passed for rain, daily discharge and hourly sensors.")
    verify_outputs(args.data, args.out)


if __name__ == "__main__":
    main()
