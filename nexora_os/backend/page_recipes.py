"""Recognize reusable web-to-document steps without storing user input or addresses."""
from contextlib import closing
import re
import sqlite3

from backend import live_learning

# These identifiers describe the shape of a request. All page, topic and
# output arguments must be taken afresh from the current user's instruction.
RULES={
    "source_first":r"(?:turn|put|convert|save|export|condense|distill) this page (?:into|as|in|to) @",
    "output_first":r"@ (?:from|using|based on|about|of|for) this page",
    "subject_first":r"@ (?:on|about|covering) (?P<subject>.+?) (?:from|using|based on) this page",
    "subject_last":r"@ (?:from|using|based on) this page (?:on|about|covering|focused on) (?P<subject>.+)",
    "source_subject":r"turn this page into @ (?:on|about|covering|focused on) (?P<subject>.+)",
    "inline":r"this page (?:in|as) @",
    "use_source":r"use this page to (?:write|make|create|prepare|draft) @",
}
POLITE=r"^(?:(?:can|could|would|will) you |please |hey |kindly )*"
MAKE=r"^(?:make|give|build|draft|prepare|write|create|i need|i want|i would like|i'd like|pull together|get)(?: me)? "


def classify(prompt,format_pattern):
    value=re.sub(POLITE,""," ".join(prompt.lower().split()).rstrip(".!?"))
    value=re.sub(MAKE,"",value)
    value=format_pattern.sub("@",value)
    value=re.sub(r"\b(?:a|an|my) @","@",value)
    value=re.sub(r"@(?:(?:, | and | plus )@)+","@",value)
    for rule,pattern in RULES.items():
        match=re.fullmatch(pattern,value)
        if match:
            topic=match.groupdict().get("subject","")
            if topic and (not re.fullmatch(r"[\w][\w -]{2,99}",topic)
                          or re.search(r"\b(?:and|from|using|based|this|page|to|with|run|do|start)\b",topic)):
                return "", ""
            return rule,topic
    return "",""


def verified(rule):
    if rule not in RULES:
        return False
    try:
        if not live_learning.setting():
            return False
        with closing(live_learning.store()) as store:
            for row in store.list(quality="VERIFIED",limit=200):
                if row["action"]=={"action":"page_recipe","method":rule}:
                    return (row["category"]=="SUCCESS" and row["verification"].get("verified") is True
                            and row["verification"].get("method")=="source_and_output_readback")
    except (sqlite3.Error,OSError,ValueError,KeyError,TypeError,AttributeError):
        pass
    return False
