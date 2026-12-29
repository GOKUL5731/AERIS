import json
from pathlib import Path

import pytest
from backend import live_projects, live_skills, live_workbench, presence
from backend.ide import js_project as js
from backend.ide.python_sandbox import VerificationError


def stop():
    pass


@pytest.mark.parametrize("text,kind", [
    ("Test my JavaScript project", "js_project_test"),
    ("Debug my TypeScript application", "js_project_repair"),
    ("Run my JS project and fix the bugs", "js_project_repair"),
    ("Run tests in this Type Script repository", "js_project_test"),
])
def test_routing(text,kind):
    steps = live_skills.plan(text)
    assert len(steps)==1 and steps[0].kind==kind
    assert presence.needs_confirmation(steps,"the local dashboard")
    with pytest.raises(presence.HTTPException) as exc:
        presence.routes(remote=True).routes[0].endpoint(presence.Conversation(text=text))
    assert exc.value.status_code==403


@pytest.fixture
def shop(tmp_path):
    folder=tmp_path/"shop"
    (folder/"src").mkdir(parents=True)
    (folder/"src/bill.ts").write_text(
        "export function total(price:number, qty:number):number {return price+qty}")
    (folder/"bill.test.ts").write_text("""
import {total} from './src/bill.js';
import {describe, it, expect} from 'vitest';
describe('books',()=>{
    it('bulk',()=>expect(total(20,3)).toBe(60));
    it('two',()=>expect(total(2,2)).toBe(4));
});""")
    (folder/"package.json").write_text('{"scripts":{"test":"exit 1"}}')
    return folder


def test_repair_and_saved_copy(shop,tmp_path):
    before = js.read_source(shop,stop)
    def generate(*_):
        return 'export function total(price:number, qty:number):number {return price*qty}'
    message,entry=js.inspect_project(tmp_path,shop,stop,repair=True,produce=generate)
    assert "All 2" in message and "total()" in message
    assert entry.read_text().endswith("{return price*qty}")
    out=entry.parents[2]
    report=json.loads((out/"verification.json").read_text())
    assert report["changed"]==["src/bill.ts"] and js.passed(report["readback_tests"])
    assert js.read_source(shop,stop)==before and "package.json" not in before
    assert (out/"source/bill.test.ts").read_bytes()==before["bill.test.ts"]


def test_commonjs_arrow(tmp_path):
    folder=tmp_path/"js"
    folder.mkdir()
    (folder/"discount.cjs").write_text("const discount = (price,amount) => price+amount; module.exports=discount;")
    (folder/"discount.spec.cjs").write_text("""
const test=require('node:test'), assert=require('node:assert/strict');
const discount=require('./discount.cjs')
test('discount',()=>assert.equal(discount(50,5),45))""")
    message, entry=js.inspect_project(tmp_path,folder,stop,repair=True,
                                      produce=lambda *_:"return price-amount;")
    assert entry and "discount()" in message and "=> {return price-amount;}" in entry.read_text()


def test_no_host_api_and_no_fixture_execution():
    data={"check.test.js":b"""test("isolated",()=>{
        expect(typeof process).toBe("undefined");
        expect(typeof fetch).toBe("undefined");
        expect(typeof WebSocket).toBe("undefined");
        expect(typeof window).toBe("undefined");
        expect(typeof require).toBe("function");
        let blocked=false;
        try { require("node:fs") } catch(e){blocked=true}
        expect(blocked).toBe(true);
    })"""}
    assert js.passed(js.verify_copy(data,stop))


@pytest.mark.parametrize("code",[
    "test('empty',()=>{})",
    "test('caught',()=>{try{expect(1).toBe(2)}catch{} })",
    "test('async',async()=>expect(1).toBe(1))",
    "test.skip('skipped',()=>expect(1).toBe(1))",
    "require('node:child_process')",
    "test('spin',()=>{while(true){}})",
])
def test_unsupported_or_invalid_suite_not_green(code):
    try:
        result=js.verify_copy({"bad.test.js":code.encode()},stop)
    except VerificationError:
        return
    assert not js.passed(result)


def test_reject_scope_breakout(shop,tmp_path):
    files=js.read_source(shop,stop)
    fn=js.run(files,stop,trace=True)["targets"][0]
    for body in ("{return price*qty} function other(){return 3}", "{return process.exit()}", "{return require('fs')}"):
        with pytest.raises(VerificationError):
            js.run(files,stop,edit={**fn,"body":body})


def test_dashboard(shop,tmp_path,monkeypatch):
    monkeypatch.setattr(presence,"DATA",tmp_path)
    monkeypatch.setattr(live_skills,"DB",tmp_path/"memory.sqlite")
    monkeypatch.setattr(live_projects,"ROOT",tmp_path/"reviews")
    monkeypatch.setattr(live_workbench,"picker",lambda *_:shop)
    monkeypatch.setattr(presence,"confirm",lambda *_:False)
    turn=presence.routes().routes[0].endpoint
    req=presence.Conversation(text="Test my TypeScript project")
    assert "declined" in turn(req)["reply"]
    monkeypatch.setattr(presence,"confirm",lambda *_:True)
    assert "Expected 60" in turn(req)["reply"]
    (shop/"src/bill.ts").write_text("export function total(price:number, qty:number){return price*qty}")
    assert "All 2" in turn(req)["spoken_summary"]


def test_type_error_even_when_all_tests_pass(shop,tmp_path):
    (shop/"src/bill.ts").write_text(
        "export function total(price:number, qty:number):number {if(qty<0)return 'oops';return price*qty}")
    with pytest.raises(VerificationError, match="TS2322"):
        js.inspect_project(tmp_path,shop,stop)
    summary, entry=js.inspect_project(tmp_path,shop,stop,repair=True,
                                      produce=lambda *_:"{return price*qty}")
    assert entry and "All 2" in summary and "oops" not in entry.read_text()


def test_relative_typescript_import_and_stdlib():
    files={"src/price.ts": b"export const price = (x:number):number=> Math.round(x);",
           "src/item.ts": b"import {price} from './price';export const item = (x:number)=> price(x)*2;",
           "item.test.ts": b"import {item} from './src/item'; test('round',()=>expect(item(2.3)).toBe(4));"}
    report=js.verify_copy(files,stop)
    assert js.passed(report),report
