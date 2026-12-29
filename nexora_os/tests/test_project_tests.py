import ast
import json
import sys
from pathlib import Path

import pytest
from backend import live_projects, live_skills, live_workbench, presence
from backend.ide import project_tests as project
from backend.ide.python_sandbox import RUNTIME, VerificationError

runtime=pytest.mark.skipif(not (RUNTIME/"python.wasm").is_file(),reason="WASI Python runtime missing")


def stop():
    pass


@pytest.mark.parametrize("text,kind",[
    ("Run tests in my Python project","python_project_test"),
    ("Test my Python repository","python_project_test"),
    ("Debug my Python project","python_project_repair"),
    ("Debug this Python application.","python_project_repair"),
    ("Run my project and fix the errors.","auto_project_repair"),
    ("Run my Python project and fix the errors","python_project_repair"),
    ("Open VS Code and fix my Python repository","editor_project"),
])
def test_scope(text,kind):
    steps=live_skills.plan(text)
    assert len(steps)==1 and steps[0].kind==kind
    assert presence.needs_confirmation(steps,"the local dashboard")
    with pytest.raises(presence.HTTPException) as exc:
        presence.routes(remote=True).routes[0].endpoint(presence.Conversation(text=text))
    assert exc.value.status_code==403


@pytest.fixture
def shop(tmp_path):
    folder=tmp_path/"shop"
    (folder/"src").mkdir(parents=True)
    (folder/"tests").mkdir()
    (folder/"src/bill.py").write_text("def total(price, quantity):\n    return price + quantity\n")
    (folder/"src/cart.py").write_text("from bill import total\ndef subtotal(pair):return total(*pair)\n")
    (folder/"tests/test_cart.py").write_text(
        "from cart import subtotal\nimport unittest\n"
        "class TestCart(unittest.TestCase):\n"
        "    def test_bulk(self):self.assertEqual(subtotal((20,3)),60)\n"
        "def test_two():assert subtotal((2,2))==4\n")
    (folder/".env").write_text("unrelated")
    (folder/"credentials.py").write_text("ignored")
    return folder


@runtime
def test_repair_preserves_tests(shop,tmp_path):
    original=project.snapshot(shop,stop)
    def generate(task,system,key):
        assert "def total(" in system and "test_bulk" in system and "23 != 60" in system
        return "def total(price, quantity):\n    return price * quantity"
    message,file=project.inspect_project(tmp_path,shop,stop,repair=True,produce=generate)
    assert "2 discovered tests passed" in message
    assert file.name=="bill.py" and "price * quantity" in file.read_text()
    assert project.snapshot(shop,stop)==original
    out=file.parents[2]
    assert (out/"source/tests/test_cart.py").read_bytes()==original["tests/test_cart.py"]
    assert not (out/"source/.env").exists() and not (out/"source/credentials.py").exists()
    report=json.loads((out/"verification.json").read_text())
    assert project.passed(report["readback_tests"])
    assert "repaired total()" in message
    assert report["changed"]==["src/bill.py"]
    assert report["baseline"]["tests"][0]["status"]=="fail" and report["passed"]
    assert "+    return price * quantity" in (out/"changes.diff").read_text()


@runtime
def test_parameterized_repair(shop,tmp_path):
    test=shop/"tests/test_cart.py"
    test.write_text("""import pytest
from cart import subtotal
@pytest.mark.parametrize('item, expected', [((2,2),4), ((5,3),15), ((7,0),0)])
def test_subtotal(item,expected):
    assert subtotal(item)==expected
""")
    original=project.snapshot(shop,stop)
    def generate(task,system,key):
        assert "test_subtotal[1]" in system and "@pytest.mark.parametrize" in system
        assert "((5,3),15)" in system and "def total(" in system
        return "def total(price, quantity): return price * quantity"
    message,file=project.inspect_project(tmp_path,shop,stop,repair=True,produce=generate)
    assert "3 discovered tests passed" in message and "limited pytest adapter" in message
    assert project.snapshot(shop,stop)==original
    review=file.parents[2]
    assert (review/"source/tests/test_cart.py").read_bytes()==test.read_bytes()
    report=json.loads((review/"verification.json").read_text())
    assert [r["status"] for r in report["baseline"]["tests"]]==["pass","fail","fail"]
    assert report["baseline"]["discovered"]==report["readback_tests"]["discovered"]
    assert project.passed(report["readback_tests"])


