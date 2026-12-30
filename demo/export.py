"""Fit the submitted models once, then export their parameters and dated design matrices."""
import gzip
from pathlib import Path
import struct
import sys

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CODE = ROOT / 'course'
DATA = HERE.parent / 'minjiang-original/data'
sys.path.insert(0, str(CODE))
from 数据 import load_nanping, prepare
from 运行 import MODELS, score
from 模型1.model import CycleLinear
from 模型2.model import design, load_flow
from 模型3.model import load_features, NumpyMLP
from 模型4.model import inputs, DAY

FIRST = pd.Timestamp('2022-01-01')
LAST = pd.Timestamp('2023-12-31')
DATES = pd.date_range(FIRST, LAST)


def pack(file, *arrays):
    for array in arrays:
        values = np.atleast_2d(np.asarray(array, dtype='<f8'))
        if not np.isfinite(values).all():
            raise ValueError('Nonfinite feature')
        file.write(struct.pack('<ii', *values.shape))
        file.write(values.tobytes())


def export_cycle(file, flow):
    model = CycleLinear(7, 7).fit(flow.loc[:FIRST-DAY])
    phases, _ = model.phases(DATES)
    pack(file, [model.mean, model.scale, model.bias, phases[0]], model.weights, model.cycle)


def export_tributary(file):
    flow = load_flow(DATA, LAST-DAY)
    x = design(flow)
    train = x.loc['2014-02-01':FIRST-DAY]
    cols = train.columns.drop(['previous', 'disagreement'])
    scaler = StandardScaler().fit(train[cols])
    fit = scaler.transform(train[cols])
    delta = (flow.nanping.loc[train.index]-train.previous).to_numpy()
    system = fit.T @ fit + 30 * np.eye(fit.shape[1])
    upstream = np.flatnonzero(cols.str.startswith('up_change_'))
    z = fit[:, upstream]
    system[np.ix_(upstream, upstream)] += 0.1 * (z.T @ (train.disagreement.to_numpy()[:, None]*z))
    coeff = np.linalg.solve(system, fit.T @ (delta-delta.mean()))
    pack(file, delta.mean(), coeff, scaler.transform(x.loc[DATES, cols]))
    return x.loc[DATES, ['up_change_jianou_0', 'up_change_shaowu_0', 'up_change_sanming_0',
                         'jianou_level', 'shaowu_level', 'sanming_level']]


def export_network(file):
    x, y = load_features(DATA, LAST)
    train = x.index < FIRST
    previous = x.q_nanping_lag0
    scale = np.sqrt(100 + previous)
    normal = StandardScaler().fit(x.loc[train])
    delta = ((y[train]-previous[train])/scale[train]).to_numpy()[:, None]
    scaler = StandardScaler().fit(delta)
    net = NumpyMLP(hidden=(24,)).fit(normal.transform(x.loc[train]), scaler.transform(delta)[:, 0])
    pack(file, normal.transform(x.loc[DATES]), net.weights[0].T, net.biases[0], net.weights[1].ravel(),
         [net.biases[1][0], scaler.mean_[0], scaler.scale_[0]])
    return x.loc[DATES, ['rain_basin', 'rain_basin_sum7', 'met_temperature', 'met_relative']]


def export_local(file):
    full, local, state, scale, q = inputs(DATA, LAST-DAY)
    target_dates = q.index + DAY
    y = q.shift(-1)
    train = full.notna().all(axis=1) & y.notna() & (target_dates >= '2014-02-01') & (target_dates < FIRST)
    query = DATES - DAY
    assert (target_dates[train] == pd.date_range('2014-02-01', FIRST-DAY)).all()
    weights = (scale[train] / scale[train].mean()).to_numpy() ** 1.5
    weights /= weights.mean()
    normal = StandardScaler().fit(full[train], sample_weight=weights)
    x_train = normal.transform(full[train])
    delta = ((y[train] - q[train]) / scale[train]).to_numpy()
    fit = Ridge(alpha=100.0, solver='cholesky').fit(x_train, delta, sample_weight=weights)
    residual = delta - fit.predict(x_train)
    s = StandardScaler().fit(state[train])
    l = StandardScaler().fit(local[train])
    factors = np.array([0.45 if key.endswith(('_rain', '_wet')) else 1 for key in state])
    pack(file, fit.intercept_, fit.coef_, normal.transform(full.loc[query]), scale.loc[query],
         s.transform(state[train]) * factors, s.transform(state.loc[query]) * factors,
         l.transform(local[train]), l.transform(local.loc[query]), residual,
         residual * scale[train].to_numpy())
    return np.expm1(state.loc[query, ['jianxi_rain']]).set_axis(DATES)


def main():
    prepare(DATA)
    flow = load_nanping(DATA)
    with gzip.open(HERE/'model.gz', 'wb', compresslevel=6) as file:
        # The chart and lag inputs access the prefix only. The final point is revealed separately.
        pack(file, flow.loc[FIRST - 14*DAY:LAST])
        export_cycle(file, flow)
        tributary = export_tributary(file)
        network = export_network(file)
        local = export_local(file)
        features = pd.concat([tributary, network, local], axis=1)
        assert features.index.equals(DATES)
        pack(file, features)
    reference = pd.DataFrame(index=DATES)
    for number, predict in MODELS.items():
        result = predict(DATA, FIRST, LAST)
        reference[number] = result
        print(number, score(flow.loc[DATES], result))
    reference['observed'] = flow.loc[DATES]
    reference.to_csv(HERE/'reference.csv', index_label='date', float_format='%.14f')
    print(reference.iloc[[0, 1, -1]].round(2))
    print(reference.loc[flow.loc[DATES].nlargest(5).index].round(2))
    print('Day of largest daily rise', flow.loc[DATES].diff().idxmax())
    print('Library', (HERE/'model.gz').stat().st_size)


if __name__ == '__main__':
    with threadpool_limits(limits=1):
        main()
