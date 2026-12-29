"""An optional isolated CUDA voice. Never import a second ONNX runtime into the host."""
import atexit
import base64
import io
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import wave

ROOT=Path(__file__).resolve().parents[1]
LIB=Path(sys.prefix)/"Lib/site-packages/torch/lib"
RUNTIME=Path(sys.prefix)/"aeris-speech-gpu"
MAX_REPLY=4_000_000
if __name__=="__main__":
    sys.path[:0]=[str(RUNTIME),str(ROOT)]
from backend import voice_acceleration as accel


def enabled():
    return (os.name=="nt" and os.environ.get("AERIS_TTS_DEVICE","auto").lower()!="cpu"
            and (RUNTIME/"onnxruntime/capi/onnxruntime_providers_cuda.dll").is_file()
            and (LIB/"cudnn64_9.dll").is_file())


def validate(reply):
    data=base64.b64decode(reply,validate=True)
    with wave.open(io.BytesIO(data)) as stream:
        count=stream.getnframes()
        if (stream.getnchannels()!=1 or stream.getsampwidth()!=2 or stream.getframerate()!=24000
                or not 1200<=count<=1440000 or len(stream.readframes(count))!=count*2):
            raise ValueError("Invalid voice waveform")
    if not any(data[44:]):
        raise ValueError("Silent voice waveform")
    return data


class SpeechWorker(accel.VoiceWorker):
    idle_seconds=90

    def __init__(self):
        super().__init__()
        self.starting=threading.Lock()
        self.last_check=0

    def _ensure(self):
        if not enabled() or time.monotonic()<self.retry_after:
            return False
        if self.child is None:
            from backend import model_budget
            # Leave room for the speech recognizer if it has not started yet.
            reserve=768 if accel.worker.child or os.getenv("AERIS_ASR_DEVICE","").lower()=="cpu" else 1550
            if not model_budget.room(3584,1024) or accel.free_mib()<reserve:
                self.retry_after=time.monotonic()+30
                return False
            self.child=subprocess.Popen(
                [sys.executable,"-I","-u",str(Path(__file__).resolve())],
                cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW)
            if self._exchange(b"{}\n",timeout=24)!="ready":
                raise ValueError("Voice model unavailable")
            self.last_check=time.monotonic()
        return True

    def warm_async(self):
        if self.child is not None or not enabled() or time.monotonic()<self.retry_after:
            return
        if not self.starting.acquire(False):
            return
        def warm():
            try:
                with self.lock:
                    try:
                        if self._ensure():
                            self._arm()
                    except (OSError,ValueError,subprocess.SubprocessError,queue.Empty):
                        self._close(failed=True)
                        self.retry_after=time.monotonic()+60
            finally:
                self.starting.release()
        threading.Thread(target=warm,daemon=True,name="aeris-voice-gpu").start()

    def audio(self,body):
        if not enabled():
            return
        if self.child is None:
            self.warm_async()
            return
        if not self.lock.acquire(False):
            return
        try:
            if self.child is None:
                return
            if time.monotonic()-self.last_check>8:
                if accel.free_mib()<300:
                    self._close()
                    self.retry_after=time.monotonic()+30
                    return
                self.last_check=time.monotonic()
            packet=(body.model_dump_json()+"\n").encode("utf8")
            reply=self._exchange(packet,limit=MAX_REPLY,timeout=6)
            result=validate(reply)
            self._arm()
            return result
        except (OSError,ValueError,subprocess.SubprocessError,queue.Empty,EOFError,wave.Error):
            self.retry_after=time.monotonic()+60
            self._close(failed=True)
        finally:
            self.lock.release()


def serve():
    os.environ["PATH"]=str(LIB)+os.pathsep+os.environ["PATH"]
    with os.add_dll_directory(str(LIB)):
        import onnxruntime as ort
        from kokoro_onnx import Kokoro
        from backend import live_voice as voice
        if not Path(ort.__file__).resolve().is_relative_to(RUNTIME.resolve()):
            return
        options=ort.SessionOptions()
        options.log_severity_level=3
        options.intra_op_num_threads=4
        gpu=dict(device_id=0,gpu_mem_limit=512*1024**2,arena_extend_strategy="kSameAsRequested",
                 cudnn_conv_algo_search="HEURISTIC",cudnn_conv_use_max_workspace="0",use_tf32="0")
        session=ort.InferenceSession(str(voice.MODELS/"kokoro-v1.0.cpu.onnx"),options,
                                     providers=[("CUDAExecutionProvider",gpu),"CPUExecutionProvider"])
        if session.get_providers()[0]!="CUDAExecutionProvider":
            return
        session.disable_fallback()
        model=Kokoro.from_session(session,str(voice.MODELS/"voices-v1.0.bin"))
        # Each utterance has a different sequence length. Free unused arena blocks
        # after inference so earlier shapes do not crowd out the next sentence.
        options_run=ort.RunOptions()
        options_run.add_run_config_entry("memory.enable_memory_arena_shrinkage","gpu:0")
        class VoiceSession:
            def run(self,names,inputs):
                return session.run(names,inputs,options_run)
        model.sess=VoiceSession()
        voice.engine=lambda:model
        if sys.stdin.buffer.readline(32)!=b"{}\n":
            return
        voice.render(voice.Speech(text="Hello, how can I help?",language="english"),False)
        print('"ready"',flush=True)
        while packet:=sys.stdin.buffer.readline(8192):
            request=voice.Speech.model_validate_json(packet)
            data,kind=voice.render(request,False)
            if kind!="neural":
                return
            print(json.dumps(base64.b64encode(data).decode("ascii")),flush=True)


if __name__=="__main__":
    serve()
else:
    worker=SpeechWorker()
    atexit.register(worker.close)
