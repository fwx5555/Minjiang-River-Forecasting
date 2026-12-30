"""Rebuild the hourly experiments, independent checks, diagnostic figure and daily comparison."""
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def run(script, *arguments):
    subprocess.run([sys.executable, "-X", "utf8", script, *arguments], cwd=ROOT, check=True)


if __name__ == "__main__":
    for folder, options in [("results_proxy", []), ("results_delay7", ["--proxy-delay-days", "7"]),
                            ("results_calendar", ["--no-proxy"])]:
        run("forecast.py", "--out", folder, *options)
        run("verify.py", "--out", folder)
    run("plot_results.py")
    run("daily_baseline.py")
