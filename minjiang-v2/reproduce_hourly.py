"""Train/choose using pre-2020 labels, then backtest the frozen policies."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

from hourly_v2 import DEFAULT_DATA, DEFAULT_PROXY, ROOT


def run_all(data, proxy, extra, stations, out, phase):
    configs = []
    for delay, folder in [(0,"results"), (7,"results_delay7")]:
        for additional in ([False, True] if extra else [False]):
            output = out / (folder + ("_extra" if additional else ""))
            args = ["--data", str(data), "--proxy", str(proxy), "--delay-days", str(delay),
                    "--out", str(output)]
            if additional:
                args += ["--extra-flow", str(extra)]
            if stations:
                args += ["--stations", *map(str, stations)]
            configs.append((delay, output, args))
    if phase != "evaluate":
        for _, _, args in configs:
            subprocess.run([sys.executable,"-X","utf8",str(ROOT/"hourly_v2.py"),"validate",*args],check=True)
    decisions = {}
    for delay in (0, 7):
        options = {}
        for case, output, _ in configs:
            if case == delay:
                metrics = pd.read_csv(output / "validation.csv")
                best = json.loads((output / "selection.json").read_text(encoding="utf-8"))["winner"]
                options[output.name] = (float(metrics.set_index("model").at[best,"rmse"]),best)
        winner = min(options, key=options.get)
        decisions[str(delay)] = dict(directory=winner, model=options[winner][1],
                                     validation_rmse=options[winner][0])
    lock = out/"hourly_policy.json"
    if phase == "evaluate":
        if decisions != json.loads(lock.read_text(encoding="utf-8")):
            raise ValueError("Chosen configuration differs from pre-test selection")
    else:
        lock.write_text(json.dumps(decisions,indent=2),encoding="utf-8")
    if phase != "validate":
        for _, _, args in configs:
            subprocess.run([sys.executable,"-X","utf8",str(ROOT/"hourly_v2.py"),"evaluate",*args],check=True)
    print(json.dumps(decisions,indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,default=DEFAULT_DATA)
    parser.add_argument("--proxy",type=Path,default=DEFAULT_PROXY)
    parser.add_argument("--extra-flow",type=Path)
    parser.add_argument("--stations",type=Path,nargs="*",default=[])
    parser.add_argument("--out",type=Path,default=ROOT)
    parser.add_argument("--stage",choices=["all","validate","evaluate"],default="all")
    args = parser.parse_args()
    run_all(args.data,args.proxy,args.extra_flow,args.stations,args.out,args.stage)
