"""Serve a private, time-limited background copy to the local Blender MCP adapter."""
from pathlib import Path
import bpy
import sys
import re
import time
import traceback

root=Path(__file__).resolve().parents[1]
session=sys.argv[sys.argv.index("--")+1]
assert bpy.app.background and re.fullmatch("[a-f0-9]{32}",session)
base=root/"art/characters"
queue=base/".studio"/session

try:
    scene=next(s for s in bpy.data.scenes if s.name.startswith("Aeris · Character studio"))
    bpy.context.window.scene=scene
    module=root/"scripts/studio_connection.py"
    namespace={"__file__":str(module),"background_queue":queue}
    exec(compile(module.read_text(encoding="utf8"),str(module),"exec"),namespace)
    (queue/"ready").write_text("ready")
    until=time.monotonic()+180
    while time.monotonic()<until and queue.is_dir() and not (queue/"stop").exists():
        if next(queue.glob("*.request"),None):
            namespace["poll"]()
            until=time.monotonic()+180
        time.sleep(.08)
except Exception:
    (queue/"failed").write_text(traceback.format_exc())
    raise
finally:
    (queue/"ready").unlink(missing_ok=True)
