"""Run Aeris checks in a fixed sequence, without using a personal workspace."""

from pathlib import Path
import argparse
import os
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
GROUPS = {
    "Agents": "agents_workflows agent_communication agent_contract computer_use_agent application_builder app_session",
    "Neural learning and models": "neural_brain learning_governance live_models model_router cognitive_core structured_memory",
    "Workflows": "workflow_library workflow_truthfulness workflow_persistence live_watch initiative tool_router core_runtime file_task_execution",
    "Desktop and media": "movie_sound movie_session movie_companion live_pointer app_continuation control_followups setting_routines setting_planner named_windows live_presence speech_interrupt personal_memory mobile_voice windows_relay live_files app_controls tool_bridge python_sandbox project_tests js_project project_suite live_projects related_notes launcher_readiness video_devices spoken_reply",
    "Windows visual controls": "visual_control",
    "Workbench": "live_workbench gpu_metrics report_delivery",
}
INTEGRATION = """
import asyncio,logging,os
from pathlib import Path
from nexora_os.tests.test_integration_workflow import WorkflowIntegrationSuite
logging.disable(logging.INFO)
suite=WorkflowIntegrationSuite()
suite.root=Path(os.environ["AERIS_DATA_ROOT"])
(suite.root/"databases").mkdir(exist_ok=True,parents=True)
raise SystemExit(0 if asyncio.run(suite.run_all_tests()) else 1)
"""


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["all","background","interactive"], default="background",
                        help="Default to background checks. Both interactive and all take mouse and keyboard focus.")
    mode=parser.parse_args().mode
    interactive="test_keyboard_fields or test_drawn_button or test_pointer_image_fallback or test_real_workflow_choice or test_real_controls or test_multi_app_transfer"
    selected=[] if mode=="all" else ["-k",interactive if mode=="interactive" else f"not ({interactive})"]
    print("Check mode:",mode,flush=True)
    failed = []
    with tempfile.TemporaryDirectory(prefix="aeris-check-") as temp:
        env = dict(os.environ, PYTHONUTF8="1", PYTHONPATH=str(ROOT), AERIS_DATA_ROOT=temp)
        env.pop("AERIS_INTERACTIVE_FIXTURE",None)
        if mode in ("interactive","all"):
            env["AERIS_INTERACTIVE_FIXTURE"]="1"
        for title, group in GROUPS.items():
            if mode=="interactive" and title not in {"Desktop and media","Windows visual controls"}:
                continue
            print(f"\n--- {title} ---", flush=True)
            files = [str(ROOT / "tests" / f"test_{test}.py") for test in group.split()]
            check = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "--tb=short", *selected, *files], env=env, cwd=ROOT.parent
            )
            if check.returncode:
                failed.append(title)
            if title == "Workflows":
                integration = subprocess.run([sys.executable, "-c", INTEGRATION], env=env, cwd=ROOT.parent)
                if integration.returncode:
                    failed.append("Workflow integration")
    print("Failed groups: " + ", ".join(failed) if failed else f"All selected {mode} groups passed.")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
