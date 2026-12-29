"""Compare per-run and per-task WASI compilation using the same deterministic repair."""
import json
from pathlib import Path
import statistics
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.ide import project_tests


def measure(reuse):
    with tempfile.TemporaryDirectory(prefix="aeris-compile-") as tmp:
        root=Path(tmp)
        shop=root/"billing"
        shop.mkdir()
        (shop/"invoice.py").write_text("def total(price, quantity)\n    return price + quantity\n")
        (shop/"test_total.py").write_text(
            "import pytest\nfrom invoice import total\n"
            "@pytest.mark.parametrize('p,q,want', [(3,2,6),(4,0,0),(1,5,5)])\n"
            "def test_total(p,q,want): assert total(p,q)==want\n")
        stop=lambda: None
        before=project_tests.snapshot(shop,stop)
        # Omit only the task-wide context in the comparison arm. Each run
        # still uses isolated(), which starts and tears down its own session.
        inspect=project_tests.inspect_project
        if not reuse:
            inspect=inspect.__wrapped__
        start=time.perf_counter()
        _,entry=inspect(root,shop,stop,repair=True,
                        produce=lambda *_:"def total(price, quantity): return price*quantity")
        elapsed=time.perf_counter()-start
        report=json.loads((entry.parents[1]/"verification.json").read_text())
        if (not report["syntax_repairs"] or len(report["attempts"])!=1
                or project_tests.passed(report["baseline"]) or report["readback_tests"]["ran"]!=3
                or not project_tests.passed(report["readback_tests"])
                or project_tests.snapshot(shop,stop)!=before):
            raise RuntimeError("Inconsistent repair results, timing discarded")
        return elapsed


if __name__=="__main__":
    samples={False:[],True:[]}
    for pair in range(3):
        for reuse in ((False,True) if pair%2==0 else (True,False)):
            elapsed=measure(reuse)
            samples[reuse].append(elapsed)
            print("Per task" if reuse else "Per run",f"{elapsed:.3f} s",flush=True)
    cold,warm=map(statistics.median,samples.values())
    print(f"Median {cold:.3f} s per-run compilation, {warm:.3f} s per-task compilation. "
          f"Elapsed time reduced by {1-warm/cold:.1%}.")
