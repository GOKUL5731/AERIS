"""Run explicitly with the optional GPU runtime. No microphone or speaker is opened."""
import io
from pathlib import Path
import sys
import time
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend import speech_cuda, live_voice
from faster_whisper.audio import decode_audio


def check():
    worker=speech_cuda.worker
    assert speech_cuda.enabled(), "Optional GPU runtime unavailable"
    worker.warm_async()
    assert worker.starting.acquire(timeout=30)
    worker.starting.release()
    assert worker.child is not None,"Insufficient free GPU memory or runtime unavailable"
    lines=[
        ("Hi, I am Mira. What would you like to work on today?","woman","bright"),
        ("Hey, I am Kai. I am ready whenever you are.","man","warm"),
        ("The answer is forty five.","man","focused"),
        ("I am here to help you review your work and get organized for the day.","woman","calm"),
        ("This longer reply gives you an overview of the project and explains which tests were completed, "
         "which tasks need more work, and what we can try next.","man","focused"),
    ]
    try:
        for text,person,mood in lines*2:
            start=time.perf_counter()
            response=live_voice.synthesize(live_voice.Speech(text=text,person=person,mood=mood,language="english"),False)
            assert response.headers["X-Voice"]=="neural-cuda"
            samples=decode_audio(io.BytesIO(response.body))
            assert np.isfinite(samples).all() and np.std(samples)>.002 and np.mean(np.abs(samples)>.99)<.02
            print(person,mood,round(time.perf_counter()-start,3),flush=True)
        worker.child.kill()
        worker.child.wait(timeout=5)
        answer=live_voice.synthesize(live_voice.Speech(text="The connection is ready."),False)
        assert answer.headers["X-Voice"]=="neural"
        print("PASS recovered with CPU after test worker exit")
    finally:
        worker.close()


if __name__=="__main__":
    check()
