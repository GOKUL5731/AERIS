"""Compare local CPU decoders on identical synthetic clips without microphone access."""
import io
import os
from pathlib import Path
import sys
from statistics import median
from time import perf_counter
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import live_listen as listen
from backend.live_voice import render
if "--gpu" in sys.argv:
    lib=Path(sys.prefix)/"Lib/site-packages/torch/lib"
    os.environ["PATH"]=str(lib)+os.pathsep+os.environ["PATH"]
    dll=os.add_dll_directory(str(lib))
from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio

def run():
    clips=[]
    for line in ("Mira, stop.", "Kai, pause.", "Mira, stop talking.", "Kai, stop speaking.",
                 "Mira, stop listening.", "I can open Chrome for you.", "Mira, what is a profile?",
                 "Kai, open Chrome.", "Aeris, open Calculator and add five plus ten.",
                 "Kai, don't open Chrome.", "Mira, Chrome open pannu."):
        lang="tanglish" if "pannu" in line else "english"
        data,_=render(SimpleNamespace(text=line,person="man",mood="warm",language=lang),False)
        clips.append((decode_audio(io.BytesIO(data)),lang))
    gpu="--gpu" in sys.argv
    for size in (("base","small") if gpu else ("tiny","base","small")):
        path=listen.MODEL.with_name("whisper-"+size)
        model=(WhisperModel(str(path),device="cuda",compute_type="int8_float16",local_files_only=True)
               if gpu else listen.recognizer(path))
        for short in ((False,) if gpu else (True,False)):
            times=[]
            for samples,lang in [clips[0]]+clips:
                start=perf_counter()
                words=listen.decode(samples,"auto" if (short or "--auto" in sys.argv) and lang=="english" else lang,short,lambda *args:model)
                times.append(perf_counter()-start)
                print(ascii(words),listen.interruption_result(words,commands=True)["action"])
            print(size,short,round(median(times[1:])*1000),"ms",flush=True)

if __name__=="__main__":
    run()

