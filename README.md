# 闽江流域次日流量预报

中国科学院大学（UCAS） · 2024 级 · 2026–2027 学年秋季学期（大三） · 机器学习导论

第 5 组课程项目及扩展实验。给定截至前一天的流量与气象记录，预测南平断面次日的 GloFAS 模拟日均流量。另在美国特拉华河特伦顿站重新训练和评估四个课程模型。

[四模型指南](course/四模型阅读指南.md) · [融合方案与预测区间](minjiang-v6/README.md) · [逐日预测](minjiang-v4/results/test_2022_23.csv)

## 哪个模型表现最好？

在南平 2022–2023 年 730 天的历史回测中，**AR 误差模型**的整体 RMSE 最低。**等权融合**的高流量日 RMSE 最低，适合重点关注洪峰的场景。各列单位均为 m³/s，越小越好。

| 模型与代码 | RMSE | MAE | 高流量日 RMSE |
|---|---:|---:|---:|
| [1 · CycleNet/Linear](course/模型1) | 198.58 | 91.54 | 565.57 |
| [2 · 支流涨落分歧惩罚岭回归](course/模型2) | 138.51 | 55.18 | 447.37 |
| [3 · NumPy 手写全连接网络](course/模型3) | 146.33 | 70.04 | 403.77 |
| [4 · 相似历史日局部回归](course/模型4) | 94.65 | 45.18 | 215.88 |
| [河道传播与历史误差校正 prior](minjiang-v4/prior.py) | 97.68 | 45.74 | 199.54 |
| [河道传播与自回归误差 ar](minjiang-v4/ar_model.py) | **90.39** | 42.48 | 229.98 |
| [等权融合](minjiang-v6/methods.py) | 91.45 | **42.46** | **192.90** |

融合公式为 **0.5 × prior + 0.5 × local**。其中 local 是课程模型 4。融合脚本里的 model-1 和 model-2 分别指 prior 和 local，与课程编号不同。独立 AR 分支在[冻结配置](minjiang-v4/results/frozen.json)中的权重为零。

权重依据 2019–2020 年数据选择。2021 年验证集上，融合 RMSE 为 88.69，AR 为 90.62。历史测试期已用于多轮比较，不能把事后最低误差当成未来盲测保证。数据见[课程指标](course/指标/南平.csv)和[扩展指标](minjiang-v4/results/metrics.csv)。

## 运行

在仓库根目录使用 Python 3.12 和独立虚拟环境。南平日均流量及特伦顿实验已附数据，无需先克隆小组仓库。

```bash
python -m pip install -r requirements.txt
python minjiang-v4/verify_data.py
python minjiang-v6/reproduce.py
python minjiang-v6/methods.py benchmark
cd course
python -m unittest discover -s tests
python 运行.py compare
python 补充实验.py
```

reproduce.py 默认使用已保存的配置核查预测与区间。完整重训可在仓库根目录执行 `python minjiang-v6/reproduce.py --retrain`，会重新生成实验结果。Windows 离线演示源码及资源见 [demo](demo)，在已激活 Python 环境的 PowerShell 中运行 `./demo/build.ps1`。

## 数据与扩展实验

- [南平及上游站点](minjiang-original/data)含 GloFAS 流量、NASA POWER、Open-Meteo 五类小时气象数据和站点表。来源为[小组数据快照](https://github.com/2098322457-commits/machine_learning/tree/498ef586aee5baf18befe75013f7f6ec0815c72f/data)。
- [USGS 01463500](data/usgs-01463500-2010-2023.csv) 含 2010–2023 年特伦顿站记录。[跨流域结果](course/指标/特拉华河.csv)使用当地数据重新训练。运行旧版 extra_basin.py 时可指定 `--cache data/usgs-01463500-2010-2023.csv`。
- [DCIC 逐时入库流量](minjiang-forecast/DATA.md)及[早期逐时实验](minjiang-v2)的目标与南平日均流量不同，成绩分开报告。
- [初始基线](minjiang-original/code) · [河道传播与误差反馈](minjiang-v3) · [固定权重与 AR](minjiang-v4) · [分组权重](minjiang-v5) · [扩展对照](minjiang-v6/results/classroom_models.csv)包含岭回归、SVR、提升树及浅层和深层网络。
- 历史版本保留原实验说明和运行条件。公开版不包含课程报告、展示稿或 DCIC 原始赛事数据。逐时实验需要按数据说明另行准备输入。课程项目由小组共同完成，第三方数据沿用原来源的使用条件。
