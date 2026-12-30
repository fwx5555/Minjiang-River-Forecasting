"""Compare the downloaded Open-Meteo table with all group discharge series."""
import argparse
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--group", type=Path, default=ROOT.parent/"minjiang-original/data/glofas_daily_discharge.csv")
    args = parser.parse_args()
    downloaded = pd.read_csv(args.csv, parse_dates=["time"])
    group = pd.read_csv(args.group, parse_dates=["date"])
    sites = downloaded.pivot(index="time", columns="location_id", values="river_discharge")
    named = group.pivot(index="date", columns="station", values="river_discharge_m3s")
    common = sites.index.intersection(named.index)
    pairs = []
    for site, s in sites.loc[common].items():
        for station, q in named.loc[common].items():
            delta = s - q
            pairs.append(dict(location_id=site, station=station, dates=len(common),
                              paired=int(delta.count()), exact_days=int(delta.eq(0).sum()),
                              mae=delta.abs().mean(), rmse=np.sqrt(delta.pow(2).mean())))
    out = ROOT/"audit"
    out.mkdir(exist_ok=True)
    df = pd.DataFrame(pairs)
    df.to_csv(out/"station_pairs.csv", index=False)
    print("input SHA256", hashlib.sha256(args.csv.read_bytes()).hexdigest())
    print("input", downloaded.shape, downloaded.columns.tolist(), sites.index.min(), sites.index.max())
    print("group", group.shape, group.columns.tolist(), named.index.min(), named.index.max())
    print("best numeric matches (these do not establish station identity)")
    print(df.nsmallest(5,"rmse").to_string(index=False))
    print("maximum exact day count", df.exact_days.max())


if __name__ == "__main__":
    main()
