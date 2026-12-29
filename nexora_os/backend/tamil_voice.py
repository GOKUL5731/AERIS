"""Tamil speech adapter for Sulabh Katiyar's Indic Tiny TTS (CC BY 4.0).
https://huggingface.co/sulabhkatiyar/indic-tiny-tts-tamil
Uses the published encoder, conditional flow and Vocos ONNX tensors.
"""

from functools import lru_cache
import gzip
import json
from pathlib import Path
import re
import unicodedata

import numpy as np

ROOT = Path(__file__).resolve().parents[1] / "models/speech/indic-tamil"

# Spoken Chennai Tamil and common code switches. Prefer spoken forms over literal English phonetics.
WORDS = """aeris ஏரிஸ்
mira மீரா
kai கை
gokul கோகுல்
vanakkam வணக்கம்
vanakam வணக்கம்
vanakkkam வணக்கம்
naan நான்
nan நான்
unga உங்க
ungalukku உங்களுக்கு
ungaloda உங்களோட
un உன்
unnoda உன்னோட
unakku உனக்கு
nee நீ
neenga நீங்க
neengal நீங்கள்
nalla நல்லா
nallaa நல்லா
eppadi எப்படி
epdi எப்படி
epadi எப்படி
eppadiyum எப்படியும்
enna என்ன
ennoda என்னோட
enakku எனக்கு
ennaku எனக்கு
irukken இருக்கேன்
iruken இருக்கேன்
irukku இருக்கு
iruku இருக்கு
irukka இருக்க
irukkiya இருக்கியா
irukeenga இருக்கீங்க
irukkeenga இருக்கீங்க
irukkinga இருக்கீங்க
irukkingala இருக்கீங்களா
irukkurom இருக்கோம்
irukkum இருக்கும்
illai இல்லை
illa இல்ல
nandri நன்றி
udhavalaam உதவலாம்
udavi உதவி
venum வேணும்
vendum வேண்டும்
venuma வேணுமா
venam வேணாம்
vendam வேண்டாம்
seri சரி
sari சரி
sollu சொல்லு
sollunga சொல்லுங்க
sollava சொல்லவா
solluren சொல்றேன்
sollren சொல்றேன்
sollunga சொல்லுங்க
paakalam பாக்கலாம்
paakalaam பாக்கலாம்
paaka பாக்க
paathukalaam பாத்துக்கலாம்
kaattava காட்டவா
kaattattuma காட்டட்டுமா
pesalaam பேசலாம்
pesalam பேசலாம்
pesanum பேசணும்
pesunga பேசுங்க
pesu பேசு
pesa பேச
kekkuren கேக்குறேன்
mudiyum முடியும்
mudiyuma முடியுமா
mudinja முடிஞ்சா
mudichiten முடிச்சிட்டேன்
mudichitten முடிச்சிட்டேன்
mudichachu முடிச்சாச்சு
mudikkalaam முடிக்கலாம்
mudiyala முடியல
iruntha இருந்தா
irundha இருந்தா
pannu பண்ணு
pannunga பண்ணுங்க
pannalaam பண்ணலாம்
pannalam பண்ணலாம்
pannattuma பண்ணட்டுமா
panniten பண்ணிட்டேன்
pannitten பண்ணிட்டேன்
pannanum பண்ணணும்
pannren பண்றேன்
panren பண்றேன்
panni பண்ணி
panna பண்ண
pannirukken பண்ணிருக்கேன்
pannitu பண்ணிட்டு
pannunga பண்ணுங்க
velai வேலை
vela வேலை
saptiya சாப்பிட்டியா
saaptiya சாப்பிட்டியா
saptingala சாப்பிட்டீங்களா
konjam கொஞ்சம்
romba ரொம்ப
kashtama கஷ்டமா
kavalai கவலை
padatha படாத
padathe படாதே
edhukku எதுக்கு
edukka எடுக்க
eduthukkalaam எடுத்துக்கலாம்
eduthukalam எடுத்துக்கலாம்
vishayam விஷயம்
aachu ஆச்சு
inniku இன்னிக்கு
innaiku இன்னைக்கு
indha இந்த
intha இந்த
ithu இது
idhu இது
athu அது
adhu அது
oru ஒரு
endha எந்த
entha எந்த
ipo இப்போ
ippo இப்போ
ippa இப்ப
appuram அப்புறம்
apram அப்புறம்
aduthu அடுத்து
naalaikku நாளைக்கு
naalaiku நாளைக்கு
naalai நாளை
matrum மற்றும்
vekkava வெக்கவா
vachuten வச்சுட்டேன்
theriyudhu தெரியுது
theriyala தெரியல
nanba நண்பா
machi மச்சி
sema செம
sandhosham சந்தோஷம்
vaanga வாங்க
thala தல
ama ஆமா
aama ஆமா
thaan தான்
dhaan தான்
naanthan நான்தான்
namba நம்ம
namma நம்ம
arambikkalaam ஆரம்பிக்கலாம்
aarambikkalaam ஆரம்பிக்கலாம்
la ல
ku க்கு
kku க்கு
um உம்
na னா
aa ஆ
a அ
tanglish தங்கிலிஷ்
thanglish தங்கிலிஷ்
help ஹெல்ப்
plan பிளான்
break பிரேக்
tasks டாஸ்க்ஸ்
reminder ரிமைண்டர்
reminders ரிமைண்டர்ஸ்
minutes மினிட்ஸ்
focus ஃபோகஸ்
project ப்ராஜெக்ட்
file ஃபைல்
files ஃபைல்ஸ்
ready ரெடி
camera கேமரா
assistant அசிஸ்டன்ட்
wifi வைஃபை
bluetooth ப்ளூடூத்
ai ஏஐ
pdf பி டி எஃப்
ok ஓகே
super சூப்பர்
hello ஹலோ
hi ஹாய்
voice வாய்ஸ்
happy ஹேப்பி
konjama கொஞ்சமா
padikkalaam படிக்கலாம்
vaazhthukkal வாழ்த்துக்கள்
pora போற
poreenga போறீங்க
celebrate செலிப்ரேட்
anga அங்க
irundhu இருந்து
mudhalla முதல்ல
mukkiyamaana முக்கியமான
subject சப்ஜெக்ட்
details டீடெயில்ஸ்
screen ஸ்க்ரீன்
save சேவ்
relax ரிலாக்ஸ்
report ரிப்போர்ட்
kaattunga காட்டுங்க
ennaachu என்னாச்சு
kaatturen காட்டுறேன்
padikkala படிக்கல
bayama பயமா
irukkum இருக்கும்
pannalaama பண்ணலாமா
great கிரேட்
settings செட்டிங்ஸ்
brightness பிரைட்னஸ்
volume வால்யூம்
muted மியூட்டில்
unmuted மியூட் நீக்கப்பட்டது
percent சதவீதம்
maathitten மாத்திட்டேன்
train ரயில்
ticket டிக்கெட்
number நம்பர்
kelambum கிளம்பும்
rupees ரூபாய்
seat சீட்
waitlist வெயிட்டிங் லிஸ்ட்
confirmed கன்ஃபர்மான
book புக்
pannala பண்ணல
innum இன்னும்
ku க்கு
one ஒன்
two டூ
three த்ரீ
four ஃபோர்
five ஃபைவ்
twenty ட்வென்டி"""
COMMON = dict(line.split(" ", 1) for line in WORDS.splitlines())


