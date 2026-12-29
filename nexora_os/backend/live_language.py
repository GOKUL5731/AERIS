"""Style selection is independent of permissions and the action parser."""

import re

TAMIL = re.compile(
    r"\b(va[n]+a[k]+am|enna|ep+adi|iruk+.*?|pannu(?:nga)?|panren|naan|nan|nee|unga|e[n]+a[k]+u|romba|konjam|sollu(?:nga)?|venum|vendam|seri|saptiya|pesu|tanglish|thanglish|epdi|naalaiku|nalaiku|pannalaam|panna|sandhosham|neenga|mudiyala|sogama|thala|machi|sari|nalla|indha|inniku|innaiku|velai|padikka|aama)\b",
    re.I,
)
WORK = re.compile(
    r"\b(professional|formal|report|client|meeting|deadline|presentation|business|interview|project|work|office|manager|invoice|email)\b",
    re.I,
)


TAMIL_PHRASES = {
    "வணக்கம்": "vanakkam",
    "எப்படி இருக்கிறீர்கள்": "eppadi irukkeenga",
    "எப்படி இருக்கீங்க": "eppadi irukkeenga",
    "உன் பெயர் என்ன": "un peru enna",
    "உங்கள் பெயர் என்ன": "unga peru enna",
    "இன்று என்ன வேலை": "innaiku enna velai",
    "என்ன பார்க்க முடியுமா": "enna paaka mudiyuma",
}


def style(body):
    language = body.language
    register = body.tone
    if language == "auto":
        recent = [t.content for t in body.history[-4:] if t.role == "user"]
        language = (
            "tanglish"
            if any(TAMIL.search(t) or re.search(r"[\u0b80-\u0bff]", t) for t in [*recent, body.text])
            else "english"
        )
    if register == "auto":
        register = "professional" if WORK.search(body.text) else "friendly"
    return language, register


def instructions(body):
    language, register = style(body)
    tone = (
        "Be concise and professional. Address the user respectfully, without slang."
        if register == "professional"
        else "Talk like a supportive friend. Match the user's energy and use a gentle tone if they seem stressed."
    )
    if language == "tanglish":
        return tone + (
            " Use everyday spoken Tamil written in English letters (Tanglish). Use Tamil grammar, "
            "with English technical words. Avoid Hindi, Telugu, Kannada and other scripts. "
            "Never call the user Seri. Do not invent names. Answer the specific question. "
            "For a follow-up, use the last message to understand references. "
            "Keep it short and easy to say aloud. "
            + (
                "Use neenga and unga. For example, 'Unga project-la endha part-ku help venum?'"
                if register == "professional"
                else "Use nee and un. For example, 'Interview nenacha konjam bayama irukkum. "
                "Oru practice round pannalaama?'"
            )
        )
    return tone + " Reply in English."


def localized(body, remote):
    language, register = style(body)
    if language != "tanglish" or body.document:
        return None
    formal = register == "professional"
    name = "Mira" if body.person == "woman" else "Kai"
    text = body.text.casefold().strip().rstrip("!.?")
    text = TAMIL_PHRASES.get(text, text)

    def reply(casual, professional, command=None):
        return {"kind": "chat", "reply": professional if formal else casual, "suggestion": command}

    if re.search(r"\b(who are you|your name|un peru enna|unga peru enna|nee yaaru)\b", text):
        return reply(f"Naan {name}! Enna pesalaam?", f"Naan {name}, unga Aeris assistant. Eppadi udhavalaam?")
    if re.search(r"\b(ep+adi iru\w*|how are you)\b", text):
        return reply(
            "Naan nalla irukken! Nee eppadi irukka?", "Naan nalla irukken, nandri. Neenga eppadi irukkeenga?"
        )
    if re.fullmatch(r"(hi|hello|hey|vanakkam|good morning|good evening)( (kai|aeris|mira))?", text):
        return reply(
            f"Vanakkam! Naan {name}. Innaiku enna plan?", f"Vanakkam, naan {name}. Innaiku enna help venum?"
        )
    if text in {"can you see me", "enna paaka mudiyuma", "do you see me"}:
        visible = body.camera == "present" and not remote
        line = "Camera-la oru face theriyudhu." if visible else "Ippo camera-la face theriyala."
        return reply(line, line)
    if re.search(r"\b(venam|vendam|no thanks|don't|just listen)\b", text):
        return reply("Seri, naan kekkuren. Sollu.", "Sari, neenga sollunga. Naan kekkuren.")
    if re.fullmatch(
        r"(?:i (?:got the job|passed(?: my exam)?)|enakku (?:job|velai) (?:kedachiduchu|kedaichiduchu)|naan pass panniten)",
        text,
    ):
        return reply(
            "Super! Romba sandhosham. Eppadi celebrate panna pora?",
            "Vaazhthukkal! Romba sandhosham. Eppadi celebrate panna poreenga?",
        )
    if (
        re.search(r"\bexam\b", text)
        and re.search(r"\b(nalaiku|naalaiku|naalaikku|tomorrow)\b", text)
        and re.search(r"\b(padikala|padikkala|bayama|worried|stress|stressed|nervous)\b", text)
    ):
        return reply(
            "Seri, konjam konjama padikkalaam. Naalaiku enna subject?",
            "Mudhalla mukkiyamaana topics-a paakalaam. Naalaiku enna subject?",
        )
    if (
        body.history
        and "naalaiku enna subject" in body.history[-1].content.lower()
        and body.history[-1].role == "assistant"
        and len(text.split()) <= 4
    ):
        return reply(
            f"{text} la endha topic kashtama irukku? Anga irundhu aarambikkalaam.",
            f"{text} la endha topic-ku help venum? Anga irundhu aarambikkalaam.",
        )
    if len(text.split()) <= 6 and re.search(
        r"\b(stress|tired|kashtama|sad|kavalai|overwhelmed|sogama|exhausted)\b", text
    ):
        return reply(
            "Konjam relax pannalaam. Enna aachu? Naan kekkuren.",
            "Konjam break eduthukkalaam. Endha vishayam ungalukku kashtama irukku?",
        )
    if re.search(r"\b(focus|padikka|concentrate)\b", text):
        return reply(
            "Seri, 25 minutes focus pannalaam. Break reminder vekkava?",
            "25 minutes-kku appuram break edukka reminder set pannattuma?",
            "Remind me in 25 minutes to take a break",
        )
    if re.search(r"\b(plan my day|daily plan|enna velai|innaiku enna|inniku enna)\b", text):
        return reply(
            "Innaiku un tasks-um reminders-um kaattava?",
            "Ungaloda tasks matrum reminders-a kaattattuma?",
            "Daily briefing",
        )
    return None


