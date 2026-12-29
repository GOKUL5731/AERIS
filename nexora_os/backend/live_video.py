"""Local MP4 editor. Decoded media and captions are evidence, never commands."""
from dataclasses import asdict, dataclass
from functools import lru_cache
import json
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import time

import numpy as np

LIBRARY = Path.home()/"Videos"/"Aeris"
WIDTH,HEIGHT=128,72
MAX_DURATION=3600


@dataclass
class Scene:
    start: float
    end: float
    motion: float
    light: float
    contrast: float
    saturation: float
    sound: float
    speech: str = ""
    description: str = ""


def probe(path):
    import av
    with av.open(str(path),format="mov",options={"protocol_whitelist":"file"}) as media:
        video=next((v for v in media.streams.video if v.width and v.height),None)
        if video is None or video.width*video.height>4096*2304:
            raise ValueError("Select an MP4 with a video stream up to 4K.")
        duration=float(video.duration*video.time_base if video.duration else (media.duration or 0)/av.time_base)
        if not .8<=duration<=MAX_DURATION:
            raise ValueError("Select a video between one second and one hour.")
        return duration,bool(media.streams.audio)


def ffmpeg(args,stop,timeout):
    import imageio_ffmpeg
    cmd=[imageio_ffmpeg.get_ffmpeg_exe(),"-nostdin","-v","error","-n",*map(str,args)]
    with tempfile.TemporaryFile() as errors:
        proc=subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stderr=errors,
                              creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        started=time.monotonic()
        try:
            while proc.poll() is None:
                stop()
                if time.monotonic()-started>timeout:
                    raise TimeoutError("Video operation timed out")
                time.sleep(.15)
            if proc.returncode:
                errors.seek(0)
                raise ValueError("FFmpeg failed. "+errors.read(260).decode(errors="replace"))
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def media_input(path):
    return ["-protocol_whitelist","file","-format_whitelist","mov","-f","mov","-i",path]


def sample(source,tmp,duration,audio,stop):
    raw=tmp/"samples.rgb"
    pcm=tmp/"audio.pcm"
    args=media_input(source)+["-t",duration,"-map","0:v:0","-vf",
        f"fps=2,scale={WIDTH}:{HEIGHT}:flags=area","-pix_fmt","rgb24","-f","rawvideo",raw]
    if audio:
        args+=["-map","0:a:0","-t",duration,"-ac","1","-ar","16000","-f","s16le",pcm]
    ffmpeg(args,stop,max(100,duration*2))
    frames=np.fromfile(raw,dtype=np.uint8).reshape(-1,HEIGHT,WIDTH,3)
    if not len(frames):
        raise ValueError("No usable frames")
    samples=np.fromfile(pcm,dtype="<i2") if audio else None
    return frames,samples


def measurements(frames,samples):
    previous=None
    rows=[]
    for i,frame in enumerate(frames):
        rgb=frame.astype(np.float32)/255
        gray=rgb@np.array([.299,.587,.114],dtype=np.float32)
        delta=0 if previous is None else np.abs(rgb-previous).mean()
        previous=rgb
        sound=0.
        if samples is not None:
            part=samples[i*8000:(i+1)*8000].astype(np.float32)/32768
            if len(part):
                sound=np.sqrt(np.mean(part*part))
        rows.append((delta,gray.mean(),gray.std(),np.ptp(rgb,axis=2).mean(),sound))
    return np.array(rows,dtype=float)


def segment(rows,duration):
    # Half-second samples. Detect visual changes and quiet black leaders.
    blank=(rows[:,1]<.04)&(rows[:,2]<.04)&(rows[:,4]<.006)
    bounds=[0]
    for i in range(1,len(rows)):
        if (blank[i]!=blank[i-1] or (i-bounds[-1]>=2 and
            (rows[i,0]>.085 or i-bounds[-1]>=24))):
            bounds.append(i)
    bounds.append(len(rows))
    scenes=[]
    for a,b in zip(bounds,bounds[1:]):
        values=rows[a:b].mean(axis=0)
        values[0]=rows[a+1:b,0].mean() if b>a+1 else 0
        scenes.append(Scene(a/2,b/2 if b<len(rows) else duration,*map(float,values)))
    return scenes


