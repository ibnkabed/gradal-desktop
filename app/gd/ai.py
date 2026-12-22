"""The teacher's own AI providers. He links a free key; it is checked at once, the provider's best model is picked from
its live /models list (no model name is written here), and the linked providers are then asked in PROVIDERS order until
one answers. A key is sent only to its own provider.
"""
from __future__ import annotations

import base64
import json
import re
import threading
import time
import urllib.error
import urllib.request

from . import keys
from .lang import UserError, tr
from .paths import REPO, VERSION
from .store import now_iso

PROVIDERS = [
    {"id": "gemini", "name": "Google Gemini", "free": True, "base": "https://generativelanguage.googleapis.com/v1beta/openai",
     "keyUrl": "https://aistudio.google.com/apikey",
     "ar": "مجاني بحصة يومية، ويقرأ كتب PDF المصوّرة بنفسه. سجّل بحساب Google ثم «Create API key».",
     "en": "Free daily quota, and reads scanned PDF books itself. Sign in with Google, then “Create API key”.",
     "prefer": ["flash"], "avoid": ["lite", "image", "tts", "audio", "live", "embedding", "vision", "thinking", "exp"]},
    {"id": "alibaba", "name": "Alibaba Qwen", "free": True, "base": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
     "keyUrl": "https://modelstudio.console.alibabacloud.com/ap-southeast-1/settings/api-key",
     "ar": "حصة مجانية عند التسجيل، وقوي في العربية. أنشئ مفتاحًا من صفحة API Key (منطقة سنغافورة).",
     "en": "Free quota on sign-up, strong in Arabic. Create a key on the API Key page (Singapore region).",
     "prefer": ["qwen-plus", "qwen-max", "qwen-turbo", "qwen"], "avoid": ["vl", "audio", "omni", "math", "coder", "embedding", "mt"]},
    {"id": "groq", "name": "Groq", "free": True, "base": "https://api.groq.com/openai/v1", "keyUrl": "https://console.groq.com/keys",
     "ar": "مجاني وسريع جدًا. سجّل ثم «Create API Key».", "en": "Free and very fast. Sign up, then “Create API Key”.",
     "prefer": ["gpt-oss-120b", "llama-3.3-70b", "70b", "qwen"], "avoid": ["guard", "whisper", "tts", "-8b", "-20b", "compound"]},
    {"id": "cerebras", "name": "Cerebras", "free": True, "base": "https://api.cerebras.ai/v1",
     "keyUrl": "https://cloud.cerebras.ai/platform", "ar": "مجاني بحدود في الدقيقة. سجّل ثم انسخ المفتاح من «API Keys».",
     "en": "Free with per-minute limits. Sign up, then copy the key from “API Keys”.",
     "prefer": ["gpt-oss-120b", "qwen", "llama"], "avoid": ["-8b"]},
    {"id": "mistral", "name": "Mistral", "free": True, "base": "https://api.mistral.ai/v1",
     "keyUrl": "https://console.mistral.ai/api-keys", "ar": "خطة «Experiment» مجانية. سجّل ثم «Create new key».",
     "en": "The “Experiment” plan is free. Sign up, then “Create new key”.",
     "prefer": ["mistral-medium", "mistral-large", "mistral-small"],
     "avoid": ["embed", "ocr", "moderation", "codestral", "pixtral", "voxtral"]},
    {"id": "openrouter", "name": "OpenRouter", "free": True, "base": "https://openrouter.ai/api/v1",
     "keyUrl": "https://openrouter.ai/keys", "ar": "نماذج مجانية متعددة بحد يومي صغير. يُستعمل احتياطًا.",
     "en": "Several free models with a small daily limit. Good as a reserve.", "prefer": [":free"], "avoid": [], "onlyFree": True},
    {"id": "deepseek", "name": "DeepSeek", "free": False, "base": "https://api.deepseek.com",
     "keyUrl": "https://platform.deepseek.com/api_keys", "ar": "مدفوع لكنه رخيص جدًا، ويحتاج شحن رصيد صغير. يُستعمل بعد المجانيين.",
     "en": "Paid but very cheap; needs a small top-up. Used after the free ones.",
     "prefer": ["flash", "deepseek-chat", "deepseek"], "avoid": ["reasoner", "coder"]},
]
ORDER = {p["id"]: i for i, p in enumerate(PROVIDERS)}


