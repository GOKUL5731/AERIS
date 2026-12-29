"""Parse only explicit local React UI tests, keeping quoted form data inert."""
import json
import re

_VERBS = r"(?:enter(?:ing)?|fill(?:ing)?|select(?:ing)?|check(?:ing)?|uncheck(?:ing)?|click(?:ing)?|look(?:ing)?|verify(?:ing)?)"
_SEPARATOR = re.compile(r"(?:,\s*(?:(?:and |then )+)?|\s+(?:and then|then|and)\s+)(?="+_VERBS+r"\s)",re.I)
_HINT = 'Try entering "Ada" in "Name", clicking "Save" and checking for "Saved".'


def parse_scenario(text):
    if not text:
        return ""
    if len(text)>1400 or not text.isprintable():
        raise ValueError("Keep the form test on one line under 1,400 characters.")
    quotes=[]
    def protect(match):
        quotes.append(match[1])
        return f"\x00{len(quotes)-1}\x00"
    safe = re.sub(r'"([^"]*)"',protect,text)
    if '"' in safe:
        raise ValueError("Close the double quotes in the form test.")
    def read(raw):
        raw=raw.strip()
        value = re.sub(r"\x00(\d+)\x00",lambda m: quotes[int(m[1])],raw)
        if not value.strip() or len(value)>120:
            raise ValueError("Use field labels, test values and expected results of 1 to 120 characters.")
        return value
    parts=_SEPARATOR.split(safe)
    if not 2<=len(parts)<=10:
        raise ValueError("Use up to eight fields, one button and an expected result. "+_HINT)
    last=re.fullmatch(r"(?:check(?:ing)? for|look(?:ing)? for|verify(?:ing)?) (.+)",parts[-1],re.I)
    button=re.fullmatch(r"click(?:ing)? (.+)",parts[-2],re.I)
    if not last or not button:
        raise ValueError(_HINT)
    fields=[]
    for part in parts[:-2]:
        pair=re.fullmatch(r"(enter|select)(?:ing)? (.+?) (?:in|into|from) (.+)",part,re.I)
        fill=re.fullmatch(r"fill(?:ing)? (.+?) with (.+)",part,re.I)
        toggle=re.fullmatch(r"(check|uncheck)(?:ing)? (.+)",part,re.I)
        if pair:
            action,label,value=pair[1].lower(),read(pair[3]),read(pair[2])
        elif fill:
            action,label,value="enter",read(fill[1]),read(fill[2])
        elif toggle:
            action,label,value=toggle[1].lower(),read(toggle[2]),""
        else:
            raise ValueError(_HINT)
        if any(f["label"].casefold()==label.casefold() for f in fields):
            raise ValueError("Give each field one test value.")
        fields.append(dict(action=action,label=label,value=value))
    return json.dumps(dict(button=read(button[1]),expected=read(last[1]),fields=fields),ensure_ascii=False)