def transcribe(samples,stop):
    from backend.live_listen import MODEL,recognizer
    if samples is None:
        return [],"No audio track"
    if not (MODEL/"model.bin").is_file():
        return [],"Whisper model unavailable"
    words=[]
    try:
        for i in range(0,len(samples),16000*90):
            stop()
            audio=samples[i:i+16000*90].astype(np.float32)/32768
            if len(audio)<4000 or np.max(np.abs(audio))<.012:
                continue
            segments,_=recognizer().transcribe(audio,vad_filter=True,beam_size=2,temperature=0,
                                               condition_on_previous_text=False)
            for s in segments:
                stop()
                text=" ".join(s.text.split())
                if text and s.avg_logprob>-.9 and s.no_speech_prob<.5:
                    words.append((round(i/16000+s.start,3),round(i/16000+s.end,3),text))
    except (RuntimeError,ImportError,OSError,ValueError):
        return [],"Speech analysis unavailable"
    return words, "Local Whisper" if words else "No confident speech detected"


@lru_cache(maxsize=1)
def vision():
    from backend.providers.local_hf_vision import LocalHuggingFaceVisionProvider
    return LocalHuggingFaceVisionProvider()


def describe(frame):
    from PIL import Image
    task="<DETAILED_CAPTION>"
    result=vision()._florence_run(Image.fromarray(frame).convert("RGB"),task)
    return " ".join(result[task].split())[:360]


def annotate(scenes,frames,words,stop,caption):
    for s in scenes:
        s.speech=" ".join(t for a,b,t in words if a<s.end and b>s.start)[:500]
    visible=[s for s in scenes if s.light>.04 or s.contrast>.04]
    if not visible:
        return "No clear visual samples"
    candidates=np.linspace(0,len(visible)-1,min(len(visible),16),dtype=int)
    for index in candidates:
        stop()
        s=visible[index]
        frame=frames[min(len(frames)-1,int(s.start+s.end))]
        try:
            s.description=caption(frame)
        except (ImportError,RuntimeError,OSError,ValueError,KeyError,AttributeError,TypeError):
            return "Visual model unavailable. Used motion, light and audio."
    return f"Florence described {len(candidates)} sample frames"


def importance(s,topic):
    match=0
    if topic:
        tokens=set(re.findall(r"\w+",(s.description+" "+s.speech).casefold()))
        match=4*len(tokens & set(topic.casefold().split()))
    return (match+1.5*bool(s.speech)+min(.8,s.motion*5)+min(.6,s.sound*6)
            +min(.6,s.contrast*3)+.2*bool(s.description)-abs(s.light-.49))


def decide(scenes,request,duration):
    text=request.casefold()
    highlight=bool(re.search(r"\b(highlights?|reel|shorts?|montage|best moments?)\b",text))
    target=re.search(r"\b(\d{1,3})[ -]*(?:s|sec|seconds?)\b",text)
    budget=min(180,max(3,int(target[1]) if target else 30))
    topic=re.search(r"(?:about|featuring|focus on|showing) (.+)",text)
    theme=topic[1] if topic else ""
    keep=[s for s in scenes if s.speech or s.light>.04 or s.contrast>.04 or s.sound>.006]
    if not keep:
        keep=scenes
    begin,end=keep[0].start,keep[-1].end
    if end-begin<.8 or "full" in text or "no trim" in text:
        begin,end=0.,duration
    spans=[(begin,end)]
    if highlight and end-begin>budget:
        spans=[]
        left=float(budget)
        for s in sorted(keep,key=lambda item:importance(item,theme),reverse=True):
            if left<.8 or len(spans)>=12:
                break
            if s.end-s.start<.8:
                continue
            length=min(s.end-s.start,left)
            start=s.start if s.speech else (s.end+s.start-length)/2
            spans.append((start,start+length))
            left-=length
        spans.sort()
        if not spans:
            spans=[(begin,min(end,begin+budget))]
    merged=[]
    for a,b in spans:
        if merged and a-merged[-1][1]<.05:
            merged[-1]=(merged[-1][0],b)
        else:
            merged.append((a,b))
    style=next((v for v in ("cinematic","vibrant","monochrome","natural") if v in text),"auto")
    audio="mute" if re.search(r"\b(mute|muted|silent|without audio|remove audio)\b",text) else "normalize"
    return merged,style,audio


