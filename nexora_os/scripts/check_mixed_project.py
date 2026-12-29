"""Use both installed project runners and the installed coding model on a temporary repository."""
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    with tempfile.TemporaryDirectory(prefix="aeris-mixed-") as tmp:
        root = Path(tmp)
        os.environ["AERIS_DATA_ROOT"] = tmp
        from backend import live_projects, live_skills, live_workbench, presence
        from backend.ide import project_suite as suite

        folder = root/"shop"
        server, web = folder/"server",folder/"web"
        (server/"src").mkdir(parents=True)
        (server/"tests").mkdir()
        web.mkdir()
        (server/"pyproject.toml").write_text("[project]\nname='shop'\n")
        (server/"src/bill.py").write_text("def total(price, quantity):\n    return price + quantity\n")
        (server/"tests/test_bill.py").write_text(
            "from bill import total\nimport unittest\nclass TestBill(unittest.TestCase):\n"
            "    def test_sale(self):self.assertEqual(total(10,3),30)\n"
            "    def test_zero(self):self.assertEqual(total(20,0),0)\n")
        (web/"package.json").write_text('{"scripts":{"test":"exit 1"}}')
        (web/"cart.ts").write_text("export function total(price:number, quantity:number):number {return price+quantity}")
        (web/"cart.test.ts").write_text(
            "import {total} from './cart';test('sale',()=>expect(total(10,3)).toBe(30));"
            "test('free',()=>expect(total(0,7)).toBe(0));")
        stop = lambda: None
        before = suite.sources(folder,stop)
        with (patch.object(presence,"DATA",root),
              patch.object(live_projects,"ROOT",root/"reviews"),
              patch.object(live_skills,"DB",root/"memory.sqlite"),
              patch.object(live_workbench,"picker",return_value=folder),
              patch.object(presence,"confirm",return_value=True)):
            turn = presence.routes().routes[0].endpoint
            result = turn(presence.Conversation(text="Run my project and fix the errors."))
        print(result["reply"])
        assert suite.sources(folder,stop)==before
        out = Path(result["reply"].splitlines()[-1])
        report = json.loads((out/"verification.json").read_text(encoding="utf8"))
        assert report["passed"] and report["changed"] == ["server/src/bill.py","web/cart.ts"]
        assert report["readback_tests"]["ran"] == 4
        source = out/"source"
        assert (source/"web/cart.test.ts").read_bytes()==before["web/cart.test.ts"]
        assert (source/"server/tests/test_bill.py").read_bytes()==before["server/tests/test_bill.py"]
        with (source/"server/tests/test_bill.py").open("a") as test:
            test.write("\ndef test_more():\n    for n in range(8): assert total(3.5,n)==3.5*n\n")
        with (source/"web/cart.test.ts").open("a") as test:
            test.write("\ntest('more',()=>{for(let n=0;n<8;n++)expect(total(3.5,n)).toBe(3.5*n)});")
        message,entry = suite.inspect_project(root,source,stop)
        assert "All 6 discovered tests passed" in message and not entry
        print("Verified both packages, untouched inputs, fresh discovery and 16 new checks.")


if __name__=="__main__":
    main()