def action_request(text):
    """Unwrap conversational requests only when followed by a supported action."""
    # Informal openings apply to navigation only. Keep conditions and
    # negations intact, including those before the requested action.
    navigation=re.fullmatch(
        r"(?:(?:hey|hi|hello)[,! ]+)?(?:(?:can|could|would|will) (?:you|u)(?: please)?[, ]+|please )?"
        r"((?:open|visit|go to|show) .+)",text.strip(),re.I)
    if navigation and re.search(r"\bwikipedia\b|(?:in|using|inside) (?:the |my )?(?:aeris )?browser[?.!]*$",navigation[1],re.I):
        if re.search(r"\b(?:if|unless|whether|without|instead of|except|don't|never)\b",navigation[1],re.I):
            return text
        return re.sub(r"(?:,? (?:for me|please))?[?.!]*$","",navigation[1],flags=re.I)
    prefix=r"^(?:(?:can|could|would|will) you(?: please)?|i (?:want|need) you to|please|would you mind)[:,]?\s+"
    action=r"(open|launch|start|bring up|show|list|find|look up|search for|calculate|add|multiply|divide|subtract|create|make|draw|summarize|use)\s+(.+)"
    match=re.fullmatch(prefix+action,text.strip(),re.I)
    if not match:
        return text
    verb,rest=match.groups()
    if re.search(r"\b(?:if|unless|whether|without|instead of|except)\b",rest,re.I):
        return text
    if verb.lower() in {"open","launch","start","bring up","list","show","find","calculate","use"}:
        rest=re.sub(r"(?:,? (?:for me|please))?[?.!]*$","",rest,flags=re.I)
    return ("open" if verb.lower()=="bring up" else verb)+" "+rest


