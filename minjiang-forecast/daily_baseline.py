"""Re-evaluate the team's daily proxy baselines on identical target-date splits."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def scores(actual, forecast):
    actual = np.asarray(actual, dtype=float)
    forecast = np.clip(forecast, 0, None)
    errors = forecast - actual
    peak = actual >= np.quantile(actual, 0.95)
    return {
        "RMSE": np.sqrt(np.mean(errors**2)),
        "MAE": np.mean(np.abs(errors)),
        "R2": 1 - np.sum(errors**2) / np.sum((actual - actual.mean())**2),
        "SMAPE": np.mean(200 * np.abs(errors) / (np.abs(actual) + forecast + 1e-6)),
        "peak_RMSE": np.sqrt(np.mean(errors[peak]**2)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    root = Path(__file__).resolve().parent
    parser.add_argument("--source", type=Path, default=root.parent / "minjiang-original")
    parser.add_argument("--output", type=Path, default=root / "results" / "daily_proxy")
    args = parser.parse_args()
    table = pd.read_csv(args.source / "outputs/model_table_daily.csv", parse_dates=["date"])
    table = table.set_index("date").sort_index()
    if table.index.has_duplicates:
        raise ValueError("Duplicate forecast dates")
    target_day = table.index + pd.Timedelta(days=1)
    discharge = pd.read_csv(args.source / "data/glofas_daily_discharge.csv", parse_dates=["date"])
    nanping = discharge.loc[discharge.station == "nanping"].set_index("date").river_discharge_m3s
    np.testing.assert_allclose(table.y, nanping.loc[target_day])
    np.testing.assert_allclose(table.q_nanping_lag0, nanping.loc[table.index])

    train = table.loc[target_day.year.isin(range(2014, 2020))]
    valid = table.loc[target_day.year.isin(range(2020, 2022))]
    test = table.loc[target_day.year.isin(range(2022, 2024))]
    features = table.columns.drop("y")
    # Match the original regularization grid and nonnegative clipping rule.
    validation_rmse = {}
    for alpha in (0.1, 1.0, 10.0, 100.0):
        model = make_pipeline(StandardScaler(), Ridge(alpha=alpha))
        model.fit(train[features], train.y)
        validation_rmse[alpha] = scores(valid.y, model.predict(valid[features]))["RMSE"]
    alpha = min(validation_rmse, key=validation_rmse.get)
    refit = pd.concat([train, valid])
    ridge = make_pipeline(StandardScaler(), Ridge(alpha=alpha)).fit(refit[features], refit.y)
    results = {
        "Persistence": scores(test.y, test.q_nanping_lag0),
        f"Ridge(alpha={alpha:g})": scores(test.y, ridge.predict(test[features])),
    }
    args.output.mkdir(parents=True, exist_ok=True)
    for label, frame in (("train", train), ("validation", valid), ("test", test)):
        dates = frame.index + pd.Timedelta(days=1)
        print(f"{label}: {len(frame)} target dates, {dates.min():%Y-%m-%d} to {dates.max():%Y-%m-%d}")
    print(f"Validation RMSE by alpha: {validation_rmse}")
    summary = pd.DataFrame.from_dict(results, orient="index").rename_axis("model").round(3)
    summary.to_csv(args.output / "target_date_metrics.csv")
    print(summary.to_string())


if __name__ == "__main__":
    main()
