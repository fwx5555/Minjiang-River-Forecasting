"""Compare daily forecasts on the exact group inputs, target dates and metrics."""
from pathlib import Path
import json

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent/"minjiang-original"


def routing_features(x):
    extra = {}
    for site in ["nanping","jianou","shaowu","sanming","shuikou_dam"]:
        q = x[f"q_{site}_lag0"]
        root_q = np.sqrt(q)
        for lag in [0,1,2,3]:
            value = x[f"q_{site}_lag{lag}"]
            extra[f"{site}_root{lag}"] = np.sqrt(value)
            extra[f"{site}_power{lag}"] = value**1.5
        for lag in [1,2]:
            change = q - x[f"q_{site}_lag{lag}"]
            extra[f"{site}_rising{lag}"] = change.clip(lower=0)
            extra[f"{site}_transport{lag}"] = root_q * change
    for basin in ["jianxi","futunxi","shaxi","ganliu"]:
        rain = x[f"rain_{basin}"]
        for lag in [0,1,2]:
            r = rain if lag == 0 else x[f"rain_{basin}_lag{lag}"]
            extra[f"{basin}_storm{lag}"] = r**1.5
            extra[f"{basin}_wet{lag}"] = r * np.sqrt(x[f"rain_{basin}_sum7_lag1"])
            extra[f"{basin}_state{lag}"] = r * np.sqrt(x.q_nanping_lag0)
    return pd.concat([x,pd.DataFrame(extra,index=x.index)],axis=1)


def evaluate(actual,pred):
    e = pred-actual
    peak = actual >= np.quantile(actual,0.95)
    return dict(n=len(actual),rmse=np.sqrt(np.mean(e**2)),mae=np.mean(abs(e)),
                peak_rmse=np.sqrt(np.mean(e[peak]**2)))


def run():
    d = pd.read_csv(SOURCE/"outputs/model_table_daily.csv",index_col="date",parse_dates=True)
    x = d.drop(columns="y")
    dates = x.index + pd.Timedelta(days=1)
    flows = pd.read_csv(SOURCE/"data/glofas_daily_discharge.csv",parse_dates=["date"])
    nanping = flows.loc[flows.station=="nanping"].set_index("date").river_discharge_m3s
    np.testing.assert_allclose(nanping.loc[dates],d.y)
    train,valid,test = dates.year<2020, (dates.year>=2020)&(dates.year<2022), dates.year>=2022
    out = ROOT/"daily_results"
    out.mkdir(exist_ok=True)
    summary,search = [],[]
    output = pd.DataFrame(index=dates[test].rename("target_date"))
    for name,features in [("group_ridge", x),("routing_ridge",routing_features(x))]:
        candidates = []
        for alpha in [0.1,1,10,100]:
            model = make_pipeline(StandardScaler(),Ridge(alpha=alpha))
            model.fit(features[train],d.y[train])
            val_pred = model.predict(features[valid]).clip(0)
            row = dict(model=name,alpha=alpha,**evaluate(d.y[valid],val_pred))
            search.append(row)
            candidates.append(row)
        best = min(candidates,key=lambda row:row["rmse"])
        model = make_pipeline(StandardScaler(),Ridge(alpha=best["alpha"])).fit(features[~test],d.y[~test])
        pred = model.predict(features[test]).clip(0)
        output[name] = pred
        summary.append(dict(model=name,alpha=best["alpha"],**evaluate(d.y[test],pred)))
    output.to_csv(out/"predictions.csv")
    pd.DataFrame(search).to_csv(out/"validation.csv",index=False)
    pd.DataFrame(summary).to_csv(out/"metrics.csv",index=False)
    print(json.dumps(summary,indent=2))


if __name__ == "__main__":
    with threadpool_limits(limits=2):
        run()
