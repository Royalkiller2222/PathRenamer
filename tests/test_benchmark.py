"""A slice of the matching benchmark (benchmark/README.md), on saved answers:
a change that makes matching clearly worse fails here."""
import json
import os
import subprocess
import sys
from pathlib import Path

BENCHMARK = Path(__file__).resolve().parents[1] / "benchmark"
SLICE = """
import json, sys
sys.path.insert(0, sys.argv[1])
import run
cases = run.load("practice")
packs = sorted({c["pack"] for c in cases})[::6]
results = run.run([c for c in cases if c["pack"] in packs], run.Store())
print(json.dumps(run.totals(results)))
"""


def test_a_slice_of_the_benchmark():
    done = subprocess.run([sys.executable, "-c", SLICE, str(BENCHMARK)], capture_output=True, text=True,
                          encoding="utf-8", timeout=120, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert done.returncode == 0, done.stderr[-2000:]
    score = json.loads(done.stdout.splitlines()[-1])
    assert score["files"] > 50 and score["wrong_confident"] <= 1 and score["correct_pct"] >= 80, score


def test_the_two_sets_share_no_show():
    sets = [{json.loads(line)["pack"] for line in (BENCHMARK / "cases" / f"{name}.jsonl").read_text("utf-8").splitlines()}
            for name in ("practice", "heldout")]
    assert len(sets[0]) > 300 and not sets[0] & sets[1]