class AIError(UserError):
    pass


def provider(pid: str) -> dict | None:
    return next((p for p in PROVIDERS if p["id"] == pid), None)


def pick_model(p: dict, ids: list[str]) -> str | None:
    """The best model for writing questions in a provider's live list."""
    names = [i.removeprefix("models/") for i in ids]
    usable = [n for n in names if not any(a in n.lower() for a in p["avoid"])]
    if p.get("onlyFree"):
        usable = [n for n in usable if n.endswith(":free")]
    for hint in p["prefer"]:
        hits = [n for n in usable if hint in n.lower()]
        exact = next((n for n in hits if n.lower() == hint), None)     # a provider's own alias follows its newest version
        if exact:
            return exact
        if hits:
            stable = [n for n in hits if "preview" not in n.lower()] or hits
            return max(stable, key=lambda n: [float(x) for x in re.findall(r"\d+(?:\.\d+)?", n)] or [0.0])
    return usable[0] if usable else None


def _error_text(error: Exception) -> str:
    if isinstance(error, urllib.error.HTTPError):
        return {401: tr("المفتاح غير صحيح أو لا يملك صلاحية", "the key is wrong or has no permission"),
                403: tr("المفتاح غير صحيح أو لا يملك صلاحية", "the key is wrong or has no permission"),
                429: tr("انتهت الحصة المتاحة الآن، جرّب لاحقًا", "the quota is used up for now, try later"),
                402: tr("الرصيد غير كافٍ", "not enough credit")}.get(
            error.code, tr(f"رفض المزوّد الطلب ({error.code})", f"the provider refused the request ({error.code})"))
    if isinstance(error, (urllib.error.URLError, TimeoutError, ConnectionError)):
        return tr("تعذّر الاتصال بالمزوّد: تحقق من الإنترنت", "could not reach the provider: check the internet")
    return tr("ردّ غير متوقع من المزوّد", "unexpected reply from the provider")


def _request(url: str, headers: dict, body: dict | None, timeout: float) -> dict:
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json",
                                                              "User-Agent": f"GradalDesktop/{VERSION} (+{REPO})", **headers})
    with urllib.request.urlopen(request, timeout=timeout) as reply:       # noqa: S310 - https addresses from PROVIDERS only
        out = json.loads(reply.read().decode("utf-8"))
    if not isinstance(out, dict):
        raise ValueError("not an object")
    return out


