"""Plan named website sections independently of file paths and generated prose."""

import re
import unicodedata
from hashlib import sha256

COUNTS = "zero one two three four five six seven eight".split()
STANDARD = {"home": "Home", "about": "About", "overview": "Overview", "faq": "FAQ"}
LIMIT = 8


def filename(label):
    if label == "Home":
        return "index.html"
    if label in ("Overview", "About"):
        return label.lower() + ".html"
    slug = re.sub("[^a-z0-9]+", "-", label.casefold()).strip("-")
    return "page-" + (slug or sha256(label.encode()).hexdigest()[:12]) + ".html"


def labels(text):
    items = re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+|\s*\|\s*", text.strip(), flags=re.I)
    names = []
    for raw in items:
        name = unicodedata.normalize("NFC", " ".join(raw.split()))
        if (
            not 1 <= len(name) <= 36
            or not any(c.isalnum() for c in name)
            or any(
                not (
                    c.isalnum()
                    or unicodedata.category(c).startswith("M")
                    or c in " -&'’"
                )
                for c in name
            )
        ):
            raise ValueError("Use short page names without paths or markup.")
        names.append(STANDARD.get(name.casefold(), name))
    if "Home" not in names:
        names.insert(0, "Home")
    if names[0] != "Home" or len(names) != len(set(map(filename, names))):
        raise ValueError("Start with Home and give each page a distinct name.")
    if not 2 <= len(names) <= LIMIT:
        raise ValueError("Choose two to eight pages including Home.")
    return tuple(names)


def plan(text):
    match = re.fullmatch(
        r"(?:build|make|create|generate)(?: me)? (?:a |an )?(?:(?:responsive|complete|full|ai) )?"
        r"(?:(\d+|two|three|four|five|six|seven|eight|multi)[ -]?page )?(?:website|site)"
        r"(?: (?:for|about|called|named) (.+))?",
        text.rstrip(".!?"),
        re.I,
    )
    if not match:
        return
    count = (match[1] or "").lower()
    topic = match[2] or ""
    if count and count != "multi":
        count = int(count) if count.isdigit() else COUNTS.index(count)
        if not 2 <= count <= LIMIT:
            raise ValueError("Choose two to eight pages including Home.")
    else:
        count = 0
    named = re.fullmatch(
        r"(.+?)(?:,? (?:with|including|featuring) (?:the following )?(?:pages?[: ]+)?|[,;:] +pages?:? +)(.+)",
        topic,
        re.I,
    )
    if named and (
        re.search(r",|\||^home\b| pages?$", named[2], re.I) or "pages:" in topic.lower()
    ):
        topic = named[1]
        names = labels(re.sub(r" pages?$", "", named[2], flags=re.I))
    elif not count:
        return
    else:
        names = ()
    from backend.live_skills import Step

    return Step("site", topic, multipage=True, pages=names, page_count=count)


def needs_names(step):
    return (
        bool(step.page_count)
        and len(step.pages) != step.page_count
        and (bool(step.pages) or step.page_count != 3)
    )


def extras(names):
    return [name for name in names if name not in STANDARD.values()]


def revise_layout(layout, action, values):
    """Return a fresh ordered layout. Never derive a filename from a raw edit."""
    layout = layout or {"names": ["Home", "Overview", "About"], "copy": {}}
    names = list(layout["names"])
    copy = dict(layout["copy"])
    label, value = values
    existing = next((n for n in names if n.casefold() == label.casefold()), None)
    if action == "add":
        if existing or not value or len(value) > 900 or not value.isprintable():
            raise ValueError("Choose a new page name and up to 900 characters of text.")
        proposed = label
    else:
        if not existing or existing == "Home":
            raise ValueError("Choose a page other than Home from the current website.")
        if action == "remove":
            if len(names) <= 2:
                raise ValueError("Keep Home and at least one more page.")
            names.remove(existing)
            copy.pop(existing, None)
            return {"names": names, "copy": copy}
        if existing not in copy:
            raise ValueError(
                "Rename a custom page. Overview, About and FAQ have fixed titles."
            )
        proposed = value
    if proposed.casefold() in STANDARD:
        raise ValueError(
            "Use a custom page name other than Home, Overview, About or FAQ."
        )
    if action == "add":
        names.append(proposed)
        copy[proposed] = value
    else:
        names[names.index(existing)] = proposed
        copy[proposed] = copy.pop(existing)
    if list(labels("|".join(names))) != names:
        raise ValueError("Use one distinct name per page.")
    return {"names": names, "copy": copy}
