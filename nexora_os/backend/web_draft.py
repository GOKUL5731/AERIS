"""Managed, visible browser workspaces. Never read account fields or submit forms."""
import queue
import re
import threading
import time
from urllib.parse import urlsplit

sessions = {}
lock = threading.Lock()


def draft(page, url, prompt, cancelled):
    origin=urlsplit(url)
    page.goto(url, wait_until="domcontentloaded",timeout=22000)
    if not prompt:
        return False,"Opened a browser workspace. Complete any sign-in in that window."
    selectors="textarea,[contenteditable=true][role=textbox],[contenteditable=true][data-placeholder]"
    for _ in range(20):
        if cancelled.is_set():
            return False,"Cancelled."
        current=urlsplit(page.url)
        if current.scheme!="https" or current.netloc!=origin.netloc or re.search(r"login|sign[-_]?in|oauth|authorize",current.path,re.I):
            return False,"Sign in in the browser, then repeat the request. No prompt sent."
        matches=[]
        fields=page.locator(selectors)
        for i in range(min(fields.count(),25)):
            item=fields.nth(i)
            if not item.is_visible() or not item.is_editable():
                continue
            label=" ".join(item.get_attribute(attr,timeout=500) or "" for attr in ("placeholder","aria-label","data-placeholder"))
            if re.search(r"\b(ask|describe|prompt|message|task|design|build|create|devin)\b",label,re.I) and not re.search(r"password|secret|token|email|otp|login",label,re.I):
                matches.append(item)
        if len(matches)==1:
            item=matches[0]
            # Require the same origin, empty field and non-sensitive form at the instant of filling.
            handle=item.element_handle(timeout=1000)
            if not handle or cancelled.is_set() or not handle.evaluate("""(el, origin) =>
                location.origin===origin && el.isConnected && !(el.value||el.innerText||'').trim() &&
                !el.closest('form')?.querySelector('input[type=password]')""",f"https://{origin.netloc}"):
                return False,"The prompt field is occupied or changed. Nothing replaced."
            handle.fill(prompt,timeout=2500)
            if handle.evaluate("(el,text)=>(el.value||el.innerText||'').trim()===text",prompt.strip()):
                return True,"Verified the prompt in the app. Review the draft and submit it there. No project completion verified."
            return False,"Could not verify the draft. Check the app."
        page.wait_for_timeout(300)
    return False,"No unique, empty prompt field found. Open the app’s AI composer or sign in first."


def serve(url,home,prompt,result,cancelled):
    from playwright.sync_api import sync_playwright
    with lock:
        if home in sessions:
            sessions[home].put((prompt,result,cancelled))
            return
        tasks=sessions[home]=queue.Queue()
        tasks.put((prompt,result,cancelled))
    try:
        with sync_playwright() as pw:
            context=pw.chromium.launch_persistent_context(str(home),channel="msedge",headless=False,
                    chromium_sandbox=True,accept_downloads=False,no_viewport=True,timeout=15000)
            while context.pages:
                try:
                    text,target,abort=tasks.get_nowait()
                except queue.Empty:
                    context.pages[0].wait_for_timeout(350)
                    continue
                if abort.is_set():
                    continue
                try:
                    current=context.pages[-1]
                    page=current if current.url=="about:blank" else context.new_page()
                    target.put(draft(page,url,text,abort))
                except Exception:
                    target.put((False,"The web workspace could not verify that action. Check the browser."))
    except Exception:
        pass
    finally:
        with lock:
            sessions.pop(home,None)
            while not tasks.empty():
                _,target,_=tasks.get()
                target.put((False,"The browser workspace is unavailable. Check Microsoft Edge."))

