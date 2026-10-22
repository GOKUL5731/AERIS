from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


def run_self_test(project_root: Path) -> str:
    checks = [
        [sys.executable, "-m", "pytest", "nexora_os/tests/test_edge_execution_regressions.py",
         "nexora_os/tests/test_visible_controls.py", "nexora_os/tests/test_self_repair_diagnostics.py", "-q"],
    ]
    output: list[str] = ["Diagnostics only: no repair was applied and the original task was not retried."]
    for command in checks:
        try:
            completed = subprocess.run(command, cwd=str(project_root.parent), text=True, capture_output=True, timeout=45)
            output.append(completed.stdout.strip() or "(no stdout)")
            if completed.stderr.strip():
                output.append(completed.stderr.strip())
            output.append("Regression checks passed." if completed.returncode == 0 else "Regression checks failed or could not run.")
        except (OSError, subprocess.TimeoutExpired) as exc:
            output.append(f"Diagnostics could not finish: {type(exc).__name__}")
    return "\n".join(output)


def failure_summary(failure: dict) -> str:
    verification = failure.get("verification")
    verification = verification if isinstance(verification, dict) else {}
    reason = verification.get("reason") or failure.get("reason") or failure.get("message")
    if not reason:
        method = verification.get("method") or "unspecified verification"
        reason = f"The expected outcome was not verified ({method})."
    return f"Failed action: {failure.get('action') or 'unspecified'}\nReason: {reason}"


def main() -> int:
    parser = argparse.ArgumentParser(description="AERIS self-repair permission prompt")
    parser.add_argument("--payload", required=True)
    args = parser.parse_args()

    payload_path = Path(args.payload)
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    project_root = Path(payload.get("project_root") or Path(__file__).parent)
    failure = payload.get("failure") if isinstance(payload.get("failure"), dict) else {}
    command = str(payload.get("command") or "unknown command")
    summary = failure_summary(failure)

    try:
        import tkinter as tk
        from tkinter import messagebox
    except Exception:
        print("AERIS self-repair prompt")
        print(f"Command: {command}")
        print(summary)
        print("Permission dialog unavailable. No diagnostics or repair were run.")
        return 1

    root = tk.Tk()
    root.withdraw()
    message = (
        "AERIS detected a failed Windows Edge task.\n\n"
        f"Command: {command}\n"
        f"{summary}\n\n"
        "Run isolated regression diagnostics?\n"
        "This does not repair code or retry the task. It does not control desktop apps."
    )
    approved = messagebox.askyesno("AERIS Failure Diagnostics", message)
    if approved:
        result = run_self_test(project_root)
        messagebox.showinfo("AERIS Diagnostic Results (not a repair)", result[:3500])
    root.destroy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
