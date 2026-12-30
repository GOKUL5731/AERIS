"""Rebuild twice in an isolated directory, including the public Worker inputs."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parent
worker = Path("../nexora_os/cloud/companion")
outputs = [Path(p) for p in ("index.html", "try-v1/guided-work.js", "firebase/public/index.html",
                            "firebase/public/main.js", "firebase/public/aeris-guide.js")]
outputs.extend([worker/"portfolio.js", worker/"portfolio-facts.js"])

def test_repeatable():
    with tempfile.TemporaryDirectory() as temp:
        stage = Path(temp)/"portfolio-guide"
        sources = ["catalog.py", "build_tours.py", "public-profile.txt", "source-s3.html",
                   "source-fb.html", "try-v1/original-welcome.js", "auto-tour.js",
                   "firebase-guide.before.js", "firebase-main.before.js", "firebase-tour.js",
                   "project-controls.js", "project-navigation.js", "firebase-questions.js", "project-search.js", "project-details.js", "case-layout.css", "portfolio-cursor.css", "orb-cursor.js", "project-panels.css",
                   "orb-captions.js", "orb-captions.css", "caption-times.json", "resume-reader.html", worker/"portfolio.js"]
        for name in sources:
            (stage/name).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(root/name,stage/name)
        (stage/"firebase/public").mkdir(parents=True)
        def build():
            subprocess.run([sys.executable,"-B","build_tours.py"],cwd=stage,check=True)
            return {p:(stage/p).read_bytes() for p in outputs}
        first = build()
        second = build()
        for name in outputs:
            assert first[name]==second[name], f"Repeated build changed {name}"
            assert first[name]==(root/name).read_bytes(), f"Stale output {name}"
        facts=first[worker/"portfolio-facts.js"].decode().splitlines()[0].split("=",1)[1]
        catalog=json.loads(facts)
        guide=first[Path("try-v1/guided-work.js")].decode()
        tracks=json.loads(re.search(r"const tracks=(.*)",guide)[1])
        stops=json.loads(re.search(r"const stops=(.*)",guide)[1])
        assert len(tracks)==len(stops)==14
        for stop in stops:
            cues=tracks[stop['key']]
            assert cues[0]==[0,0]
            offsets=[pos for _,pos in cues]+[None]
            lines=[stop['text'][start:end].strip() for start,end in zip(offsets,offsets[1:])]
            assert ' '.join(lines)==stop['text'] and max(map(len,lines))<=52
            assert all(b[0]-a[0]>.75 for a,b in zip(cues,cues[1:]))
        projects=json.loads(re.search(r'id="data">(.*?)</script>',first[Path("index.html")].decode())[1])
        assert catalog["projects"].keys()==projects.keys()
        for key,record in projects.items():
            for field in ("idea","measured"):
                assert catalog["projects"][key][field]==record[field]
                assert facts.count(json.dumps(record[field],ensure_ascii=False))==1,(record["title"],field)
        print(f"PASS {len(outputs)} repeatable outputs, {len(projects)} projects, {len(facts)} public profile and project characters")

if __name__=="__main__":
    test_repeatable()
