"""Compare explicit downloads and revisit a locally verified pair for ten minutes."""
from datetime import datetime
import re

from backend import download_inbox as inbox, original_comparison as diff
from backend.browser_choice import spoken_number
from backend.learned_documents import words


def parse(command, token):
    from backend.draft_export import FORMAT
    text = " ".join(command.casefold().strip(" .?!").split())
    text = re.sub(r"^(?:(?:can|could|would) you )?(?:please )?(?:now )?", "", text)
    verb = r"(?:compare|what changed between|show (?:me )?(?:the )?differences between) "
    latest = re.fullmatch(verb+r"(?:my |the )?(?:last|latest|most recent) (?:two|2) "
                          r"(downloaded )?(pdfs?|word|powerpoint|docx|pptx)(?: documents| files| presentations)?"
                          r"( downloads| (?:in|from) (?:my )?downloads| (?:that )?i downloaded)?", text)
    if latest and (latest[1] or latest[3]):
        return "latest", inbox.FORMATS[latest[2].removesuffix("s")]
    if not token:
        return
    number = r"(?:the )?(?:(?:files?|downloads?|items?|number) )?#?(\w+)(?: one| file| download)?"
    pair = re.fullmatch(verb+number+r" (?:and|with|vs|to) "+number, text)
    if pair:
        indexes = tuple(spoken_number(n) for n in pair.groups())
        if None not in indexes:
            return "pair", indexes
    state = inbox.selection(token,check_expiry=False)
    if state and len(state.entries)==2 and re.fullmatch(
            verb+r"(?:both|them|these(?: two)?|the two|those(?: two)?)(?: files| downloads| documents)?",text):
        # The displayed list is newest first. Compare the older file to the newer one.
        return "pair", (2,1)
    if not state or not state.comparison:
        return
    save = re.fullmatch(r"(?:save|convert|export|turn) (?:it|that|this|(?:the|this|that) (?:comparison|diff|changes|report)) "
                        r"(?:to|into|as) ("+FORMAT+r"(?: and "+FORMAT+r")?)( (?:on|to) (?:my |the )?desktop)?", text)
    if save:
        return "save", (save[1],bool(save[2]))
    if text in ("show all changes","show all differences","clear the filter"):
        return "filter",""
    match = re.fullmatch(r"(?:(?:only )?show (?:me )?(?:only )?(?:the )?(.+?) (?:changes|differences)|"
                         r"(?:what changed|show (?:only )?changes) (?:for|in|about|to) (.+))",text)
    if match:
        topic = match[1] or match[2]
        if len(topic)<=80 and words(topic) and not re.search(r"\b(?:and then|then|delete|send|email|run|open|save)\b",topic):
            return "filter",topic


def execute(request, token, stop, signal):
    from backend import draft_export, office_export
    kind, value = request
    stop()
    entries = ()
    expected = ()
    topic = ""
    order = ("Earlier download","Later download")
    try:
        if kind=="latest":
            rows = sorted(inbox.recent(inbox.Query(extension=value),stop,datetime.now()),
                          key=lambda row:row[0], reverse=True)
            if len(rows)<2:
                return inbox.reply("I need two matching files in Downloads.")
            if rows[0][0]==rows[1][0] or len(rows)>2 and rows[1][0]==rows[2][0]:
                return inbox.reply("The download times are tied. List downloads and compare the files by number.")
            entries = tuple(map(inbox.identity,rows[:2]))
            paths = rows[1][1],rows[0][1]
        else:
            state = inbox.selection(token)
            if not state:
                return inbox.reply("That selection expired. List your downloads or compare the files again.")
            entries = state.entries
            if kind=="pair":
                order = ("First selection","Second selection")
                if value[0]==value[1] or not all(1<=n<=len(entries) for n in value):
                    return inbox.reply("Choose two different numbers from your Downloads list.",token=token)
                requested = [entries[n-1] for n in value]
                found = {inbox.identity(row):row[1] for row in inbox.recent(inbox.Query(),stop,datetime.now())}
                if any(item not in found for item in requested):
                    return inbox.reply("A listed file moved or changed. List downloads again.")
                paths = tuple(found[item] for item in requested)
                if state.digest and state.selected in value:
                    expected=tuple(state.digest if n==state.selected else "" for n in value)
            elif kind=="save":
                def check_pair():
                    import hashlib
                    from backend.live_workbench import reparse
                    for path,digest in zip(state.comparison.sources,state.comparison.digests,strict=True):
                        stop()
                        try:
                            if (path.parent!=inbox.watch.DOWNLOADS or any(reparse(p) for p in path.parents)
                                    or hashlib.sha256(inbox.watch.document_bytes(path)).hexdigest()!=digest):
                                raise ValueError("stale source")
                        except (OSError,ValueError) as exc:
                            raise office_export.ExportError(
                                "A source changed or is unavailable. Compare the files again before saving.") from exc
                result=draft_export.publish(str(state.comparison),*value,stop,signal,
                                            title="Aeris comparison",check_source=check_pair)
                return dict(result,download_ref=token)
            else:
                paths,expected,topic=state.comparison.sources,state.comparison.digests,value
                order=state.comparison.order
        signal("document")
        report=diff.selected(*paths,stop,topic=topic,expected=expected,order=order)
        if not isinstance(report,diff.Comparison):
            return inbox.reply(str(report),token=token)
        return inbox.reply(str(report),True,inbox.remember(entries,comparison=report))
    except office_export.ExportError as error:
        return inbox.reply(str(error),token=token)
    except (ValueError,OSError):
        return inbox.reply("I couldn't verify this comparison or output. Check both files and the destination.")