def grade(scenes,a,b,style):
    selected=[s for s in scenes if s.start<b and s.end>a]
    weights=[min(s.end,b)-max(s.start,a) for s in selected]
    def avg(field):
        return float(np.average([getattr(s,field) for s in selected],weights=weights))
    brightness=np.clip((.46-avg("light"))*.32,-.06,.10)
    contrast=1.12 if avg("contrast")<.18 else 1.025
    saturation=1.12 if avg("saturation")<.17 else 1.02
    if style=="vibrant":
        saturation=1.28
    if style=="cinematic":
        contrast,saturation=1.13,.87
    if style=="monochrome":
        saturation=0.
    if style=="natural":
        brightness,contrast,saturation=0,1,1
    filters=[f"eq=brightness={brightness:.3f}:contrast={contrast}:saturation={saturation}"]
    if style=="cinematic":
        filters.append("colorbalance=bs=.06:rh=.05")
    if style!="natural" and avg("light")<.30:
        filters.append("hqdn3d=2:1:3:2")
    return filters


def subtitles(words,spans):
    result=[]
    offset=0.
    for start,end in spans:
        for a,b,text in words:
            lo,hi=max(start,a),min(end,b)
            if hi-lo>=.15:
                result.append((lo-start+offset,hi-start+offset,text))
        offset+=end-start
    def stamp(t):
        secs,ms=divmod(round(t*1000),1000)
        mins,sec=divmod(secs,60)
        return f"{mins//60:02}:{mins%60:02}:{sec:02},{ms:03}"
    return "".join(f"{i}\n{stamp(a)} --> {stamp(b)}\n{text}\n\n"
                   for i,(a,b,text) in enumerate(result,1))


def encode(source,dest,spans,scenes,style,sound,stop):
    filters=[]
    plan=[]
    inputs=""
    for i,(start,end) in enumerate(spans):
        grade_fx=grade(scenes,start,end,style)
        plan.append({"in":start,"out":end,"effects":grade_fx})
        # Fades are short so they don't obscure the start of spoken clips.
        length=end-start
        fade=min(.25,length*.12)
        fx=[f"trim=start={start}:end={end}","setpts=PTS-STARTPTS",
            "scale=trunc(iw/2)*2:trunc(ih/2)*2",*grade_fx,
            f"fade=in:d={fade:.3f}",f"fade=out:st={length-fade:.3f}:d={fade:.3f}"]
        filters.append(f"[0:v:0]{','.join(fx)}[v{i}]")
        inputs+=f"[v{i}]"
        if sound:
            filters.append(f"[0:a:0]aresample=48000:async=1:first_pts=0,apad=whole_dur={end},"
                           f"atrim=start={start}:end={end},asetpts=PTS-STARTPTS,"
                           f"afade=in:d=0.05,afade=out:st={max(0,length-.05):.3f}:d=0.05[a{i}]")
            inputs+=f"[a{i}]"
    filters.append(f"{inputs}concat=n={len(spans)}:v=1:a={int(sound)}[v]"+("[mix]" if sound else ""))
    if sound:
        filters.append("[mix]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[a]")
    args=media_input(source)+["-filter_complex",";".join(filters),"-map","[v]"]
    if sound:
        args+=["-map","[a]","-c:a","aac","-b:a","160k"]
    args+=["-map_metadata","-1","-c:v","libx264","-crf","19","-preset","veryfast",
           "-pix_fmt","yuv420p","-movflags","+faststart","-abort_on","empty_output",dest]
    ffmpeg(args,stop,max(300,spans[-1][1]*5))
    return plan



