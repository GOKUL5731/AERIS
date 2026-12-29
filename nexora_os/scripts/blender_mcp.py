"""Local stdio MCP tools for the open Aeris character studio only."""
from pathlib import Path
from typing import Literal
from uuid import uuid4
import json, os, time, threading, subprocess, atexit
from mcp.server.fastmcp import FastMCP

server=FastMCP("Aeris Blender")
base=Path(__file__).resolve().parents[1]/"art/characters"
queue=base/".studio-live"
lock=threading.RLock()

@atexit.register
def finish():
    if queue.parent==base/".studio" and queue.exists():
        (queue/"stop").touch()


@server.tool()
def frame_characters(view:Literal["pair","Mira","Kai","body"])->dict:
    """Frame a portrait or both characters in the live studio."""
    return exchange("framing",view=view)

@server.tool()
def start_character_studio()->dict:
    """Open a private background Blender copy of Mira and Kai. Does not alter an open window."""
    global queue
    with lock:
        if queue.parent==base/".studio" and (queue/"ready").exists():
            return exchange("status")
        exe=Path(os.environ["LOCALAPPDATA"])/"Microsoft/WindowsApps/blender-launcher.exe"
        studio=base/"Aeris Live.blend"
        if not studio.exists():
            studio=base/"Studio-test.blend"
        if not exe.is_file() or not studio.is_file():
            raise RuntimeError("Blender or the character scene is missing")
        queue=base/".studio"/uuid4().hex
        queue.mkdir(parents=True)
        subprocess.Popen([str(exe),"--background","--factory-startup","--disable-autoexec",
                          str(studio),"--python-exit-code","1","--python",
                          str(Path(__file__).with_name("blender_worker.py")),"--",queue.name],
                         stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                         creationflags=subprocess.CREATE_NO_WINDOW)
        for _ in range(250):
            if (queue/"ready").exists():
                return exchange("status")
            if (queue/"failed").exists():
                raise RuntimeError("Blender couldn't load the character rigs")
            time.sleep(.08)
        finish()
        raise RuntimeError("Blender took too long to load")


@server.tool()
def save_character_copy()->dict:
    """Save a separate editable .blend copy of the background characters in art/characters."""
    return exchange("copy")


def exchange(action, **args):
    with lock:
        return send(action,**args)


def send(action, **args):
    token=uuid4().hex
    ticket=queue/(token+".request")
    response=queue/(token+".response")
    if not queue.is_dir():
        raise RuntimeError("Run aeris_studio.py in Blender first.")
    message={"op":action,"expires":time.time()+8,**args}
    temp=ticket.with_suffix(".tmp")
    temp.write_text(json.dumps(message),encoding="utf8")
    temp.replace(ticket)
    try:
        for _ in range(90):
            if response.exists():
                result=json.loads(response.read_text(encoding="utf8"))
                if result.get("error"):
                    raise RuntimeError(result["error"])
                return result
            time.sleep(.1)
        raise RuntimeError("The Blender studio is not responding. Open the Aeris scene and run its studio script.")
    finally:
        ticket.unlink(missing_ok=True)
        response.unlink(missing_ok=True)


@server.tool()
def character_status()->dict:
    """Inspect only the active Aeris Blender scene, character rigs and expression counts."""
    return exchange("status")


@server.tool()
def character_pose(character:Literal["Mira","Kai"], head_turn:float=0, tilt:float=0)->dict:
    """Set the named character's head turn and tilt in degrees, limited to 25 and 12."""
    return exchange("pose",character=character,head_turn=head_turn,tilt=tilt)


@server.tool()
def character_smile(character:Literal["Mira","Kai"],amount:float)->dict:
    """Adjust the character's smile from 0 to 1 on the existing VRM facial rig."""
    return exchange("smile",character=character,amount=amount)


if __name__=="__main__":
    import sys
    if "--live-only" in sys.argv:
        server.remove_tool("start_character_studio")
        server.remove_tool("save_character_copy")
    server.run(transport="stdio")
