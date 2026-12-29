import json
from pathlib import Path

import pytest

from backend.ide.python_project import build_python, same, read_cases
from backend.ide.python_sandbox import run, validate, VerificationError, RUNTIME
from backend.live_skills import plan
from backend.presence import needs_confirmation

requires_runtime = pytest.mark.skipif(
    not (RUNTIME / "python.wasm").is_file(), reason="Run scripts/setup-python-wasi.py"
)


def ready():
    pass


@requires_runtime
def test_session_shares_only_runtime():
    from backend.ide import project_tests, python_sandbox as sandbox
    with sandbox.verification_session():
        session=sandbox._current.get()
        assert session.child is None
        first=project_tests.run_tests({
            "marker.py":b"value=23",
            "test_local.py":b"import marker, builtins\ndef test_first(): builtins.flag=marker.value",
        },ready)
        assert project_tests.passed(first)
        child=session.child
        with sandbox.verification_session():
            second=project_tests.run_tests({"test_local.py":b"""import builtins, sys, os
def test_clean():
    assert not hasattr(builtins,'flag')
    assert 'marker' not in sys.modules
    assert not os.path.exists('/project/marker.py')
"""},ready)
            assert project_tests.passed(second),second
            assert session.child is child and child.poll() is None
        assert run("def solve(x):return x+1",[5],ready)=={"results":[6]}
        assert session.child is child
    assert sandbox._current.get() is None and child.poll() is not None
    with sandbox.verification_session():
        assert sandbox._current.get() is not session and sandbox._current.get().child is None


@requires_runtime
def test_aborted_session_restarts_cleanly(monkeypatch):
    from backend.ide import python_sandbox as sandbox
    with sandbox.verification_session():
        session=sandbox._current.get()
        children=[]
        def remember():
            if session.child:
                children.append(session.child)
        with monkeypatch.context() as patch:
            patch.setattr(sandbox,"_TIMEOUT",0)
            with pytest.raises(VerificationError,match="timed out"):
                run("def solve(x):return x",["x"*7500],remember)
        assert children[-1].poll() is not None and session.child is None
        assert run("def solve(x):return x",[1],ready)=={"results":[1]}
        active=session.child
        def cancel():
            if len(children)>1:
                raise RuntimeError("cancel")
            remember()
        with pytest.raises(RuntimeError,match="cancel"):
            run("def solve(x):\n while True: pass",[1],cancel)
        assert active.poll() is not None and session.child is None


def test_plan():
    steps = plan("Please write a Python function to sort then reverse | tests: [[[1,2],[2,1]]]")
    assert len(steps) == 1 and steps[0].kind == "python_function"
    assert needs_confirmation(steps, "the local dashboard")
    assert not same([True], [1])
    assert same({"a": 3}, {"a": 3.0})


@pytest.mark.parametrize("raw", ["[]", "[1]", "[[1,2,3]]", "[[0,NaN]]", "bad"])
def test_invalid_expected(raw):
    with pytest.raises(VerificationError):
        read_cases(raw)


@pytest.mark.parametrize(
    "source",
    [
        "import os\ndef solve(x):return os.environ",
        "def solve(x):return open(x)",
        "def solve(x):return x.__class__",
        "def solve(x):return eval(x)",
        "import socket\ndef solve(x):return x",
    ],
)
def test_blocked(source):
    with pytest.raises(ValueError):
        validate(source)


@requires_runtime
def test_retry(tmp_path):
    candidates = iter(["def solve(x):return False", "def solve(x):return sum(x)"])
    result = build_python(tmp_path, "sum | tests: [[[],0],[[1,2],3]]", ready, lambda *_: next(candidates))
    assert "attempt 2" in result
    folder = Path(result.splitlines()[-1]).parent
    assert json.loads((folder / "verification.json").read_text())["results"] == [0, 3]


@requires_runtime
def test_failure(tmp_path):
    with pytest.raises(VerificationError, match="Three attempts"):
        build_python(tmp_path, "sum | tests: [[[],0]]", ready, lambda *_: "def solve(x):return open(x)")
    assert not list(tmp_path.iterdir())


@requires_runtime
def test_guest():
    assert "error" in run("def solve(x):\n while True: pass", [1], ready)
    assert "ZeroDivisionError" in run("def solve(x):return 1/x", [0], ready)["error"]
    assert run("def solve(x):return x", ["தமிழ்", "');raise Exception()#"], ready)["results"] == [
        "தமிழ்",
        "');raise Exception()#",
    ]


@requires_runtime
def test_cancel():
    calls = iter([False, False, True])

    def stop():
        if next(calls):
            raise RuntimeError("cancel")

    with pytest.raises(RuntimeError, match="cancel"):
        run("def solve(x):return x", [1], stop)


@requires_runtime
def test_model_examples(tmp_path):
    def generate(task, system, key):
        if key == "cases":
            return "[[1,2],[2,4],[0,0]]"
        return "def solve(value):return value*2"

    result = build_python(tmp_path, "double an integer", ready, generate)
    assert "3 AI-proposed tests" in result
    assert json.loads(Path(result.splitlines()[-1]).with_name("verification.json").read_text())[
        "results"
    ] == [2, 4, 0]


@requires_runtime
def test_repair_copy_and_passing_input(tmp_path):
    from backend.ide.python_project import build_artifact

    original=tmp_path/"existing"
    original.mkdir()
    src=original/"solution.py"
    src.write_text("def solve(value): return value+value\n")
    cases=original/"cases.json"
    cases.write_text("[[3,9],[0,0],[-4,16]]")
    def repair(task,system,key):
        assert "expected 9, got 6" in system and "value+value" in system
        return "def solve(value): return value*value"

    result,file=build_artifact(tmp_path,"square an integer",ready,repair,repair=original)
    assert file.parent!=original and "separate copy" in result
    assert "value+value" in src.read_text()
    assert "+def solve" in file.with_name("changes.diff").read_text()
    report=json.loads(file.with_name("verification.json").read_text())
    assert report["original_result"]["results"]==[6,0,-8]
    assert report["results"]==[9,0,16]
    result,entry=build_artifact(tmp_path,"square an integer",ready,lambda *_:pytest.fail(),repair=file.parent)
    assert entry is None and "already pass" in result


@requires_runtime
def test_repair_stale_and_invalid(tmp_path):
    from backend.ide.python_project import build_artifact

    original=tmp_path/"test"
    original.mkdir()
    cases=original/"cases.json"
    cases.write_text("[[1,2]]")
    source=original/"solution.py"
    source.write_text("def solve(x): return open(x)")
    with pytest.raises(VerificationError,match="unsupported"):
        build_artifact(tmp_path,"test",ready,lambda *_:pytest.fail(),repair=original)
    source.write_text("def solve(x): return x")
    def change(*_):
        cases.write_text("[[1,3]]")
        return "def solve(x):return x+1"
    with pytest.raises(VerificationError,match="changed"):
        build_artifact(tmp_path,"add one",ready,change,repair=original)
    assert list(tmp_path.iterdir())==[original]