@runtime
def test_setup_is_never_silently_ignored():
    test=b"def test_one(): assert True"
    with pytest.raises(VerificationError,match="conftest"):
        project.run_tests({"tests/conftest.py":b"import pytest", "tests/test_one.py":test},stop)
    with pytest.raises(VerificationError,match="full pytest runner"):
        project.run_tests({"test_one.py":b"def setup_function(): raise ValueError\n"+test},stop)


@runtime
def test_stacked_cases_and_exceptions():
    report=project.run_tests({"test_grid.py":b"""from pytest import raises, mark
@mark.parametrize("item",[(2,3),(4,5)])
@mark.parametrize("scale",range(3))
def test_scale(item,scale):
    assert sum(item)*scale == sum(x*scale for x in item)
def test_expected():
    with raises((TypeError,ValueError), match="invalid") as caught:
        int("no")
    assert caught.type is ValueError and "invalid" in str(caught.value)
def test_missing():
    with raises(ValueError): int("1")
def test_mismatch():
    with raises(ValueError,match="unrelated"): int("no")
def test_wrong_type():
    with raises(TypeError): int("no")
"""},stop)
    assert report["ran"]==10 and not project.passed(report)
    outcomes={r["test"].split("::")[1]:r["status"] for r in report["tests"]}
    assert all(outcomes[f"test_scale[{i}]"]=="pass" for i in range(6))
    assert outcomes["test_expected"]=="pass"
    assert outcomes["test_missing"]==outcomes["test_mismatch"]=="fail"
    assert outcomes["test_wrong_type"]=="error"


@runtime
@pytest.mark.parametrize("decorator,reason",[
    ("@pytest.mark.parametrize('x', [])","1 to 100"),
    ("@pytest.mark.parametrize('x', range(101))","1 to 100"),
    ("@pytest.mark.parametrize('x,y', [(1,)])","Parameter count"),
    ("@pytest.mark.parametrize('other', [2])","Fixtures"),
    ("@pytest.mark.skip","AttributeError"),
])
def test_invalid_cases_fail_discovery(decorator,reason):
    code=f"import pytest\n{decorator}\ndef test_input(x): pass"
    with pytest.raises(VerificationError,match=reason):
        project.run_tests({"test_cart.py":code.encode()},stop)


@runtime
def test_isolation_and_output_limits(monkeypatch):
    monkeypatch.setenv("AERIS_TEST_SENTINEL","must stay on host")
    data=b"""import os
def test_permissions():
    assert 'AERIS_TEST_SENTINEL' not in os.environ
    for path in ('/project/newfile', '/project/test_access.py', '/usr/local/lib/example'):
        try:
            with open(path,'w') as out:
                out.write('text')
        except OSError:
            continue
        raise AssertionError("unexpected write")
    print('hello'*10000)
"""
    report=project.run_tests({"test_access.py":data},stop)
    assert project.passed(report),report


@runtime
def test_skip_does_not_pass(tmp_path):
    report=project.run_tests({"test_skip.py":b"import unittest\nclass T(unittest.TestCase):\n @unittest.skip('todo')\n def test_x(self):pass"},stop)
    assert not project.passed(report)


@runtime
def test_unsupported_dependency():
    with pytest.raises(VerificationError,match="ModuleNotFoundError"):
        project.run_tests({"test_mod.py":b"import unavailable_library\ndef test_x(): pass"},stop)


@runtime
def test_regression_never_published(tmp_path,shop):
    def generate(*_):
        return "def total(price, quantity): return 60"
    with pytest.raises(VerificationError,match="No changes published"):
        project.inspect_project(tmp_path,shop,stop,repair=True,produce=generate)
    out,=tmp_path.glob("python-review-*")
    report=json.loads((out/"verification.json").read_text())
    assert not report["passed"] and not report["changed"] and not (out/"source").exists()


