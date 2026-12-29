"""Exercise the installed speech engines and phone audio transport without opening a microphone."""
from pathlib import Path
import base64
import io
import re
import sys
import wave

import av
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.live_voice import Speech,synthesize
from backend.mobile_voice import compress,recognize


def pcm(response):
    with wave.open(io.BytesIO(response.body)) as wav:
        samples=np.frombuffer(wav.readframes(wav.getnframes()),dtype="<i2")
        values=np.interp(np.arange(0,len(samples),wav.getframerate()/16000),np.arange(len(samples)),samples)
        padded=np.pad(values.astype("<i2"),(4000,6500))
        return base64.b64encode(padded.tobytes()).decode("ascii")


def normalize(text):
    return " ".join(re.findall("[a-z0-9]+",text.lower()))


for voice in ("woman","man"):
    for language,phrase,engine in [
        ("english","The routine finished on Windows.","neural"),
        ("tanglish","Windowsல routine முடிஞ்சிடுச்சு.","tamil-neural"),
    ]:
        sound=synthesize(Speech(text=phrase,language=language,person=voice,mood="focused"),True)
        assert sound.headers["X-Voice"]==engine
        data=base64.b64decode(compress(sound.body))
        with av.open(io.BytesIO(data)) as audio:
            frames=np.concatenate([frame.to_ndarray().flatten() for frame in audio.decode(audio=0)])
        rms=float(np.sqrt(np.mean(frames**2)))
        assert frames.size>12000 and .02<rms<.35 and np.max(np.abs(frames))<1
        print("PASS",voice,engine,round(frames.size/24000,2),"seconds",round(rms,3),"RMS")
    for phrase in ("Mira, run my weekly review routine.","Kai, run routine weekly review.","Did it finish?"):
        clip=synthesize(Speech(text=phrase,person=voice,language="english"),True)
        heard=recognize(dict(pcm=pcm(clip),language="english"))
        assert normalize(heard)==normalize(phrase),(phrase,ascii(heard))
        print("PASS",voice,phrase)
