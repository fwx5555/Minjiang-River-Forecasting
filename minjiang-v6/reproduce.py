"""Verify the final Nanping coursework model and produce its next-day forecast."""
import argparse
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent
V4 = HERE.parent / "minjiang-v4"


def run(script, *arguments):
    print(f"Running {script.parent.name}/{script.name} {' '.join(arguments)}", flush=True)
    subprocess.run([sys.executable, str(script), *arguments], cwd=script.parent, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retrain", action="store_true", help="Rebuild daily models and selection artifacts before verifying")
    args = parser.parse_args()
    run(V4 / "verify_data.py")
    if args.retrain:
        run(V4 / "run.py", "all")
        run(HERE / "transfer.py", "validate")
        run(HERE / "weather.py")
        run(HERE / "trees.py")
        run(HERE / "compare.py", "all")
    run(V4 / "audit_split.py")
    run(HERE / "uncertainty.py")
    run(HERE / "audit.py")
    run(HERE / "uncertainty.py", "--next")


if __name__ == "__main__":
    main()
