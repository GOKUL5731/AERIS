"""Execute Python only in a fresh WASI guest for each input."""

import ast
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from functools import lru_cache
import json
import subprocess
import sys
import time
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[2] / "models" / "python-wasi"
MODULES = {
    "math",
    "collections",
    "itertools",
    "functools",
    "statistics",
    "re",
    "bisect",
    "heapq",
    "string",
    "operator",
    "decimal",
    "fractions",
}
BLOCKED = set(
    "open input exec eval compile globals locals vars dir getattr setattr delattr breakpoint print help exit quit type memoryview".split()
)


class VerificationError(ValueError):
    pass


def validate(source):
    if not isinstance(source, str) or not source or len(source) > 4000:
        raise ValueError("Supply at most 4000 characters of Python.")
    tree = ast.parse(source)
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    if len(functions) != 1 or functions[0].name != "solve" or len(functions[0].args.args) != 1:
        raise ValueError("Define one solve(value) function.")
    if any(not isinstance(n, (ast.Import, ast.ImportFrom, ast.FunctionDef)) for n in tree.body):
        raise ValueError("Only imports and a function definition are allowed.")
    for n in ast.walk(tree):
        if isinstance(n, ast.Import) and any(a.name not in MODULES for a in n.names):
            raise ValueError("Unsupported module.")
        if isinstance(n, ast.ImportFrom) and (
            n.level
            or n.module not in MODULES
            or any(a.name.startswith("_") or a.name == "*" for a in n.names)
        ):
            raise ValueError("Unsupported import.")
        if isinstance(n, ast.FunctionDef) and (n.decorator_list or n.args.defaults or n.args.kwonlyargs):
            raise ValueError("Remove decorators and defaults.")
        if isinstance(n, (ast.Name, ast.Attribute)):
            name = n.id if isinstance(n, ast.Name) else n.attr
            if name.startswith("__") or name in BLOCKED:
                raise ValueError("Unsupported operation.")


@lru_cache(maxsize=1)
def compiled_runtime():
    import wasmtime as w

    config = w.Config()
    config.consume_fuel = True
    config.cranelift_opt_level = "none"
    engine = w.Engine(config)
    return engine, w.Module.from_file(engine, str(RUNTIME / "python.wasm"))


def worker(source, inputs, project=None, program=False):
    import wasmtime as w

    engine, module = compiled_runtime()
    limit = 131072 if project else 8192
    results = []
    for value in inputs:
        out, err = bytearray(), bytearray()

        def capture(buf):
            def append(data):
                buf.extend(data[: max(0, limit + 1 - len(buf))])

            return append

        with w.Linker(engine) as linker, w.Store(engine) as store:
            linker.define_wasi()
            store.set_limits(memory_size=128 * 1024**2)
            store.set_fuel(12_000_000_000 if project else 3_000_000_000)
            cfg = w.WasiConfig()
            cfg.preopen_dir(str(RUNTIME / "lib"), "/usr/local/lib", fs_mutable=False)
            if program:
                cfg.preopen_dir(project,"/project",fs_mutable=False)
                runner="import sys,runpy; sys.path.append('/project'); runpy.run_path('/project/main.py',run_name='__main__')"
                cfg.argv=["/python.wasm","-I","-B","-S","-c",runner,"--json",json.dumps(value,allow_nan=False)]
            elif not project:
                script = source+"\nimport json as _json\nprint(_json.dumps(solve("+ascii(value)+"), allow_nan=False))"
                cfg.argv = ["/python.wasm", "-I", "-B", "-S", "-c", script]
            else:
                cfg.preopen_dir(project,"/project",fs_mutable=False)
                runner = Path(__file__).with_name("guest_tests.py").read_text(encoding="utf-8-sig")
                cfg.argv = ["/python.wasm","-I","-B","-S","-c",runner,json.dumps(value)]
            cfg.stdout_custom = capture(out)
            cfg.stderr_custom = capture(err)
            store.set_wasi(cfg)
            try:
                linker.instantiate(store, module).exports(store)["_start"](store)
            except w.ExitTrap:
                lines = err.decode(errors="replace").splitlines()
                return {"error": lines[-1][:160] if lines else "Guest exited", "case": len(results) + 1}
            except w.Trap:
                return {"error": "Execution limit reached", "case": len(results) + 1}
            if len(out) > limit or not out:
                return {"error": "Missing or oversized result", "case": len(results) + 1}
            results.append(json.loads(out))
    return {"results": results}


def run(source, inputs, check_stop):
    validate(source)
    if not 1 <= len(inputs) <= 8 or len(json.dumps(inputs, allow_nan=False)) > 8192:
        raise ValueError("Use one to eight small JSON inputs.")
    return isolated([source,inputs],check_stop)


_current = ContextVar("python_verifier", default=None)
_TIMEOUT = 25
_FAILED = "The isolated Python runtime failed. Check scripts/setup-python-wasi.py and wasmtime."


class _Verifier:
    """One task owns a lazy subprocess. Each request still gets a new WASI store."""
    child = None

    def close(self):
        child, self.child = self.child, None
        if child is not None:
            if child.poll() is None:
                child.kill()
            child.wait()
            # Windows can reject a final flush after a blocked write was
            # interrupted. Keep the original timeout or cancellation visible.
            for pipe in (child.stdin,child.stdout):
                with suppress(OSError):
                    pipe.close()

    @staticmethod
    def exchange(child, data):
        child.stdin.write(data)
        child.stdin.flush()
        line=child.stdout.readline(1024*1024)
        if not line.endswith(b"\n"):
            raise VerificationError(_FAILED)
        return json.loads(line)

    def request(self, payload, check_stop):
        data=json.dumps(payload,allow_nan=False).encode("ascii")+b"\n"
        if self.child is None:
            self.child=subprocess.Popen(
                [sys.executable, "-I", str(Path(__file__).resolve()), "--session"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        end=time.monotonic()+_TIMEOUT
        # Both directions can block on a full Windows pipe. Terminate the
        # subprocess before joining the I/O thread on cancellation or failure.
        with ThreadPoolExecutor(max_workers=1) as io:
            pending=io.submit(self.exchange,self.child,data)
            try:
                while True:
                    check_stop()
                    left=end-time.monotonic()
                    if left<=0:
                        raise VerificationError("Python verification timed out. No project saved.")
                    if not wait([pending],timeout=min(left,0.1)).done:
                        continue
                    try:
                        result=pending.result()
                    except (OSError,json.JSONDecodeError) as exc:
                        raise VerificationError(_FAILED) from exc
                    check_stop()
                    return result
            except BaseException:
                self.close()
                raise


@contextmanager
def verification_session():
    """Share compilation within nested package checks, never across tasks."""
    if _current.get() is not None:
        yield
        return
    verifier=_Verifier()
    token=_current.set(verifier)
    try:
        yield
    finally:
        _current.reset(token)
        verifier.close()


def isolated(payload,check_stop):
    check_stop()
    with verification_session():
        return _current.get().request(payload,check_stop)


if __name__ == "__main__":
    if sys.argv[1:]==["--session"]:
        for line in sys.stdin.buffer:
            print(json.dumps(worker(*json.loads(line)),allow_nan=False),flush=True)
    else:
        print(json.dumps(worker(*json.load(sys.stdin)), allow_nan=False))
