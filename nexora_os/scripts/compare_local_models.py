"""Read-only local model evaluation. Use --save for a completed comparison in Aeris."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import time
from urllib.request import build_opener, ProxyHandler

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend import live_models, presence

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--save',action='store_true')
    parser.add_argument('--reuse',action='store_true',help='Reuse completed measurements from this machine for up to one hour')
    args=parser.parse_args()
    cache=Path(tempfile.gettempdir())/'Aeris-QA'/'local-comparison.json'
    cache.parent.mkdir(exist_ok=True)
    prior=[]
    if args.reuse and cache.exists():
        prior=json.loads(cache.read_text(encoding='utf8'))
    opener=build_opener(ProxyHandler({}),presence.NoRedirect())
    models=presence.local_models(opener,'chat')
    results=[]
    for model in models:
        name=model['name']
        presence.check_stop()
        rows=[r for r in prior if r['model']==name and r['digest']==model.get('digest')
              and r.get('suite')==2 and 0<=time.time()-r['measured_at']<3600]
        if {r['role'] for r in rows}!=set(live_models.CASES):
            print('Testing',name,flush=True)
            rows=live_models.measure([model],opener,presence.check_stop)
            for row in rows:
                row['measured_at']=time.time()
        if not rows:
            print('No warm-up result',name,flush=True)
        for row in rows:
            print(name,row['role'],row['passed'],'/',row['total'],row['latency_ms'],'ms',row['failed_cases'],flush=True)
        results.extend(rows)
    if not models or len(results)!=len(models)*len(live_models.CASES) or any(r['attempted']!=r['total'] for r in results):
        raise SystemExit("Incomplete evaluation. No results published.")
    cache.write_text(json.dumps(results,indent=2),encoding='utf8')
    if args.save:
        # Always regenerate before publishing. A temporary JSON file cannot affect routing.
        if args.reuse:
            raise SystemExit('Do not publish cached results.')
        if {(r["name"],r["digest"]) for r in presence.local_models(opener,"chat")}!={(r["name"],r["digest"]) for r in models}:
            raise SystemExit('Model inventory changed. Repeat before saving.')
        presence.check_stop()
        with live_models.store() as db:
            db.execute("INSERT INTO model_tests(stamp,results) VALUES(?,?)",(time.time(),json.dumps(results)))
        print('Saved evaluation. No route changes.')
if __name__=='__main__':
    main()