def test_deny_and_cancel(monkeypatch, tmp_path):
    monkeypatch.setattr(live_projects,"ROOT",tmp_path/"output")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"confirm",lambda *_:False)
    monkeypatch.setattr(live_workbench,"picker",lambda *_:pytest.fail("No file access before approval"))
    steps=live_skills.plan("Test my Python project")
    assert "declined" in presence.perform(steps,"the local dashboard")
    monkeypatch.setattr(presence,"confirm",lambda *_:True)
    monkeypatch.setattr(live_workbench,"picker",lambda *_:None)
    assert "cancelled" in presence.perform(steps,"the local dashboard")


def test_changed_source(monkeypatch,shop,tmp_path):
    def run(*_):
        (shop/"src/cart.py").write_text("# updated")
        return {"discovered":["case"],"ran":1,"tests":[{"test":"case","status":"pass"}]}
    monkeypatch.setattr(project,"run_tests",run)
    with pytest.raises(VerificationError,match="changed"):
        project.inspect_project(tmp_path,shop,stop)
    assert not list(tmp_path.glob("python-review-*"))


@pytest.mark.parametrize("code",[
    "def f(x):return open(x)",
    "def f(x):\n    import os\n    return 10",
    "def g(x):return 1",
    "def f(x,y):return 1",
    "def f(x):return 1\nprint(1)",
])
def test_restricted_edits(code):
    original=b"def f(x):return x"
    with pytest.raises(ValueError):
        project.replace_function(original,ast.parse(original).body[0],code)



@runtime
@pytest.mark.skipif(sys.platform!="win32",reason="Windows project picker")
def test_dashboard_runs_tests(monkeypatch,shop,tmp_path):
    root=tmp_path/"projects"
    monkeypatch.setattr(live_projects,"ROOT",root)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"test.sqlite")
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(presence,"confirm",lambda *_:True)
    monkeypatch.setattr(live_workbench,"picker",lambda *_:shop)
    def ask():
        return presence.routes().routes[0].endpoint(presence.Conversation(text="Test my Python project"))
    failed=ask()
    assert "did not all pass" in failed["reply"]
    assert failed["silent"] and "still fail" in failed["spoken_summary"]
    (shop/"src/bill.py").write_text("def total(price, quantity):return price * quantity")
    passed=ask()
    assert passed["silent"] and "2 discovered tests passed" in passed["reply"]
    report=json.loads((Path(passed["reply"].splitlines()[-1])/"verification.json").read_text())
    assert report["passed"] and not report["changed"]



@runtime
def test_recover_import_syntax_without_changing_tests(shop, tmp_path):
    original = b"\xef\xbb\xbfdef total(price, quantity)  # invoice\r\n    if quantity > 0\r\n        return price * quantity\r\n"
    (shop / "src/bill.py").write_bytes(original)
    with pytest.raises(project.ImportSyntaxError):
        project.inspect_project(tmp_path, shop, stop)
    msg, entry = project.inspect_project(tmp_path, shop, stop, repair=True,
                                         produce=lambda *_: pytest.fail("No AI needed"))
    assert entry.read_bytes() == original.replace(b")  #", b"):  #").replace(b"> 0", b"> 0:")
    assert (shop / "src/bill.py").read_bytes() == original
    report = json.loads((Path(msg.splitlines()[-1]) / "verification.json").read_text())
    assert report["passed"] and len(report["syntax_repairs"]) == 2
    assert report["changed"] == ["src/bill.py"]


@runtime
def test_refuses_to_repair_broken_test(shop, tmp_path):
    test = shop / "tests/test_cart.py"
    test.write_text("def test_broken()\n    assert False\n")
    with pytest.raises(project.ImportSyntaxError):
        project.inspect_project(tmp_path, shop, stop, repair=True)
    assert not list(tmp_path.glob("python-review-*"))


@runtime
def test_coordinated_repair_across_modules(shop, tmp_path):
    (shop / "src/cart.py").write_text("from bill import total\ndef subtotal(pair):return total(*pair) + 1\n")
    original = project.snapshot(shop, stop)
    def generate(task, system, key):
        if "def total(" in system:
            return "def total(price, quantity): return price * quantity"
        assert "def subtotal(" in system and "previous edit" in system
        return "def subtotal(pair): return total(*pair)"
    msg, entry = project.inspect_project(tmp_path, shop, stop, repair=True, produce=generate)
    report = json.loads((Path(msg.splitlines()[-1]) / "verification.json").read_text())
    assert report["changed"] == ["src/bill.py", "src/cart.py"]
    first, second = report["attempts"]
    assert first["provisional"] and second["paired_with"] == 0
    assert len(second["improved"]) == 2 and report["passed"]
    assert project.snapshot(shop, stop) == original
    assert entry and project.passed(project.run_tests(project.snapshot(entry.parents[1], stop), stop))


