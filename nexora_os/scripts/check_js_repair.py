"""Exercise model-assisted JS and TS repair through the Windows conversation."""
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions for the repair check.")
    with tempfile.TemporaryDirectory(prefix="aeris-js-") as tmp:
        root=Path(tmp)
        os.environ["AERIS_DATA_ROOT"]=tmp
        from backend import live_projects, live_skills, live_workbench, presence
        from backend.ide import js_project as js

        for language,ext,definition in [
            ("JavaScript","js","export function total(price, quantity) { return price + quantity; }"),
            ("TypeScript","ts","export function total(price: number, quantity: number): number { return price + quantity; }")
        ]:
            folder=root/ext
            folder.mkdir()
            src="bill."+ext
            tests="bill.test."+ext
            (folder/src).write_text(definition)
            (folder/tests).write_text("""import {total} from './bill';
import {test,expect} from 'vitest';
test('three books',()=>expect(total(20,3)).toBe(60));
test('one book',()=>expect(total(5,1)).toBe(5));
test('no books',()=>expect(total(15,0)).toBe(0));""")
            before=js.read_source(folder,lambda:None)
            with (patch.object(presence,"DATA",root),
                  patch.object(live_projects,"ROOT",root/("review-"+ext)),
                  patch.object(live_skills,"DB",root/"memory.sqlite"),
                  patch.object(live_workbench,"picker",return_value=folder),
                  patch.object(presence,"confirm",return_value=True)):
                turn=presence.routes().routes[0].endpoint
                result=turn(presence.Conversation(text=f"Debug my {language} application"))
            print(language,result["reply"])
            assert "repaired copy" in result["spoken_summary"]
            review=Path(result["reply"].splitlines()[-1])
            report=json.loads((review/"verification.json").read_text(encoding="utf8"))
            assert report["changed"]==[src] and js.passed(report["readback_tests"])
            assert js.read_source(folder,lambda:None)==before
            files=js.read_source(review/"source",lambda:None)
            assert files[tests]==before[tests]
            files["extra.test.js"]=b"""import {total} from './bill';
test('new inputs',()=>{for(const price of [1.5, 4, 9, 12]) {
    for(const count of [0, 1, 7, 19]) expect(total(price,count)).toBe(price*count)
}})"""
            assert js.passed(js.verify_copy(files,lambda:None))
            print("Passed 16 unseen inputs and verified untouched originals.")


if __name__=="__main__":
    main()
