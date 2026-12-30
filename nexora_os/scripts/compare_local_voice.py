"""Synthetic local speech comparison. Never records audio or executes decoded text."""
import os
import re
import sys
import time
import statistics
from pathlib import Path

def main():
    lib=Path(sys.prefix)/"Lib/site-packages/torch/lib"
    os.environ["PATH"]=str(lib)+os.pathsep+os.environ["PATH"]
    import onnxruntime
    import numpy as np
    from scripts.check_command_audio import samples
    from backend import live_listen
    cases=[
        ("Mira, open Notepad.", "english"),
        ("Aeris, click the preview button in Studio.", "english"),
        ("Kai, do not send this message.", "english"),
        ("Aeris, scroll down in Chrome.", "english"),
        ("Mira, type green in the color field.", "english"),
        ("Kai, calculate seventeen times twenty three.", "english"),
        ("Aeris, open my downloads folder.", "english"),
        ("Mira, draw a red circle on my screen.", "english"),
        ("Kai, read the second search result.", "english"),
        ("Aeris, please stop listening.", "english"),
        ("மீரா, குரோம் ஓபன் பண்ணு", "tanglish"),
        ("காய், கால்குலேட்டர் திறக்கவும்", "tanglish"),
        ("மீரா, கடைசி திருத்தத்தைக் காட்டு", "tanglish"),
    ]
    def normalize(s):
        return re.sub(r'[\s.,?!-]+','',s.lower())
    audio=[samples(line,lang) for line,lang in cases]
    with os.add_dll_directory(str(lib)):
        from faster_whisper import WhisperModel
        installed=[name for name in ("whisper-small","whisper-large-v3-turbo")
                   if (live_listen.MODEL.with_name(name)/"model.bin").is_file()]
        for name in sys.argv[1:] or installed:
            model=WhisperModel(str(live_listen.MODEL.with_name(name)),device="cuda",compute_type="int8_float16",local_files_only=True)
            for lang in ("english","tanglish"):
                times=[]
                hits=0
                for (line,language),clip in zip(cases,audio):
                    if language!=lang:continue
                    start=time.perf_counter()
                    words=live_listen.decode(clip,language,False,lambda:model)
                    times.append(time.perf_counter()-start)
                    matches=normalize(words)==normalize(line)
                    hits+=int(matches)
                    if not matches:print(name,repr(line),"->",repr(words),flush=True)
                print(name,lang,hits,len(times),round(statistics.median(times),3),flush=True)
            del model

if __name__=="__main__":
    main()