def verify(path,expected,sound,stop):
    actual,audio=probe(path)
    if audio!=sound or abs(actual-expected)>max(.38,.01*expected):
        raise ValueError("The duration or audio check failed.")
    # Decode the entire file, including audio, before advertising a successful export.
    ffmpeg(["-xerror",*media_input(path),"-map","0:v:0","-map","0:a:0?","-f","null","-"],
           stop,max(90,expected*2))
    return round(actual,3)


def process(source,request,stop,*,destination=None,caption=describe,speech=transcribe):
    source=Path(source).resolve()
    if source.suffix.lower() not in (".mp4",".mov") or not source.is_file():
        raise ValueError("Choose a local MP4 or MOV video.")
    stop()
    duration,has_audio=probe(source)
    stats=source.stat()
    folder=Path(destination or source.parent)
    folder.mkdir(exist_ok=True,parents=True)
    editing=not re.match(r"^(?:analy[sz]e|understand|describe|explain|summari[sz]e|what)\b",request.strip(),re.I)
    base=source.stem[:64]+"-aeris-"+secrets.token_hex(5)
    with tempfile.TemporaryDirectory(dir=folder,prefix=".aeris-") as work:
        tmp=Path(work)
        frames,samples=sample(source,tmp,duration,has_audio,stop)
        rows=measurements(frames,samples)
        scenes=segment(rows,duration)
        words,speech_status=speech(samples,stop)
        visual_status=annotate(scenes,frames,words,stop,caption)
        del samples,frames
        stop()
        evidence={"input_seconds":duration,"visual_model":visual_status,"speech_model":speech_status,
                  "scenes":[asdict(s) for s in scenes],"transcript":words}
        summary=[f"{duration:.1f}s of footage. {visual_status}. {speech_status}."]
        summary.extend(f"{s.start:.1f}s · {s.description}" for s in [s for s in scenes if s.description][:3])
        if words:
            summary.append("Speech excerpt · "+" ".join(w[2] for w in words)[:260])
        outputs=[]
        if editing:
            spans,style,mode=decide(scenes,request,duration)
            sound=has_audio and mode!="mute"
            video=tmp/(base+".mp4")
            evidence["cuts"]=encode(source,video,spans,scenes,style,sound,stop)
            expected=sum(b-a for a,b in spans)
            actual=verify(video,expected,sound,stop)
            evidence.update(verified_seconds=actual,audio=mode if has_audio else "none",style=style)
            summary.insert(0,f"Verified {actual:.1f}s of edited video. {len(spans)} section(s), {style} color, fades"+
                           (" and normalized audio." if sound else " without audio."))
            outputs.append(video)
            captions=subtitles(words,spans)
            if captions and "no captions" not in request.lower():
                track=tmp/(base+".srt")
                track.write_text(captions,encoding="utf-8")
                outputs.append(track)
        if stats.st_mtime_ns!=source.stat().st_mtime_ns or stats.st_size!=source.stat().st_size:
            raise ValueError("The source changed during analysis. Try again.")
        report=tmp/(base+".json")
        report.write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding="utf-8")
        outputs.append(report)
        stop()
        final=[]
        for item in outputs:
            target=folder/item.name
            if target.exists():
                raise FileExistsError(target)
            item.rename(target)
            final.append(str(target))
        return {"reply":"\n".join(summary+final),"outputs":final,"analysis":evidence}
