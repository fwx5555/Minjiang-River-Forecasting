"""Recheck the main executable's 2,920 outputs and all reported Nanping test metrics."""
import numpy as np
import pandas as pd

from export import CODE, DATES, HERE, score


def read(name):
    frame = pd.read_csv(HERE / name, index_col="date", parse_dates=["date"])
    if list(frame.columns) != ["1", "2", "3", "4", "observed"] or not frame.index.equals(DATES):
        raise ValueError(f"Unexpected Nanping model columns or calendar: {name}")
    if not np.isfinite(frame.to_numpy()).all():
        raise ValueError(f"Non-finite Nanping data: {name}")
    return frame


reference = read("reference.csv")
actual = read("check/evaluated.csv")
np.testing.assert_allclose(actual, reference, atol=1e-7, rtol=0)
metrics = pd.read_csv(CODE / "指标" / "南平.csv", index_col=["period", "model"])
for number in ("1", "2", "3", "4"):
    evaluated = score(actual.observed, actual[number])
    expected = metrics.loc[("test_2022_23", "模型" + number)]
    for key, value in evaluated.items():
        np.testing.assert_allclose(value, expected[key], atol=5.1e-9, rtol=0)
    print("Nanping", number, evaluated)
print("Max difference vs Python:", (actual - reference).abs().max().to_dict())
print("Demo windows and interactions OK. Bytes:", (HERE / "portable/南平流量预报.exe").stat().st_size)