def test_flaky_copy_does_not_publish(shop, tmp_path, monkeypatch):
    original = project.snapshot(shop, stop)
    files = dict(original)
    files["src/bill.py"] = b"def total(price, quantity): return price*quantity"
    failure = {"discovered":["test"], "ran":1, "tests":[{"test":"test", "status":"fail"}]}
    monkeypatch.setattr(project, "run_tests", lambda *_: failure)
    with pytest.raises(VerificationError, match="fresh test run"):
        project.publish(tmp_path, shop, original, files, {"baseline":failure}, stop)
    assert not list(tmp_path.glob("python-review-*"))
    assert project.snapshot(shop, stop) == original


@pytest.mark.parametrize("expr,expected",[
    ("(price * quantity]","(price * quantity)"),
    ("[price * quantity)[0]","[price * quantity][0]"),
    ("{'n': price * quantity]['n']","{'n': price * quantity}['n']"),
    ("(price * quantity))","(price * quantity)"),
    ("(price * quantity","(price * quantity)")])
def test_delimiter_tokens(expr,expected):
    def code(value):
        return ("\ufeffdef total(price, quantity):\r\n    return "+value+"  # ] end\r\n").encode()
    result,edit=project.fix_delimiter({"bill.py":code(expr)},{"file":"bill.py","line":2})
    assert result["bill.py"]==code(expected) and edit


@pytest.mark.parametrize("filename,source",[
    ("tests/bill.py","return (price * quantity]"),
    ("test_bill.py","return (price * quantity]"),
    ("bill.py","return '((('"),
    ("bill.py","return ("),
    ("bill.py","return (price *\n        quantity"),
    ("bill.py","return (price\n    + quantity"),
    ("bill.py","return (price * quantity] +"),
    ("bill.py","return price * quantity)"),
    ("bill.py","return (price * quantity,")])
def test_no_ambiguous_delimiter_edit(filename,source):
    assert not project.fix_delimiter({filename:("def total(price, quantity):\n    "+source).encode()},
                                     {"file":filename,"line":2})


@runtime
def test_verified_delimiter_chain(shop,tmp_path):
    original=b"\xef\xbb\xbfdef total(price, quantity)\r\n    return (price * quantity]  # ]\r\n"
    (shop/"src/bill.py").write_bytes(original)
    (shop/"src/cart.py").write_text("from bill import total\ndef subtotal(pair):return total(*pair))\n")
    before=project.snapshot(shop,stop)
    message,entry=project.inspect_project(tmp_path,shop,stop,repair=True,
                                         produce=lambda *_:pytest.fail("No model needed"))
    out=Path(message.splitlines()[-1])
    report=json.loads((out/"verification.json").read_text("utf8"))
    assert project.snapshot(shop,stop)==before
    assert report["changed"]==["src/bill.py","src/cart.py"]
    assert report["passed"] and project.passed(report["readback_tests"])
    assert "restored a missing colon" in message and "replaced mismatched ] with )" in message
    assert "removed duplicate )" in message and entry
    assert (out/"source/src/bill.py").read_bytes()==original.replace(b")\r",b"):\r").replace(b"quantity]",b"quantity)")
    assert (out/"source/tests/test_cart.py").read_bytes()==before["tests/test_cart.py"]


@runtime
def test_missing_closer_failing_behavior_not_published(shop,tmp_path):
    original=b"def total(price, quantity):\n    return (price + quantity\n"
    (shop/"src/bill.py").write_bytes(original)
    with pytest.raises(VerificationError,match="Tests did not all pass"):
        project.inspect_project(tmp_path,shop,stop,repair=True,produce=lambda *_:"def total(price, quantity):return price + quantity")
    assert not list(tmp_path.glob("python-review-*/source"))
    assert (shop/"src/bill.py").read_bytes()==original
