"""Bounded edits to the last verified Aeris page. No scripts or external assets."""
import html
import re
import sqlite3
import tempfile
from pathlib import Path

from backend.ide import site_turn, site_check
from backend import live_projects

# Match only markup from Aeris' two static templates. Replacement text is escaped.
FIELDS = {
    "headline": (r"<h1>", 100),
    "intro": (r"<header><h1>[^<]*</h1><p>", 300),
    "button": (r'<header><h1>[^<]*</h1><p>[^<]*</p><a href="#overview">', 48),
    "about": (r'<section id="about"><h2>[^<]*</h2><p>', 600),
    "faq question": (r"<details><summary>", 160),
    "faq answer": (r"<details><summary>[^<]*</summary><p>", 400),
}
PALETTES = {
    "dark": ("#11161d","#eef3fb","#17283b","#92dbed","#1c2632"),
    "light": ("#faf9f6","#222832","#e8eef5","#f6b373","#e6e9ea"),
    "ocean": ("#f3fbff","#0d3050","#073752","#65edcf","#d9efef"),
    "ember": ("#120e0d","#fff2e9","#351715","#ff9266","#281918"),
}


def parse(text, contextual=False):
    request=re.sub(r"^(?:(?:hey )?(?:mira|kai|aeris)[, ]+)?(?:(?:can|could) you )?(?:please )?", "", text.strip(), flags=re.I)
    target=r"(?:(?:my |the )?(?:last |latest |previous )?(?:website|site|landing page)(?:'s)?)"
    if re.fullmatch(r"(?:undo|revert) (?:my |the )?(?:last )?(?:site|website) (?:change|edit)[.!?]*",request,re.I):
        return "undo",""
    if not contextual and not re.search(r"\b(?:website|site|landing page)\b",request,re.I):
        return
    subject=target+(r"|it|the page" if contextual else "")
    if re.fullmatch(rf"(?:split|turn|convert|make) (?:{subject}) (?:into )?(?:a )?(?:3|three|multi)[ -]?pages?(?: website| site)?[.!?]*",request,re.I):
        return "layout","three"
    if contextual:
        add=re.fullmatch(r"add (?:a |an )?(.{1,36}?) page with (?:the )?(?:text|copy|description)[: ]+(.+)",request,re.I)
        rename=re.fullmatch(r"rename (?:the )?(.{1,36}?) page to (.{1,36}?)",request.rstrip(".!?"),re.I)
        remove=re.fullmatch(r"remove (?:the )?(.{1,36}?) page",request.rstrip(".!?"),re.I)
        if add:
            return "add",(add[1].strip(),add[2].strip())
        if rename:
            return "rename",(rename[1].strip(),rename[2].strip())
        if remove:
            return "remove",(remove[1].strip(),"")
    custom=re.fullmatch(r"(?:change|set|update|replace) (?:the )?(.{1,36}?) page (?:text|copy|description) (?:to|with) (.+)",request,re.I)
    if contextual and custom:
        return "custom",(custom[1],custom[2].strip())
    match=re.fullmatch(rf"(?:make|turn) (?:{subject}) (dark|light|ocean|ember)(?: theme)?[.!?]*",request,re.I)
    if match:
        return "theme",match[1].lower()
    prefix=rf"(?:{target} |the |)" if contextual else target+" "
    match=re.fullmatch(rf"(?:change|set|update|replace) {prefix}(headline|heading|intro|introduction|about|about text|button|button text|faq question|faq answer|theme) (?:to|with) (.+)",request,re.I)
    if match:
        field=match[1].lower()
        field={"heading":"headline","introduction":"intro","about text":"about","button text":"button"}.get(field,field)
        return field,match[2].strip()