@lru_cache(maxsize=1)
def lexicon():
    with gzip.open(
        ROOT / "indic_tiny_tts/textnorm/_translit/lexicon/ta.tsv.gz", "rt", encoding="utf8"
    ) as stream:
        words = {line.split("\t")[0]: line.split("\t")[1] for line in stream if not line.startswith("#")}
    return {**words, **COMMON}


def quantity(n):
    """Tamil counts for fares and measurements, preserving digit spelling for identifiers."""
    if n<20:
        return ("பூஜ்ஜியம் ஒன்று இரண்டு மூன்று நான்கு ஐந்து ஆறு ஏழு எட்டு ஒன்பது பத்து பதினொன்று பன்னிரண்டு "
                "பதின்மூன்று பதினான்கு பதினைந்து பதினாறு பதினேழு பதினெட்டு பத்தொன்பது").split()[n]
    if n<100:
        tens=("இருபது முப்பது நாற்பது ஐம்பது அறுபது எழுபது எண்பது தொண்ணூறு").split()[n//10-2]
        return tens if n%10==0 else tens[:-1]+("்று " if n>=90 else "்து ")+quantity(n%10)
    if n<1000:
        hundreds="நூறு இருநூறு முந்நூறு நானூறு ஐந்நூறு அறுநூறு எழுநூறு எண்ணூறு தொள்ளாயிரம்".split()[n//100-1]
        if n%100==0:
            return hundreds
        stem=hundreds[:-1]+"்று" if n<900 else "தொள்ளாயிரத்து"
        return stem+" "+quantity(n%100)
    thousands=("" if n<2000 else quantity(n//1000)+" ")
    return thousands+("ஆயிரம்" if n%1000==0 else "ஆயிரத்து "+quantity(n%1000))


def tamil_script(text):
    words = lexicon()
    text = re.sub(r"(?<![\d.,])\b([0-9]{1,5})\s+(?=rupees\b|percent\b|மணி|நிமிட)",
                  lambda m:quantity(int(m[1]))+" ",text.lower())
    text = re.sub(r"\b25\b", "இருபத்தி அஞ்சு", text)

    def replace(match):
        value = match[0]
        if value.isdigit():
            return " ".join(
                "பூஜ்ஜியம் ஒன்னு ரெண்டு மூணு நாலு அஞ்சு ஆறு ஏழு எட்டு ஒன்பது".split()[int(d)] for d in value
            )
        return words.get(value) or sound_out(value)

    return unicodedata.normalize("NFC", re.sub(r"[a-z]+|[0-9]+", replace, text))


def sound_out(word):
    vowels = {
        "aa": ("ஆ", "ா"),
        "ee": ("ஈ", "ீ"),
        "oo": ("ஊ", "ூ"),
        "ai": ("ஐ", "ை"),
        "au": ("ஔ", "ௌ"),
        "a": ("அ", ""),
        "i": ("இ", "ி"),
        "u": ("உ", "ு"),
        "e": ("எ", "ெ"),
        "o": ("ஒ", "ொ"),
    }
    bases = {
        "zh": "ழ",
        "th": "த",
        "dh": "த",
        "ng": "ங",
        "ch": "ச",
        "sh": "ஷ",
        "ph": "ஃப",
        "kh": "க",
        "k": "க",
        "g": "க",
        "j": "ஜ",
        "s": "ஸ",
        "n": "ன",
        "d": "ட",
        "t": "ட",
        "p": "ப",
        "b": "ப",
        "r": "ர",
        "l": "ல",
        "m": "ம",
        "v": "வ",
        "w": "வ",
        "y": "ய",
        "h": "ஹ",
        "c": "க",
        "q": "க",
        "x": "க்ஸ",
        "z": "ஜ",
        "f": "ஃப",
    }
    tokens = re.findall(r"aa|ee|oo|ai|au|zh|th|dh|ng|ch|sh|ph|kh|.", word)
    out = ""
    for i, t in enumerate(tokens):
        if t in vowels:
            if not i or tokens[i - 1] in vowels:
                out += vowels[t][0]
        else:
            vowel = tokens[i + 1] if i + 1 < len(tokens) else ""
            out += ("ந" if t == "n" and not i else bases.get(t, "")) + vowels.get(vowel, ("", "்"))[1]
    return out


@lru_cache(maxsize=1)
def sessions():
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 3
    opts.inter_op_num_threads = 1
    return tuple(
        ort.InferenceSession(str(ROOT / "onnx" / (name + ".onnx")), opts, providers=["CPUExecutionProvider"])
        for name in ("text_encoder", "flow_decoder", "vocoder")
    )


def synth(text, person, speed):
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf8"))
    encoder, decoder, vocoder = sessions()
    vocab = {s[2:]: i for i, s in enumerate(cfg["vocab"]["symbols"]) if s.startswith("c:")}
    sentence = tamil_script(text)
    ids = [0]
    for ch in sentence:
        if ch in vocab:
            ids.extend((vocab[ch], 0))
    if not 5 <= len(ids) <= 2048:
        raise ValueError("Unsupported Tamil sentence")
    voice = "ta_F" if person == "woman" else "ta_M"
    codes = cfg["ids"]
    params = {
        "tokens": [ids],
        "token_lengths": [len(ids)],
        "language": [codes["language"]],
        "speaker": [codes["speakers"][voice]],
        "style": [codes["styles"]["read"]],
    }
    features, log_durations, cond = encoder.run(
        None, {k: np.asarray(v, dtype="int64") for k, v in params.items()}
    )
    settings = cfg["synthesis"]
    widths = np.ceil(np.exp(log_durations.ravel())) * settings["length_scale"][voice] / speed
    end = np.cumsum(widths, dtype=np.float64)
    frames = int(end[-1])
    if not 2 <= frames <= 4200:
        raise ValueError("Unsupported speech duration")
    indices = np.arange(frames + frames % 2)
    mask = (indices < frames).astype("float32")[None, None, :]
    mu = features[:, :, np.minimum(np.searchsorted(end, indices, side="right"), len(ids) - 1)] * mask
    x = np.random.default_rng().standard_normal(mu.shape, dtype=np.float32) * np.float32(
        settings["temperature"]
    )
    steps = settings["n_timesteps"]
    for i in range(steps):
        (delta,) = decoder.run(
            None, {"x": x, "mask": mask, "mu": mu, "cond": cond, "t": np.array([i / steps], dtype="float32")}
        )
        x += delta / steps
    mean, std = cfg["mel_stats"]
    real, imag = vocoder.run(None, {"mel": x[:, :, :frames] * std + mean})
    size, hop = 1024, 256
    window = np.hanning(size + 1)[:-1]
    chunks = np.fft.irfft((real[0] + 1j * imag[0]).T, n=size) * window
    audio = np.zeros((len(chunks) - 1) * hop + size)
    power = np.zeros_like(audio)
    for i, chunk in enumerate(chunks):
        start = hop * i
        audio[start : start + size] += chunk
        power[start : start + size] += window**2
    return (audio[512:-512] / np.maximum(power[512:-512], 1e-7)).astype("float32"), 24000
