"""Owner-directed recovery information. Never submit data or issue device commands."""
import re

IPHONE = "https://support.apple.com/en-us/105090"
PREVIOUS = "https://support.apple.com/en-us/105039"
ANDROID = "https://support.google.com/android/answer/7663172"
WINDOWS = "https://support.microsoft.com/en-us/windows/security/change-or-reset-your-local-account-password-in-windows"
MICROSOFT = "https://support.microsoft.com/en-us/accounts-billing/manage/reset-a-forgotten-microsoft-account-password"


def respond(command):
    text = command.casefold()
    if not re.search(r"\b(?:phone|iphone|android|laptop|windows|pc|microsoft account)\b", text):
        return None
    if not (re.search(r"\bunlock(?:ing)?\b", text) or
            (re.search(r"\b(?:password|passcode|pin|screen lock)\b", text) and
             re.search(r"\b(?:forgot|forgotten|forget|find|recover|recovery|reset|show|lost)\b", text))):
        return None
    intro = "Only the owner should complete recovery. I can't reveal a password or bypass a lock. Never send codes here."
    links = []
    if re.search(r"\b(?:laptop|windows|pc|microsoft account)\b", text):
        links += [f"Windows local account {WINDOWS}", f"Microsoft account {MICROSOFT}"]
    if re.search(r"\b(?:iphone|android|phone)\b", text):
        intro += " A phone reset may erase data. Check backups first."
        if "android" not in text or "iphone" in text:
            links.append(f"iPhone with iOS 17 or later, if the passcode changed in the past 72 hours, check this first {PREVIOUS}")
            links.append(f"iPhone reset {IPHONE}")
        if "iphone" not in text or "android" in text:
            links.append(f"Android {ANDROID}")
    return {"reply":"\n".join([intro, *links]), "spoken_summary":intro}