def transform(source,field,value):
    if field=="theme":
        theme=value.casefold().rstrip(".!?")
        if theme not in PALETTES:
            raise ValueError("Choose dark, light, ocean or ember.")
        bg,ink,hero,accent,panel=PALETTES[theme]
        css=(f"body{{background:{bg};color:{ink}}}header{{background:{hero};color:{ink if theme=='light' else '#ffffff'}}}"
             f"#about{{background:{panel}}}small,a{{color:inherit}}header a{{background:{accent};color:#191311}}"
             "article,details,section{border-color:currentColor}")
        source=re.sub(r'<style id="aeris-theme">[^<]*</style>',"",source)
        if "</style>" not in source:
            raise ValueError("This site has no editable stylesheet.")
        return source.replace("</style>",'</style><style id="aeris-theme">'+css+"</style>",1)
    opening,limit=FIELDS[field]
    if not value or len(value)>limit or not value.isprintable():
        raise ValueError(f"Use one line of up to {limit} characters.")
    matches=list(re.finditer("("+opening+")[^<]*(?=</)",source))
    if len(matches)!=1:
        raise ValueError("That field is unavailable in this template. Try the headline or theme.")
    match=matches[0]
    return source[:match.end(1)]+html.escape(value)+source[match.end():]


def revise(edit,reference,stop):
    current=site_turn.recall(stop)
    if not isinstance(current,live_projects.VerifiedPage):
        return current
    if reference and current.preview["sha256"]!=reference:
        return "This preview is out of date. Reopen my last website before editing."
    if edit[0]=="undo":
        return site_turn.recall(stop,previous=True)
    original=current.source
    multi=bool(current.preview.get("bundle"))
    if edit[0]=="layout":
        if multi:
            return "This website already has separate pages."
        if "<header>" not in original:
            return "The starter page has no overview or FAQ. Ask for a three-page website with a topic."
    if edit[0] in ("add","rename","remove"):
        if "<header>" not in original:
            return "Use a generated website with a header before editing its pages."
        from backend.ide.site_plan import revise_layout
        try:
            current.layout=revise_layout(current.layout,*edit)
        except ValueError as exc:
            return str(exc)
        multi=True
        edit=("structure","")
    if edit[0]=="custom":
        name,value=edit[1]
        if name.lower()=="about":
            edit=("about",value)
        else:
            copy=current.layout["copy"] if current.layout else {}
            field=next((key for key in copy if key.casefold()==name.casefold()),None)
            if not field:
                return "I could not match a custom page with that name."
            if not value.isprintable() or not 1<=len(value)<=900:
                return "Use one printable line up to 900 characters."
            if copy[field]==value:
                return "That page already has the requested text."
            copy[field]=value
    try:
        content=original if edit[0] in ("layout","custom","structure") else transform(original,*edit)
    except ValueError as exc:
        return str(exc)
    if content==original and edit[0] not in ("layout","custom","structure"):
        return "The page already matches that edit. No new copy was created."
    stop()
    generated="<header>" in original
    try:
        prefix="site-" if generated else "website-"
        folder=Path(tempfile.mkdtemp(dir=live_projects.ROOT,prefix=prefix))
        file=folder/"index.html"
        if multi or edit[0]=="layout":
            from backend.ide.site_bundle import build
            report=build(folder,content,stop,current.layout)
            stop()
            page=live_projects.VerifiedPage(
                f"Saved a separate {len(report['files'])}-page website and site.zip. Navigation and FAQ checks passed at both widths.\n{file}",
                file.read_bytes(),report,folder=folder)
        else:
            with file.open("xb") as handle:
                handle.write(content.encode("utf8"))
            stop()
            if live_projects.preview(file)!=content.encode("utf8"):
                raise OSError("HTTP readback failed")
            report=site_check.verify(file,stop,generated)
            if not report["passed"]:
                return "The edited copy failed browser checks. Your previous preview is still active."
            stop()
            page=live_projects.VerifiedPage(
                f"Updated the {edit[0]} in a separate copy. Phone and desktop checks passed.\n{file}",
                file.read_bytes(),report)
        site_turn.remember(file,report,parent=current.preview["sha256"])
        page.preview["revision"]=True
        return page
    except (OSError,sqlite3.Error):
        return "I couldn't verify or register the edited copy. Reopen the last verified website."
