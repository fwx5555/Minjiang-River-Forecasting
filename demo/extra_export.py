"""Build the offline Trenton resource from the same USGS snapshot as the report."""
import gzip
import io

import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from export import CODE, DATES, DAY, FIRST, HERE, LAST, export_cycle, pack
from 补充实验 import (DEFAULT_CACHE, REFERENCE_SHA256, features, forecast_fold,
                  parse_source, predict_fold)
from 运行 import PERIODS, score
from 模型3.model import NumpyMLP


HISTORY = 14
DISPLAY_DATES = pd.date_range(FIRST - HISTORY * DAY, LAST)
FEATURE_NAMES = [f"lag_{k}" for k in (1, 2, 3, 4, 5, 6, 7, 14, 28)] + [
    "mean_3", "mean_7", "mean_14", "mean_28", "season_sin", "season_cos"]
QUALIFIERS = {"": 0, "ESTIMATED": 1, "FORCEINTERPOLATION": 2}


def load_snapshot(path=DEFAULT_CACHE):
    # Read the cache only. Any change to the dated values or flags requires review.
    data = path.read_bytes()
    flow = parse_source(data)
    if flow.attrs["fingerprint"] != REFERENCE_SHA256:
        raise ValueError("The USGS snapshot no longer matches the submitted experiment.")
    raw = pd.read_csv(io.BytesIO(data), usecols=["time", "qualifier"],
                      parse_dates=["time"], keep_default_na=False).set_index("time")
    flags = raw.qualifier.map(QUALIFIERS).loc[DISPLAY_DATES]
    if flags.isna().any():
        raise ValueError("Unknown USGS qualifier")
    return flow, flags


def check_scores(frame, period):
    """Compare every model and metric to the submitted 8-decimal scores."""
    metrics = pd.read_csv(CODE / "指标" / "特拉华河.csv", index_col=["period", "model"])
    if not frame.index.equals(pd.date_range(*PERIODS[period])):
        raise ValueError(f"Incorrect evaluation calendar for {period}")
    for number in ("1", "3"):
        observed = score(frame["observed"], frame[number])
        expected = metrics.loc[(period, f"模型{number}")]
        for name, value in observed.items():
            np.testing.assert_allclose(value, expected[name], rtol=0, atol=5.1e-9,
                                       err_msg=f"{period} model {number} {name}")
        print(period, number, " ".join(f"{k}={v:.8f}" for k, v in observed.items()))


def reference_predictions(flow, x):
    # Evaluate with the actual coursework entry points, independently of serialization.
    frames = {}
    for period, (start, stop) in PERIODS.items():
        frame = pd.DataFrame({
            "1": forecast_fold(flow, 7, 7, start, stop),
            "3": predict_fold(x, flow.loc[x.index], start, stop, previous_column="lag_1"),
            "observed": flow.loc[start:stop],
        })
        check_scores(frame, period)
        frames[period] = frame
    return frames["test_2022_23"]


def check_features(flow, x):
    """Rebuild each displayed input from the 28 days preceding its forecast."""
    if list(x.columns) != FEATURE_NAMES:
        raise ValueError("USGS feature order changed. Update the C# feature labels.")
    # No observations from a target day are used, even in the rolling means.
    past = np.column_stack([flow.loc[DATES - k * DAY] for k in range(1, 29)])
    phase = 2 * np.pi * (DATES.dayofyear - 1) / 365.25
    expected = np.column_stack([
        past[:, :7], past[:, 13], past[:, 27],
        *(past[:, :k].mean(axis=1) for k in (3, 7, 14, 28)),
        np.sin(phase), np.cos(phase),
    ])
    np.testing.assert_allclose(x.loc[DATES], expected, rtol=0, atol=1e-9)


def export_network(file, flow, x):
    # Repeat 模型3.predict_fold to retain the fitted MLP weights for C# inference.
    # Fit both scalers on the pre-2022 prefix, including no 2022/23 targets.
    train = x.loc[x.index < FIRST]
    previous = train.lag_1
    delta = ((flow.loc[train.index] - previous) / np.sqrt(100 + previous)).to_numpy()[:, None]
    x_scaler = StandardScaler().fit(train)
    y_scaler = StandardScaler().fit(delta)
    model = NumpyMLP(hidden=(24,)).fit(x_scaler.transform(train), y_scaler.transform(delta)[:, 0])
    pack(file, x_scaler.transform(x.loc[DATES]), model.weights[0].T, model.biases[0],
         model.weights[1].ravel(), [model.biases[1][0], y_scaler.mean_[0], y_scaler.scale_[0]])


def main():
    flow, flags = load_snapshot()
    print("USGS-01463500", len(flow), "days, SHA-256", flow.attrs["fingerprint"])
    print("Test flags:", flags.loc[DATES].value_counts().sort_index().to_dict())
    x = features(flow)
    check_features(flow, x)
    reference = reference_predictions(flow, x)
    # These are packed in the same order as the main site's cycle and network.
    # The last two arrays are unscaled display features and label flags, respectively.
    payload = io.BytesIO()
    pack(payload, flow.loc[DISPLAY_DATES])
    export_cycle(payload, flow)
    export_network(payload, flow, x)
    pack(payload, x.loc[DATES], flags)
    (HERE / "extra.gz").write_bytes(gzip.compress(payload.getvalue(), compresslevel=6, mtime=0))
    reference.to_csv(HERE / "extra_reference.csv", index_label="date", float_format="%.14f")
    print(reference.loc[[FIRST, flow.loc[DATES].idxmax(), flow.diff().loc[DATES].idxmax(), LAST]].round(2))


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main()