def normalize_command(text):
    original = text
    text = text.strip().rstrip(".!?")
    # Pause punctuation from Whisper belongs only to these whole-command matches.
    spoken = re.sub(r"[,，]\s*", " ", text.lower()).strip()
    # A recognizer can split compound names or insert a pause after the verb.
    # Only fold whole names in the built-in application list.
    launch = re.fullmatch(r"(?:open|launch|start)\s+(?:(?:a|the)\s+)?([a-z ]+?)(?: please)?",spoken)
    if launch:
        from backend.live_skills import APPS
        compact = launch[1].replace(" ","")
        for app in APPS:
            if app.replace(" ","")==compact:
                return "open "+app
    if re.fullmatch(r"(?:intha|indha|selected) files(?: ah| a)? (?:oru )?(?:new|pudhu|puthu) folder(?: ku| kku| la) move pannu(?:nga)?", spoken):
        return "Move these files into a new folder"
    if re.fullmatch(r"(?:oru )?(?:new|pudhu|puthu) folder create panni (?:intha|indha|selected) files(?: ah| a)? move pannu(?:nga)?", spoken):
        return "Create a new folder and move these files"
    if re.fullmatch(r"(?:லாஸ்ட்|last) (?:ப்ராஜெக்ட்|ப்ராஜெக்ட|பிராஜெக்ட்|project) (?:டெஸ்ட்|தெஸ்ட்|test) (?:பண்ணு|பண்ணுங்க|pannu|pannunga)", spoken):
        return "Test my previous project"
    if re.fullmatch(r"கடைசித்? ?திருத்தத்த(?:ை|ி)க் காட்டு", spoken):
        return "Review last repair"
    native = re.fullmatch(
        r"(கால்குலேட்டர்|கணிப்பான்|நோட்பேட்|பெயிண்ட்|குரோம்|க்ரோம்|குரும்|chrome|calculator|notepad|paint) (?:திற|திறக்கவும்|திருக்கவும்|(?:ஓபன்|open) (?:பண்ணு(?:ங்க)?|pannu(?:nga)?))",
        spoken,
    )
    if native:
        return "Open " + {
            "கால்குலேட்டர்": "calculator",
            "கணிப்பான்": "calculator",
            "நோட்பேட்": "notepad",
            "பெயிண்ட்": "paint",
            "குரோம்": "chrome",
            "க்ரோம்": "chrome",
            "குரும்": "chrome",
        }.get(native[1], native[1])
    if text in ("பணிகளை காட்டு", "வேலைகளை காட்டு"):
        return "List tasks"
    app = re.fullmatch(
        r"(calculator|notepad|paint|task manager|file explorer|chrome|edge|vs code) open pannu(?:nga)?",
        text,
        re.I,
    )
    if app:
        return "Open " + app[1]
    controls = re.fullmatch(
        r"([\w +.-]{1,50}) la (?:controls (?:kaatu|kattu|show pannu)|(.{1,80}?) (click|check|uncheck|select tab) pannu)(?:nga)?",
        text,
        re.I,
    )
    if controls:
        app, label, verb = controls.groups()
        return f"{verb} {label} in {app}" if verb else f"List controls in {app}"
    goal = re.fullmatch(
        r"(?:in|inside) ([\w .+()-]{1,55}?) ((?:turn|enable|disable|switch|select|check|uncheck|expand|collapse|set|show|hide) .{1,380})",
        text,
        re.I,
    ) or re.fullmatch(
        r"([\w .+()-]{1,55}?) la (.{1,350} (?:on|off|enable|disable|select) pannu(?:nga)?(?: .*)?)",
        text,
        re.I,
    )
    if goal:
        return f"In {goal[1]}, {goal[2]}"
    repair = re.fullmatch(
        r"(?:en )?(?:last |previous )?(?:project )?(?:repair|fix|changes)(?:-?a)? "
        r"(?:(review|apply|undo) pannu(?:nga)?|kaa?tu(?:nga)?|kaattu(?:nga)?)",
        text.lower(),
    )
    if repair:
        return (repair[1] or "review").capitalize() + " last repair"
    common = {
        "laptop yen slow": "Why is my laptop slow?",
        "laptop romba slow": "Why is my laptop slow?",
        "project check": "Inspect my project",
        "project backup": "Back up my project",
        "project continue": "Resume my project",
        "last project continue": "Continue my previous project",
        "previous project continue": "Continue my previous project",
        "en last project continue": "Continue my previous project",
        "last project check": "Inspect my previous project",
        "last project test": "Test my previous project",
        "last project fix": "Repair my previous project",
        "கடைசி திருத்தத்தைக் காட்டு": "Review last repair",
        "கடைசி திருத்தத்தைப் பயன்படுத்து": "Apply last repair",
        "கடைசி திருத்தத்தைத் திரும்பப் பெறு": "Undo last repair",
        "last project test panni fix": "Test and fix my previous project",
        "முந்தைய திட்டத்தைத் தொடரவும்": "Continue my previous project",
        "excel file analyze": "Analyze this Excel file and create a report",
        "innaiku plan": "Plan my day",
        "en day plan": "Plan my day",
        "system check": "Review my computer",
        "file copy": "Copy this file",
        "file move": "Move this file",
        "file delete": "Move file to trash",
        "file read": "Read this file",
        "file move undo": "Undo last file move",
        "zip extract": "Extract this ZIP",
        "zip file extract": "Extract this ZIP",
        "downloads organize": "Organize my Downloads folder",
        "screen la enna irukku": "Describe my screen",
        "screen la error enna": "Read the error on my screen",
        "wifi status": "Wi-Fi status",
        "bluetooth status": "Bluetooth status",
        "video edit": "Edit my video",
        "video analyze": "Analyze my video",
        "flower draw": "Draw a flower",
        "poo varai": "Draw a flower",
        "flower line by line draw": "Draw a flower line by line",
        "agents list": "List agents",
    }
    tamil = re.sub(r" (?:pannu(?:nga)?|sollu(?:nga)?|kaatu(?:nga)?)$", "", text.lower())
    if tamil in common:
        return common[tamil]
    return {
        "tasks kaatu": "List tasks",
        "tasks kaattunga": "List tasks",
        "volume konjam kootu": "Volume up",
        "volume konjam kurai": "Volume down",
        "system status sollu": "System health",
    }.get(text.lower(), original)