class AI:
    RETRY_WAIT = 4.0

    def __init__(self, store, request=_request):
        self.store, self.request, self.lock = store, request, threading.Lock()

    @property
    def linked(self) -> list[dict]:
        return sorted((e for e in self.store.data["ai"] if e["id"] in ORDER), key=lambda e: ORDER[e["id"]])

    def view(self) -> list[dict]:
        by = {e["id"]: e for e in self.linked}
        return [{"id": p["id"], "name": p["name"], "free": p["free"], "keyUrl": p["keyUrl"], "note": tr(p["ar"], p["en"]),
                 "linked": p["id"] in by, "model": by.get(p["id"], {}).get("model", ""),
                 "error": by.get(p["id"], {}).get("error", "")} for p in PROVIDERS]

    def _headers(self, key: str) -> dict:
        return {"Authorization": f"Bearer {key}", "HTTP-Referer": REPO, "X-Title": "Gradal Desktop"}

    def link(self, pid: str, key: str) -> str:
        p = provider(pid)
        if not p:
            raise AIError(tr("مزوّد غير معروف", "Unknown provider"))
        key = str(key or "").strip()
        if len(key) < 10 or re.search(r"\s", key) or not key.isascii():
            raise AIError(tr("الصق المفتاح كما نسخته، بلا مسافات", "Paste the key exactly as you copied it, without spaces"))
        try:
            listed = self.request(p["base"] + "/models", self._headers(key), None, 30)
        except Exception as error:  # noqa: BLE001
            raise AIError(f"{p['name']}: {_error_text(error)}") from None
        ids = [m["id"] for m in listed.get("data") or [] if isinstance(m, dict) and isinstance(m.get("id"), str)]
        model = pick_model(p, ids)
        if not model:
            raise AIError(tr("المفتاح يعمل، لكن لم أجد نموذجًا مناسبًا لكتابة الأسئلة عند هذا المزوّد",
                             "The key works, but this provider has no model suitable for writing questions"))
        keys.put(pid, key)
        with self.store.lock:
            self.store.data["ai"] = [e for e in self.store.data["ai"] if e["id"] != pid] + [
                {"id": pid, "model": model, "linkedAt": now_iso(), "error": ""}]
            self.store.save()
        return model

    def unlink(self, pid: str) -> None:
        keys.put(pid, None)
        with self.store.lock:
            self.store.data["ai"] = [e for e in self.store.data["ai"] if e["id"] != pid]
            self.store.save()

    def _note(self, pid: str, text: str) -> None:
        with self.store.lock:
            for e in self.store.data["ai"]:
                if e["id"] == pid and e.get("error", "") != text:
                    e["error"] = text
                    self.store.save()

    def chat(self, messages: list[dict], temperature: float = 0.7, exclude=()) -> tuple[str, str]:
        """(reply, provider id) from the first linked provider that answers."""
        entries = [e for e in self.linked if e["id"] not in exclude]
        if not entries:
            raise AIError(tr("لم يُربط أي مزوّد ذكاء اصطناعي. اربط واحدًا من الإعدادات.",
                             "No AI provider is linked. Link one in the settings."))
        problems = []
        for e in entries:
            p, key = provider(e["id"]), keys.get(e["id"])
            if not key:
                problems.append(f"{p['name']}: {tr('المفتاح غير موجود، اربطه من جديد', 'the key is missing, link it again')}")
                continue
            body = {"model": e["model"], "messages": messages, "temperature": temperature}
            if p["id"] != "cerebras":
                body["response_format"] = {"type": "json_object"}
            waited = False
            while True:
                try:
                    reply = self.request(p["base"] + "/chat/completions", self._headers(key), body, 180)
                    text = (((reply.get("choices") or [{}])[0] or {}).get("message") or {}).get("content") or ""
                    if text.strip():
                        self._note(p["id"], "")
                        return text, p["id"]
                    problems.append(f"{p['name']}: {_error_text(ValueError())}")
                    break
                except urllib.error.HTTPError as error:
                    if error.code == 400 and "response_format" in body:
                        body.pop("response_format")           # some models refuse JSON mode: ask without it
                        continue
                    if error.code == 429 and not waited:
                        waited = True
                        time.sleep(self.RETRY_WAIT)
                        continue
                    self._note(p["id"], _error_text(error))
                    problems.append(f"{p['name']}: {_error_text(error)}")
                    break
                except Exception as error:  # noqa: BLE001
                    problems.append(f"{p['name']}: {_error_text(error)}")
                    break
        raise AIError(tr("لم ينجح أي مزوّد: ", "No provider answered: ") + tr("؛ ", "; ").join(problems))

    def read_pdf(self, pdf: bytes, prompt: str) -> str:
        """Gemini's own API reads PDF pages as images: scanned books and broken Arabic text layers."""
        e, key = next((x for x in self.linked if x["id"] == "gemini"), None), keys.get("gemini")
        if not e or not key:
            raise AIError(tr("صفحات هذا الكتاب صور لا نص فيها، ويقرؤها Gemini وحده: اربط Gemini من الإعدادات.",
                             "These pages are images without text, and only Gemini can read them: link Gemini in the settings."))
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{e['model']}:generateContent"
        body = {"contents": [{"parts": [{"inline_data": {"mime_type": "application/pdf", "data": base64.b64encode(pdf).decode()}},
                                        {"text": prompt}]}], "generationConfig": {"temperature": 0.2}}
        try:
            reply = self.request(url, {"x-goog-api-key": key}, body, 300)
        except Exception as error:  # noqa: BLE001
            raise AIError("Gemini: " + _error_text(error)) from None
        parts = (((reply.get("candidates") or [{}])[0] or {}).get("content") or {}).get("parts") or []
        return "".join(x.get("text") or "" for x in parts if isinstance(x, dict))
