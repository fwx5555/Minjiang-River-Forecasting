# 组员日尺度基线复现

## 来源和任务

原始快照保存在同级目录 `minjiang-original`。本次从 GitHub 按提交 `498ef586aee5baf18befe75013f7f6ec0815c72f` 下载完整归档，并按 Git tree 逐一比对了 29 个文件的 blob SHA。所有复跑均在副本中进行。[组员提交](https://github.com/2098322457-commits/machine_learning/commit/498ef586aee5baf18befe75013f7f6ec0815c72f)

组员作业以第 d 日结束时为假设起报时点，以 Open-Meteo 命名的小时气象序列和 GloFAS 命名的日流量序列预测 d+1 日南平日均流量。它保留了分区降水、上游流量和季节性等思路。原目录还包括 NASA POWER 日表，构建脚本未读取该表。比赛另以逐小时入库流量为标签，故两种任务分别评测。

从原始 CSV 重建得到 2014-01-31 至 2023-12-30 连续 3,621 个观察日、102 个特征和 1 列目标。重建表与组员发布表的行索引和列名次序一致，全表数值最大绝对差为 5.69×10⁻¹³ 以内。南平同日流量及次日标签逐行按真实日期与仓库原始日序列交叉校验通过。归档未记载数据历史发布时延，以下结论限于日终可获得当日汇总的回算假设。

## 原代码直接复跑

原脚本按**观察日**切为 2014–2019、2020–2021、2022–2023，样本数分别为 2,161、731、729。Ridge 用验证期选正则系数，随后在训练与验证合并集上重拟合。随机森林和梯度提升仅在最初训练期拟合。

| 模型 | 仓库 RMSE | 本次 RMSE | 本次 MAE |
| --- | ---: | ---: | ---: |
| 训练均值 | 1501.867 | 1501.867 | 947.987 |
| 持续性 | 283.466 | 283.466 | 129.799 |
| Ridge，α=0.1 | 119.026 | 119.026 | 66.707 |
| 随机森林 | 333.539 | 331.727 | 121.932 |
| 直方图梯度提升 | 285.123 | 296.698 | 102.416 |
| 等权集成 | 213.757 | 216.360 | 84.271 |

RMSE 和 MAE 的单位均为 m³/s。组员未锁定其运行环境，树模型和集成的差异来源未能唯一确定。各模型实测全指标见 `results/daily_proxy/original_rerun_metrics.csv`。

## 按目标日期公平比较

原观察日分割把次年 1 月 1 日的标签留在上一段。新脚本按目标日期划分，在同一份 730 天测试集上比较持续性与组员 Ridge，保留原有四个正则系数及按验证 RMSE 选择和重拟合的规则。训练为 2014-02-01 至 2019-12-31（2,160 天），验证为 2020-01-01 至 2021-12-31（731 天），测试为 2022-01-01 至 2023-12-31（730 天）。仅使用训练集拟合标准化器和候选模型，确定 α 后重新用训练、验证期拟合。选中 α=0.1，验证 RMSE 为 117.281。

| 模型 | 测试 RMSE | MAE | R² | 洪峰子集 RMSE |
| --- | ---: | ---: | ---: | ---: |
| 持续性 | 283.272 | 129.623 | 0.964 | 865.673 |
| Ridge，α=0.1 | 118.945 | 66.637 | 0.994 | 309.692 |

洪峰子集沿用原脚本定义，以测试期真实流量的 95% 分位数界定，仅用于测试后描述。完整指标在 `results/daily_proxy/target_date_metrics.csv`。年度样本覆盖和选中参数都可用以下命令复查。

## 本地复现（PowerShell）

在 `minjiang-forecast` 目录、安装项目依赖后运行。前两次 Python 调用在新建的临时副本内重建原表并训练所有原模型，末条执行目标日比较并校验日期标签。

```powershell
$py = (Resolve-Path .\.env312\Scripts\python.exe).Path
$stage = Join-Path $env:TEMP ("minjiang-daily-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $stage | Out-Null
Copy-Item -Path ..\minjiang-original\code, ..\minjiang-original\data -Destination $stage -Recurse
& $py (Join-Path $stage 'code/build_dataset.py')
& $py (Join-Path $stage 'code/train_models.py')
& $py .\daily_baseline.py --source $stage
```

本次环境为 Python 3.12.14、NumPy 2.2.6、pandas 2.2.3、scikit-learn 1.6.1、SciPy 1.18.1、Matplotlib 3.10.3。直接使用仓库随附建模表复算公平比较只需 `& $py .\daily_baseline.py`。
