"""Offline synthetic speech to field intent. No microphone or application input."""
from check_wake_audio import captured, samples, live_listen
from backend.control_context import answer


def main():
    failures=[]
    for line,expected in [
        ("Kai, the value is Central Library.",("answer","Central Library")),
        ("Mira, the value is London.",("answer","London")),
        ("Aeris, the text is New York.",("answer","New York")),
        ("Mira, cancel.",("cancel","")),
        ("The value is Oxford.",None),
    ]:
        audio=captured(samples(line,"english"),.075,.0006,short=True)
        words=live_listen.recognize(audio,"auto",True,live_listen.recognizer) if len(audio) else ""
        intent=live_listen.interruption_result(words,field=True)
        actual=answer(intent["text"],spoken=True) if intent["action"]=="field_answer" else None
        print(repr(words),actual,flush=True)
        if actual!=expected or not len(audio):
            failures.append((line,expected,actual))
    if failures:
        raise SystemExit(str(failures))


if __name__=="__main__":
    main()
