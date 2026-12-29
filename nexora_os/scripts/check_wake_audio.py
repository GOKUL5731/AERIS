"""Repeatable synthetic speech through the real local gate and recognizer, with no action execution."""
import re
import time
import numpy as np
from check_command_audio import samples
from backend import live_listen
from backend.speech_gate import SpeechGate, BLOCK, RATE

def captured(clip,level,noise,*,short=False):
    audio=np.pad(clip*level,(RATE,2*RATE))
    audio+=np.random.default_rng(120).normal(0,noise,len(audio)).astype("float32")
    gate=SpeechGate(short)
    for pos in range(0,len(audio)-BLOCK,BLOCK):
        if gate.feed(audio[pos:pos+BLOCK]):
            return gate.result()
    return []

if __name__=="__main__":
    failures = []
    for phrase in ("Mira.", "Kai.", "Aeris.", "Hey Mira.", "Mira, open Notepad.", "Kai, open Chrome.",
                   "Aeris, open calculator.", "Can you hear me?", "I was working on my notes."):
        clip=samples(phrase,"english")
        for level,noise in ((1,0),(.075,.0006),(.005,.00005)):
            data=captured(clip,level,noise)
            t=time.monotonic()
            heard=live_listen.transcribe(data,"auto") if len(data) else "<gate missed>"
            print(phrase,level,repr(heard),live_listen.last_device,round(time.monotonic()-t,2),flush=True)
            def words(line):
                return re.findall(r"\w+", line.casefold().removeprefix("hey"))
            if words(heard) != words(phrase):
                failures.append((phrase,level,heard))
    if failures:
        raise SystemExit(f"Unexpected transcripts: {failures}")
