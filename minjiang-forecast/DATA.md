# 数据来源与逐时标签核查

本目录的小时级验证使用闽江赛题入库流量的参赛者公开副本。同一站点的两段标签覆盖 2014—2021 年。小组仓库中的 GloFAS 日流量、NASA POWER 和 Open-Meteo 气象记录另作课程基线或代理输入。两种目标的流量单位均为 m³/s，断面、时间尺度和可用信息不同。[赛事数据说明](https://www.dcic-china.com/competitions/10173/datasets) · [小组仓库](https://github.com/2098322457-commits/machine_learning)

## 来源与校验

本地文件位于 `private_data/mirror/`。下载时逐个核对了文件长度及 Git 对原始字节计算的 blob SHA-1。下表另列 SHA-256，便于复核本地副本。镜像固定在提交 `2e9409bc56b9a43d36e35dee0f6cf071d743865b`。[参赛者数据目录](https://github.com/ZongXR/DCIC2025-RiverWaterPrediction/tree/2e9409bc56b9a43d36e35dee0f6cf071d743865b/data)

| 相对路径 | 字节数 | SHA-256 |
|---|---:|---|
| A榜/train/A-入库流量（2014-2019）.csv | 6,370,867 | `70426dc60fb2448cf85601bdefb1ab4cc62d3d1cfabfa8cf20dfaba9a0d127a7` |
| B榜/B-入库流量（2020-2021）.csv | 2,112,089 | `a8f1208231b43ab73467addd30d3d3a95408fb13e6dab105c411a801fee8eece` |
| A榜/example_submission.csv | 1,085 | `c5ce4368e630652a24c8b96c716a99dc34397d82ae9df97e0f9fe7d9afc2a31e` |
| B榜/submit_example_B榜.csv | 402,783 | `f3431976c3e30ae786526666a0bff5da54efd78c77fa0f6de329bb2e8d75d8ba` |
| A榜/字段说明.txt | 183 | `c4b77cccf510cda68b94d0a6e577a0a770f3d6a94ce60be69322a973bd03feb6` |

官网公布 A 榜整包 37,111,240 字节，MD5 为 `B51EA73C7280EFEC1D040CD1E08F93B0`。B 榜整包 12,621,803 字节，MD5 为 `76475ff342e265bfa529debd1eac22e3`。本次取得了散文件，无法用整包 MD5 鉴定每个标签文件。B 榜提交样例另有官方单文件校验值，将镜像副本的 LF 换行在内存中恢复为 CRLF，即得 420,296 字节及 MD5 `3AB4EB9B064BB1982968A42DF78D3070`，与官网完全一致。[官网文件清单](https://www.dcic-china.com/competitions/10173/datasets)

## 字段与质量

两份标签表使用 UTF-8、逗号分隔、首行字段名。每行代表一个时间点，`NAME` 均为“入库流量”，`SENID` 均为 `1108174`。`TIME` 记录当地钟表时间，文件未附时区，精度到秒；本项目按文件小时索引对齐。`V` 是预测目标，`AVGV` 是均值，`MAXV/MAXT` 与 `MINV/MINT` 分别为最大、最小值及其发生时间。官方网页字段表把均值写成 `ARGV`，实际列名为 `AVGV`。表内还含 `S/AVGS/MAXS/MINS/SPAN`，随附字典未解释这些字段。训练特征不应读入目标时刻的统计值。[DataFountain 字段说明](https://www.datafountain.cn/competitions/1102/datasets)

| 标签文件 | 时间范围（首尾均含） | 有效数值行 | 缺失小时 | 重复时刻 | 负值 / 零 | 最小 / 最大 |
|---|---|---:|---:|---:|---:|---:|
| A 榜训练标签 | 2014-01-01 00 时至 2019-12-31 23 时 | 52,561 | 23 | 0 | 122 / 46 | −2,318.195 / 22,461.407 |
| B 榜发布的历史标签 | 2020-01-01 00 时至 2021-12-31 23 时 | 17,544 | 0 | 0 | 0 / 62 | 0 / 17,058.017 |

两表原文件均按时间升序。A 榜缺口集中在 2014-06-30 01—23 时；计算小时滞后需要使用连续小时索引。原值中的负数成因未获主办方说明。本地原文件保留全部数值；模型评估时应注明是否剔除或截断。2020—2021 年标签在 B 榜阶段才公开，可用于回顾 A 榜时期的预测效果。将同年真值用于特征需要另行说明起报时是否能观测它。

A 榜提交样例只展示 49 小时、`V` 均为 1。B 榜模板覆盖 2022—2023 年，含 17,512 个唯一时刻；`V` 均为示例常量 70。相比连续两年 17,520 小时，模板省去下列八个时间点。导出时按模板时间键逐行匹配。[模板文件](https://github.com/ZongXR/DCIC2025-RiverWaterPrediction/tree/2e9409bc56b9a43d36e35dee0f6cf071d743865b/data/B%E6%A6%9C)

```text
2022-11-18 09:00    2022-12-16 10:00    2023-05-26 03:00    2023-06-01 12:00
2023-07-25 01:00    2023-07-31 07:00    2023-08-04 06:00    2023-11-02 09:00
```

## 复核本地文件

在项目根目录的 PowerShell 执行，使用 Python 标准库即可查看实际列名、行数并复核 SHA-256。

```powershell
@'
import csv
import hashlib
from pathlib import Path

for path in sorted(Path("private_data/mirror").rglob("*")):
    if path.is_file():
        print(path, hashlib.sha256(path.read_bytes()).hexdigest())
    if path.suffix == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = csv.DictReader(stream)
            print(rows.fieldnames, sum(1 for row in rows))
'@ | python -X utf8 -
```

## 尚缺的官方文件

官网列有 2014—2019 年雨量水位训练集、2020—2021 年和 2022—2023 年测试输入，下载入口要求报名。用户提供的网盘分享成功验证，可列出 161,885,717 字节的 `2025dcic_data(1).zip`，但匿名下载未返回文件地址，压缩包内容未经核对。本次检索了本机课程、下载和网盘目录、参赛者 GitHub 仓库的当前树与历史版本、公开搜索结果，未取得上述站测文件。B 榜真值也未取得。正式小时站测输入齐备后，仍需用相同时间切分重新评估。[赛事数据页](https://www.dcic-china.com/competitions/10173/datasets)
