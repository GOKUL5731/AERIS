"""Discover local test suites and publish one verified source tree across packages."""
from collections import defaultdict
import json
from pathlib import Path, PurePosixPath
import tempfile

from backend.live_workbench import project_files, reparse
from . import js_project as js, project_tests as py
from .python_sandbox import VerificationError, verification_session

ENGINES = {"Python":py, "JS/TS":js}
MARKERS = {"Python":{"pyproject.toml","requirements.txt"}, "JS/TS":{"package.json"}}


def sources(folder, stop):
    return py.snapshot(folder, stop, (".py", *js.SUFFIXES))


INDEX = ".aeris-packages.json"


def package_roots(folder, stop):
    markers = {engine:set() for engine in ENGINES}
    index = folder/INDEX
    if index.exists():
        if reparse(index) or not index.is_file() or index.stat().st_nlink != 1 or index.stat().st_size > 65536:
            raise VerificationError("Invalid Aeris package index.")
        try:
            data = json.loads(index.read_text(encoding="utf8"))
            for engine in markers:
                roots = data[engine]
                if not isinstance(roots,list) or not all(isinstance(name,str) for name in roots):
                    raise ValueError
                # Values only match existing ancestors. Never open a path supplied by the index.
                markers[engine].update(roots)
        except (KeyError,ValueError,TypeError,RecursionError) as exc:
            raise VerificationError("Unreadable Aeris package index.") from exc
    for path in project_files(folder, stop):
        for engine, names in MARKERS.items():
            if path.name.lower() in names:
                markers[engine].add(path.parent.relative_to(folder).as_posix())
    return {engine:sorted(roots) for engine,roots in markers.items()}


def layout(folder, files, stop):
    markers = package_roots(folder,stop)
    groups = defaultdict(dict)
    for name in files:
        engine = "Python" if name.endswith(".py") else "JS/TS"
        path = PurePosixPath(name)
        base = next((p for p in path.parents if p.as_posix() in markers[engine]), PurePosixPath("."))
        groups[engine,base.as_posix()][path.relative_to(base).as_posix()] = name
    units, uncovered = {}, []
    for (engine, base), paths in sorted(groups.items()):
        label = f"{engine} ({base})"
        if ENGINES[engine].test_files(paths):
            units[label] = (engine,paths)
        else:
            uncovered.append(label)
    if not units:
        raise VerificationError("No supported test suites found. Include test_*.py, *_test.py, tests.py, "
                                "*.test.js or *.spec.ts files. No project scripts ran.")
    if len(units) > 12:
        raise VerificationError("Select a smaller project with at most 12 test packages.")
    return units, uncovered


def combine(results):
    tests, discovered, type_errors = [], [], []
    for label, run in results.items():
        prefix = label + " / "
        discovered.extend(prefix + name for name in run["discovered"])
        tests.extend({**row, "test":prefix + row["test"]} for row in run["tests"])
        type_errors.extend({**err, "package":label} for err in run.get("typeErrors", []))
    return {"discovered":discovered, "ran":sum(r["ran"] for r in results.values()),
            "tests":tests, "typeErrors":type_errors}


@verification_session()
def verify_sources(files, units, uncovered, stop):
    """Re-run exactly the packages used by inspect_project, preserving test IDs."""
    runs = {}
    for label, (engine, paths) in units.items():
        stop()
        subset = {local: files[name] for local, name in paths.items()}
        run = py.run_tests if engine == "Python" else js.verify_copy
        runs[label] = run(subset, stop)
        if not runs[label]["ran"] or not py.passed(runs[label]):
            raise VerificationError(f"Verification failed in {label}.")
    if len(units) == 1 and not uncovered:
        engine, paths = next(iter(units.values()))
        if all(name == relative for relative,name in paths.items()):
            return next(iter(runs.values()))
    return combine(runs)


@verification_session()
def inspect_project(root, folder, stop, *, repair=False):
    if root.resolve().is_relative_to(folder.resolve()):
        raise VerificationError("Select one project, not the whole Aeris Projects folder.")
    original = sources(folder,stop)
    units, uncovered = layout(folder,original,stop)
    if len(units) == 1 and not uncovered:
        engine, paths = next(iter(units.values()))
        if all(name == relative for relative,name in paths.items()):
            return ENGINES[engine].inspect_project(root,folder,stop,repair=repair)

    def read_again(folder,stop):
        files = sources(folder,stop)
        if layout(folder,files,stop) != (units,uncovered):
            raise VerificationError("Project layout changed. No result published.")
        return files

    def prepare_copy(source,stop):
        index = package_roots(folder,stop)
        (source/INDEX).write_text(json.dumps(index,indent=2),encoding="utf8")
        staged = sources(source,stop)
        if staged != updated or layout(source,staged,stop) != (units,uncovered):
            raise VerificationError("Could not rediscover every package in the saved copy.")

    def verify_all(files,stop):
        return verify_sources(files, units, uncovered, stop)

    updated = dict(original)
    reports, failures, summaries = {}, [], []
    for label,(engine,paths) in units.items():
        stop()
        with tempfile.TemporaryDirectory(prefix="aeris-package-") as tmp:
            staging = Path(tmp)
            src = staging/"input"
            py.write_tree(src,{local:original[name] for local,name in paths.items()})
            try:
                ENGINES[engine].inspect_project(staging,src,stop,repair=repair)
            except VerificationError as exc:
                # Per-run report paths belong to temporary folders.
                reason = str(exc).splitlines()[0][:360]
                failures.append(f"{label} · {reason}")
                reports[label] = {"passed":False,"reason":reason}
            report_path = next(staging.glob("*-review-*/verification.json"),None)
            if not report_path:
                if label in reports:
                    continue
                raise VerificationError(f"Missing evidence from {label}.")
            report = json.loads(report_path.read_text(encoding="utf8"))
            if label in reports:
                reports[label]["diagnostic"] = report
                continue
            reports[label] = report
            if not report["passed"] or not py.passed(report["final"]):
                failures.append(label+" · incomplete verification")
                continue
            for local in report["changed"]:
                if local not in paths or local in ENGINES[engine].test_files(paths):
                    raise VerificationError("Unexpected changed file in "+label)
                updated[paths[local]] = (report_path.parent/"source"/local).read_bytes()
            summary = f"{label} · {report['final']['ran']} passed"
            if report["final"].get("pytest_subset"):
                summary += " (limited pytest adapter)"
            if report["changed"]:
                summary += " · repaired " + ", ".join(paths[n] for n in report["changed"])
            summaries.append(summary)

    report = {"packages":reports,"without_tests":uncovered,"passed":not failures}
    if not failures:
        report["baseline"] = combine({name:r["baseline"] for name,r in reports.items()})
        report["final"] = combine({name:r["final"] for name,r in reports.items()})
    out,entry = py.publish(root,folder,original,original if failures else updated,report,stop,
                           language="project",read_source=read_again,verify_copy=verify_all,prepare_copy=prepare_copy)
    if failures:
        summaries = [line.split(" · repaired ")[0] for line in summaries]
        raise VerificationError("Tests did not all pass. No changes published.\n"+
                                "\n".join(failures+summaries)+"\nReport in\n"+str(out))
    message = f"All {report['final']['ran']} discovered tests passed in {len(units)} package" + ("s." if len(units) != 1 else ".")
    if entry:
        message += " Confirmed in a fresh run from the saved copy. Originals are unchanged."
    if uncovered:
        summaries.append("No tests discovered for " + ", ".join(uncovered))
    return "\n".join([message,*summaries,str(out)]),entry
