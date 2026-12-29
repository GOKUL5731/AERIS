"""Exercise the configured MCP server over stdio with a real Blender process."""
import asyncio
import json
from pathlib import Path
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

root=Path(__file__).resolve().parents[1]

async def main():
    params=StdioServerParameters(command=sys.executable,args=[str(root/"scripts/blender_mcp.py")])
    async with stdio_client(params) as (read,write),ClientSession(read,write) as client:
        await client.initialize()
        print([t.name for t in (await client.list_tools()).tools])
        async def call(name,**args):
            result=await client.call_tool(name,args)
            assert not result.isError, result.content
            data=json.loads(result.content[0].text)
            print(data,flush=True)
            return data
        info=await call("start_character_studio")
        assert info["background"] and all(info["characters"][n]["shapes"]==57 for n in ("Kai","Mira"))
        assert await call("character_status")==info
        invalid=await client.call_tool("character_pose",{"character":"Kai","tilt":100})
        assert invalid.isError
        for character,turn in (("Kai",-7),("Mira",7)):
            await call("character_pose",character=character,head_turn=turn,tilt=turn*.26)
            changed=await call("character_smile",character=character,amount=.36)
            assert abs(changed["amount"]-.36)<.001
        if "--save" in sys.argv:
            copy=await call("save_character_copy")
            file=Path(copy["file"])
            assert file.stat().st_size==copy["bytes"]
            print(file)

asyncio.run(main())
