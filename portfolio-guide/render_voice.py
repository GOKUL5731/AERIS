from pathlib import Path
import json, re, sys, subprocess, shutil
import imageio_ffmpeg, numpy as np
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base.parent/'nexora_os'))
from backend.live_voice import engine
model=engine()
voice=.8*model.get_voice_style('am_michael')+.2*model.get_voice_style('am_onyx')
ff=imageio_ffmpeg.get_ffmpeg_exe()
stops=json.loads(re.search(r'const stops=(.*)',(base/'try-v1/guided-work.js').read_text(encoding='utf8'))[1])
texts={('intro' if i==0 else s['key']):s['text'] for i,s in enumerate(stops)}
fb={'intro','aeris','analyticsql','click2fix','college-mgmt','nexora-os','face-recognition','ml-playground'}
for k,line in re.findall(r'^clips.set\("work-(.*?)",(".*")\)',(base.parent/'nexora_os/cloud/companion/portfolio.js').read_text(encoding='utf8'),re.M):
    if k not in texts:texts[k]=json.loads(line)
for k,text in texts.items():
    if '--intro-only' in sys.argv and k!='intro':continue
    path=base/'narration-v3'/(k+'.mp3')
    path.parent.mkdir(exist_ok=True)
    text=text.replace('Aeris','Airis').replace('Gokul','Gokul').replace('ACOS','A cos').replace('’',"'").replace('ML ','M L ')
    audio,rate=model.create(text,voice=voice,speed=1.02,lang='en-us')
    assert np.isfinite(audio).all() and np.std(audio)>.007 and 2<len(audio)/rate<38
    subprocess.run([ff,'-loglevel','error','-y','-f','f32le','-ar',str(rate),'-ac','1','-i','pipe:0','-af','loudnorm=I=-16:TP=-1.5:LRA=9','-ar','24000','-b:a','72k',str(path)],input=audio.astype('<f4').tobytes(),check=True)
    if k in fb:
        dst=base/'firebase/public/narration-v3'/path.name
        dst.parent.mkdir(exist_ok=True)
        shutil.copyfile(path,dst)
    print(k,round(len(audio)/rate,1),flush=True)
assert fb<=texts.keys()

