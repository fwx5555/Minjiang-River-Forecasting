"""Check every Trenton demo prediction and recompute all reported test scores."""
import numpy as np
import pandas as pd

from extra_export import DATES, HERE, check_scores, load_snapshot


def read_csv(path):
    frame = pd.read_csv(path, index_col="date", parse_dates=["date"])
    if list(frame.columns) != ["1", "3", "observed"] or not frame.index.equals(DATES):
        raise ValueError(f"Incorrect model columns or daily calendar: {path}")
    if not np.isfinite(frame.to_numpy()).all():
        raise ValueError(f"Non-finite values in {path}")
    return frame


def main():
    expected = read_csv(HERE / "extra_reference.csv")
    actual = read_csv(HERE / "check" / "extra_evaluated.csv")
    flow, _ = load_snapshot()
    np.testing.assert_allclose(actual.observed, flow.loc[DATES], atol=1e-9, rtol=0)
    np.testing.assert_allclose(actual, expected, atol=1e-7, rtol=0)
    check_scores(actual, "test_2022_23")
    print("Trenton maximum absolute differences vs Python:", (actual - expected).abs().max().to_dict())


if __name__ == "__main__":
    main()
