"""Read optional upstream observations from the competition's long-format CSVs."""

from pathlib import Path

import numpy as np
import pandas as pd


def _read_sensor_table(path):
    """Read only the station identity, timestamp and observation, preserving sensor IDs."""
    if "入库流量" in path.stem:
        raise ValueError(f"{path.name} contains inflow labels; supply rain/level CSVs")
    wanted = {"NAME", "SENID", "TIME", "V"}
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            table = pd.read_csv(
                path, encoding=encoding, dtype="string",
                usecols=lambda name: name.strip().upper() in wanted,
            )
            break
        except UnicodeDecodeError:
            if encoding == "gb18030":
                raise
    table.columns = table.columns.str.strip().str.upper()
    required = {"SENID", "TIME", "V"}
    if not required.issubset(table.columns):
        missing = ", ".join(sorted(required.difference(table.columns)))
        raise ValueError(f"{path.name} lacks required sensor column(s): {missing}")
    if "NAME" in table and table["NAME"].str.contains("入库流量", na=False).any():
        raise ValueError(f"{path.name} contains inflow labels in NAME")
    table["SENID"] = table["SENID"].str.strip()
    if table["SENID"].fillna("").eq("").any():
        raise ValueError(f"{path.name} has empty sensor IDs")
    if table["SENID"].eq("1108174").any():
        raise ValueError(f"{path.name} contains the verified inflow target sensor 1108174")
    times = pd.to_datetime(table["TIME"], format="mixed", errors="raise")
    if times.isna().any() or times.dt.tz is not None:
        raise ValueError(f"{path.name} requires nonempty local timestamps without UTC offsets")
    values = pd.to_numeric(table["V"], errors="coerce").astype(float)
    data = pd.DataFrame({"sensor": table["SENID"], "time": times, "value": values})
    return data[np.isfinite(values)]


def load_hourly_covariates(paths, index, *, delay_hours=1):
    """Return one V column per SENID on the requested hourly origin grid.

    Supply only observation files and use the same local time convention as the
    target. A value becomes usable at ceil(timestamp + delay_hours) and is used
    only for that hour. For subhourly records the last measurement wins.
    Missing data remain NaN. delay_hours is a declared availability assumption.
    """
    if isinstance(paths, (str, Path)):
        paths = [paths]
    paths = list(paths)
    if not paths:
        raise ValueError("supply at least one upstream observation CSV")
    if not isinstance(delay_hours, int) or delay_hours < 0:
        raise ValueError("delay_hours must be a nonnegative integer")
    index = pd.DatetimeIndex(index)
    if index.tz is not None or index.empty or not index.equals(
        pd.date_range(index.min().floor("h"), index.max(), freq="h")
    ):
        raise ValueError("index must be a nonempty, sorted, complete local hourly grid")
    data = pd.concat([_read_sensor_table(Path(p)) for p in paths], ignore_index=True)
    keys = ["sensor", "time"]
    data = data.drop_duplicates(keys + ["value"])
    if data.duplicated(keys).any():
        raise ValueError("conflicting V values for the same sensor and observation time")
    data["hour"] = (data["time"] + pd.Timedelta(hours=delay_hours)).dt.ceil("h")
    data = data[data["hour"].between(index[0], index[-1])]
    if data.empty:
        raise ValueError("no finite observations overlap the requested hourly grid")
    last = data.sort_values("time").drop_duplicates(["hour", "sensor"], keep="last")
    wide = last.pivot(index="hour", columns="sensor", values="value").reindex(index)
    wide.columns = ["obs_" + sensor for sensor in wide.columns]
    return wide.astype("float32")
