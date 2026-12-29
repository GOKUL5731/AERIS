"""Opt-in learning from measured outcomes. Never train on prompts or file contents."""

from contextlib import closing
import sqlite3
from backend import live_skills

COMMANDS = {
    "show learning status": "status",
    "show neural status": "status",
    "enable action learning": "enable",
    "disable action learning": "disable",
    "train local candidates": "train",
}
CHECKS = {
    "page_recipe": "source_and_output_readback",
    "desktop_research": "report_and_history_readback",
    "mouse_verified": "window_text_transition",
    "radio_status": "winrt_read",
    "radio_change": "winrt_state_verified",
    "open": "window_observed",
    "strokes": "paint_canvas",
    "draw": "image_readback",
    "python_program": "isolated_function_and_cli",
    "marks": "calculation_output",
    "directory_app": "application_contract",
    "site": "http_and_browser_verification",
    "website": "http_readback",
    "document": "file_readback",
    "data_report": "report_readback",
    "backup_code": "archive_readback",
}
GOALS = {
    "page_recipe": "Extract public web evidence and verify the requested documents",
    "desktop_research": "Compare public sources and save a desktop report",
    "mouse_verified": "Click a named control and observe new text in its window",
    "radio_status": "Read radio status",
    "radio_change": "Change wireless radio state",
    "open": "Launch a known desktop application",
    "strokes": "Draw lines in Paint",
    "draw": "Create an illustration",
    "python_program": "Create and test a Python command-line program",
    "marks": "Create a marks calculator",
    "directory_app": "Build a records app",
    "site": "Build and verify a responsive local website",
    "website": "Create a website",
    "document": "Write a text document",
    "data_report": "Analyze a table",
    "backup_code": "Back up source files",
}


def setting(action=None):
    if action is None and not live_skills.DB.exists():
        return False
    live_skills.DB.parent.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(live_skills.DB)) as db, db:
        if action is not None:
            db.execute("CREATE TABLE IF NOT EXISTS training_opt_in (id INTEGER PRIMARY KEY,enabled INTEGER)")
            db.execute("INSERT OR REPLACE INTO training_opt_in VALUES(1,?)", (int(action == "enable"),))
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='training_opt_in'"
        ).fetchone():
            return False
        return db.execute("SELECT enabled FROM training_opt_in WHERE id=1").fetchone() == (1,)


def store():
    from backend.learning import ExperienceStore

    return ExperienceStore(live_skills.DB.with_name("experience.db"))


def record(step, verified, source):
    if source != "the local dashboard" or step.kind not in CHECKS:
        return
    try:
        if not setting():
            return
        goal = GOALS[step.kind]
        action={"action":step.kind}
        if step.kind=="page_recipe":
            from backend.page_recipes import RULES
            if step.value not in RULES:
                return
            action["method"]=step.value
        if step.kind == "open" and step.value in live_skills.APPS:
            goal = "Launch " + step.value
        if step.kind == "radio_status" and step.value in {"wifi", "bluetooth", "paired", "all"}:
            goal += " " + step.value
        with closing(store()) as memory:
            memory.record(
                {
                    "goal": goal,
                    "action": action,
                    "category": "SUCCESS" if verified else "FAILURE",
                    "verification": {"verified": bool(verified), "method": CHECKS[step.kind]},
                    "quality": "VERIFIED",
                    "reward": 1 if verified else -1,
                    "error_type": "" if verified else "verification_failed",
                    "metadata": {"source": "desktop"},
                }
            )
    except (sqlite3.Error, OSError, ValueError):
        # A training-store fault must not cause an already performed action to be replayed.
        return


def manage(action, stop):
    from backend.neural.training import TrainingOrchestrator
    from backend.neural.registry import NeuralRegistry

    stop()
    if action in {"enable", "disable"}:
        active = setting(action)
        return (
            "Local action learning enabled."
            if active
            else "Learning disabled. Existing records are retained."
        )
    with closing(store()) as memory:
        registry = NeuralRegistry(live_skills.DB.parent.parent / "models" / "neural_registry")
        trainer = TrainingOrchestrator(memory, registry)
        check = trainer.readiness()
        lines = [
            "Local action learning " + ("on" if setting() else "off"),
            f"{check['eligible_real_episodes']} verified episodes · {check['independent_goals']} distinct goals",
            "Evaluation requires 100 verified episodes and 20 distinct goals. Candidates cannot control your PC.",
        ]
        recent=memory.list(quality="VERIFIED",limit=200)
        patterns={e["action"].get("method") for e in recent if e["action"].get("action")=="page_recipe"
                  and e["category"]=="SUCCESS" and e["verification"].get("verified") is True}
        if patterns:
            lines.append(f"Verified web document patterns in recent history · {len(patterns)}")
        if action == "train":
            if not check["promotion_eligible"]:
                return "\n".join(lines + ["Collect more independently verified outcomes before training."])
            stop()
            reports = trainer.train_all(promote=False)["reports"]
            for name, report in reports.items():
                stop()
                status = "candidate saved" if report.get("ok") else report.get("status", "not trained")
                lines.append(f"{name} · {status}")
        return "\n".join(lines)
