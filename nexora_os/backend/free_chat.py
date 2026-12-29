"""Explicit single-turn cloud questions. The result is text, never a desktop plan."""
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError
from backend.providers.credential_vault import CredentialVault
from backend.providers.groq_provider import GroqProvider
from backend.personal_memory import SECRET

SETTINGS=Path(__file__).resolve().parents[2]/".g"/"runtime-settings.json"
MODEL="openai/gpt-oss-20b"
_retry_at=0.0

def query(question,stop,*,brief=False):
    global _retry_at
    stop()
    if time.monotonic() < _retry_at:
        return None
    options=json.loads(SETTINGS.read_text(encoding="utf-8"))
    if (not isinstance(options,dict) or options.get("groq_account_plan")!="owner_confirmed_free"
            or not isinstance(options.get("allowed_cloud_providers"),list)
            or "GROQ" not in options["allowed_cloud_providers"]):
        return None
    vault=CredentialVault()
    if not vault.has_secret("GROQ","api_key"):
        return None
    adapter=GroqProvider(vault,{"account_plan":"owner_confirmed_free","default_model":MODEL,"timeout":15})
    if adapter._free_status(MODEL,{})!="ZERO_COST_ELIGIBLE":
        return None
    system=("Answer only the current question in the user's language. Follow the requested format. "
            "You have no device access or tools in this request. Never report performing actions. "
            "Return the final answer only.")
    if brief:
        system+=" Prefer two short sentences for voice."
    stop()
    try:
        result=adapter._request_json("POST",adapter.chat_endpoint,{
            "model":MODEL,"stream":False,"reasoning_effort":"low","max_completion_tokens":1250,
            "messages":[{"role":"system","content":system},{"role":"user","content":question}]})
    except HTTPError as exc:
        if exc.code == 429:
            delay=(exc.headers or {}).get("Retry-After", "")
            seconds=int(delay) if re.fullmatch(r"[0-9]{1,6}",delay) else 60
            _retry_at=time.monotonic()+max(1,seconds)
        exc.close()
        return None
    stop()
    if result.get("model")!=MODEL or not result.get("choices"):
        return None
    choice=result["choices"][0]
    message=choice.get("message",{})
    reply=message.get("content")
    if (choice.get("finish_reason")!="stop" or message.get("tool_calls") or not isinstance(reply,str)
            or not reply.strip() or "<think>" in reply.lower()):
        return None
    return reply.strip()

def respond(body,command,remote,addressed,stop,local):
    match=re.fullmatch(r"ask (?:groq|cloud ai|the free api)[,: ]+(.+)",command,re.I|re.S)
    if not match:
        return
    question=match[1].strip()
    def result(text,model=""):
        return dict(kind="chat",private=True,reply=text,model=model,input_kind="agent")
    if (remote or not addressed or body.document or body.choice or body.field_ref or body.control_ref
            or not question or SECRET.search(question) or re.search(
                r"(?i)(?:[a-z]:[\\/]|\\\\|https?://|[\w.+-]+@[\w.-]+|\d{7,}|(?:sk-|gsk_|hf_)[\w-]{10,})",question)):
        return result("Nothing sent. Ask a separate, non-sensitive question on the Windows dashboard.")
    try:
        reply=query(question,stop,brief=body.conversation_only)
    except (ValueError,KeyError,IndexError,OSError,TypeError,AttributeError):
        reply=None
    if reply:
        return result(reply,"Groq · "+MODEL)
    stop()
    # Use only the local answer generator, never re-enter command dispatch.
    prompt=body.model_copy(update={"text":question,"history":[]})
    return result("Groq unavailable. Answered locally.\n"+local(prompt),"Local")
