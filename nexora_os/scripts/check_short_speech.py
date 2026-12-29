"""Time real synthetic speech through the local recognizer and interrupt router.

No microphone access, desktop actions or network services are needed.
"""
from statistics import median
from time import perf_counter
from check_command_audio import samples
from backend import calculator_action, live_language, live_listen, live_skills, voice_acceleration


def classify(words):
    """Check the parsed target and operands too, without dispatching the plan."""
    result = live_listen.interruption_result(words, commands=True)
    if result["action"] != "command":
        return result["action"]
    text = live_language.action_request(result["text"])
    calc = calculator_action.parse(text)
    if calc:
        return " ".join(calc)
    steps = live_skills.plan(live_language.normalize_command(text))
    return " | ".join(f"{step.kind} {step.value}" for step in steps)


CASES = (
    ("Mira, stop.", "stop_speech"),
    ("Kai, pause.", "pause_speech"),
    ("Mira, stop talking.", "stop_speech"),
    ("Kai, stop speaking.", "stop_speech"),
    ("Mira, stop listening.", "end_talk"),
    ("I can open Chrome for you.", ""),
    ("Mira, what is a profile?", "question"),
    ("Kai, open Chrome.", "open chrome"),
    ("Aeris, open Calculator and add five plus ten.", "calculate 5+10"),
    ("Kai, don't open Chrome.", ""),
    ("Mira, Chrome open pannu.", "open chrome"),
    ("Mira, open Notepad.", "open notepad"),
    ("Kai, what is on my screen?", "question"),
    ("Mira, do not open Notepad.", ""),
    ("Mira, pause.", "pause_speech"),
)


def main():
    clips = []
    for line, expected in CASES:
        lang = "tanglish" if "pannu" in line else "english"
        clips.append((line, samples(line, lang), "auto" if lang == "english" else lang, expected))
    misses = 0
    try:
        for short in (False, True):
            times = []
            for i, (line, audio, language, expected) in enumerate([clips[0], *clips]):
                start = perf_counter()
                words = live_listen.transcribe(audio, language, short=short)
                action = classify(words)
                ms = round((perf_counter() - start) * 1000)
                if not i:
                    print("Warm-up", live_listen.last_device, ms, "ms", flush=True)
                    continue
                times.append(ms)
                misses += action != expected
                print("PASS" if action == expected else "MISS", live_listen.last_device,
                      ms, line, "=>", ascii(words), action, flush=True)
            print("Interrupt" if short else "Standard", "median", median(times), "ms", flush=True)
    finally:
        voice_acceleration.worker.close()
    if misses:
        raise SystemExit(f"{misses} routing mismatches")


if __name__ == "__main__":
    main()
