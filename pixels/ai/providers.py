"""Real HTTP clients for Ollama (local), OpenAI-compatible APIs, and Google Gemini."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import httpx

from pixels.ai.tool_schema import gemini_tools_payload, openai_tools_payload
from pixels.core.config import ConfigManager
from pixels.core.secrets_store import SecretsStore


@dataclass
class ToolCallRequest:
    id: str
    name: str
    arguments: Dict[str, Any]
    thought_signature: str = ""


@dataclass
class LLMResponse:
    content: str = ""
    tool_calls: List[ToolCallRequest] = field(default_factory=list)
    provider: str = ""
    model: str = ""
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error


def extract_json_tool_calls(text: str) -> Tuple[str, List[ToolCallRequest]]:
    """Fallback parser for local models that emit ```json {"tool": ..., "args": ...}``` blocks."""
    calls: List[ToolCallRequest] = []
    pattern = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)
    cleaned = text
    idx = 0
    for m in pattern.finditer(text):
        blob = m.group(1)
        try:
            obj = json.loads(blob)
            if isinstance(obj, dict):
                t_name = obj.get("tool") or obj.get("name") or obj.get("action")
                t_args = obj.get("arguments") or obj.get("args") or obj.get("parameters") or {}
                if isinstance(t_name, str) and isinstance(t_args, dict):
                    idx += 1
                    calls.append(ToolCallRequest(id=f"json_{idx}", name=t_name, arguments=t_args))
                    cleaned = cleaned.replace(m.group(0), "").strip()
        except Exception:
            continue
    return cleaned, calls


def list_ollama_models(base_url: str = "http://127.0.0.1:11434", timeout_s: float = 4.0) -> Tuple[bool, List[str], str]:
    """Query a running Ollama daemon for installed local models."""
    url = base_url.rstrip("/") + "/api/tags"
    try:
        resp = httpx.get(url, timeout=timeout_s)
        resp.raise_for_status()
        data = resp.json()
        models = [str(m.get("name")) for m in data.get("models", []) if m.get("name")]
        return True, models, ""
    except httpx.ConnectError:
        return False, [], f"Could not connect to Ollama at {base_url}. Is Ollama running?"
    except Exception as exc:
        return False, [], str(exc)


_NON_CHAT_GEMINI_MARKERS = (
    "-tts",
    "-image",
    "image-generation",
    "embedding",
    "imagen",
    "veo",
    "lyria",
    "aqa",
    "robotics",
    "native-audio",
    "live-",
    "learnlm",
    "gemma",
    "transcribe",
    "nano-banana",
    "computer-use",
)


def is_chat_gemini_model(model_name: str) -> bool:
    """Return True if a Gemini model ID is suitable for text chat & tool calling."""
    low = model_name.lower().removeprefix("models/")
    if "gemini" not in low:
        return False
    return not any(marker in low for marker in _NON_CHAT_GEMINI_MARKERS)


def list_gemini_models(api_key: str, timeout_s: float = 8.0) -> Tuple[bool, List[str], str]:
    """Query Google Gemini REST API for chat/tool-capable generateContent models."""
    clean_key = api_key.strip()
    if not clean_key:
        return False, [], "No Gemini API key configured."
    try:
        resp = httpx.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            headers={"x-goog-api-key": clean_key},
            timeout=timeout_s,
        )
        if resp.status_code != 200:
            return False, [], f"HTTP {resp.status_code}: {resp.text[:200]}"
        data = resp.json()
        models: List[str] = []
        for m in data.get("models", []):
            methods = m.get("supportedGenerationMethods") or []
            raw_name = str(m.get("name", ""))
            if "generateContent" in methods and raw_name.startswith("models/"):
                short = raw_name.removeprefix("models/")
                if is_chat_gemini_model(short):
                    models.append(short)
        # Put safe, low-quota general-purpose flash-lite/flash models first
        preferred = [
            "gemini-3.5-flash-lite",
            "gemini-flash-lite-latest",
            "gemini-3.1-flash-lite",
            "gemini-3.5-flash",
            "gemini-flash-latest",
            "gemini-2.5-flash",
            "gemini-2.5-pro",
        ]
        models.sort(key=lambda n: (preferred.index(n) if n in preferred else 99, n))
        return True, models, ""
    except Exception as exc:
        return False, [], str(exc)


class AIProviderClient:
    """Unified chat-with-tools client supporting Ollama, OpenAI-compatible, and Gemini."""

    def __init__(self, config: ConfigManager, secrets: SecretsStore) -> None:
        self.config = config
        self.secrets = secrets

    def test_connection(self) -> Tuple[bool, str]:
        provider = str(self.config.get("ai", "provider", "ollama"))
        if provider == "ollama":
            url = str(self.config.get("ai", "ollama_url", "http://127.0.0.1:11434"))
            ok, models, err = list_ollama_models(url)
            if not ok:
                return False, err
            if not models:
                return True, f"Connected to Ollama at {url}, but no models are pulled yet (run `ollama pull llama3.2`)."
            return True, f"Connected to Ollama! Found {len(models)} model(s): {', '.join(models[:6])}"
        if provider == "openai_compatible":
            key = self.secrets.get_secret("openai_api_key")
            if not key:
                return False, "No API key configured for OpenAI-compatible provider."
            base = str(self.config.get("ai", "openai_base_url", "https://api.openai.com/v1")).rstrip("/")
            try:
                r = httpx.get(f"{base}/models", headers={"Authorization": f"Bearer {key}"}, timeout=8.0)
                if r.status_code == 200:
                    return True, f"Connected to {base} successfully."
                return False, f"HTTP {r.status_code}: {r.text[:160]}"
            except Exception as exc:
                return False, str(exc)
        if provider == "gemini":
            key = self.secrets.get_secret("gemini_api_key")
            ok, models, err = list_gemini_models(key)
            if not ok:
                return False, err
            if models:
                cur = str(self.config.get("ai", "gemini_model", "gemini-3.5-flash-lite"))
                note = f" (current '{cur}' is available)" if cur in models else f" (note: '{cur}' not in list — try {models[0]})"
                return True, f"Connected to Google Gemini API!{note}\nSample models: {', '.join(models[:6])}"
            return True, "Connected to Google Gemini API successfully."
        return False, f"Unknown provider: {provider}"

    def chat(self, messages: List[Dict[str, Any]], use_tools: bool = True) -> LLMResponse:
        provider = str(self.config.get("ai", "provider", "ollama"))
        if provider == "ollama":
            return self._chat_ollama(messages, use_tools)
        if provider == "openai_compatible":
            return self._chat_openai_compat(messages, use_tools)
        if provider == "gemini":
            return self._chat_gemini(messages, use_tools)
        return LLMResponse(error=f"Unsupported AI provider: {provider}")

    def _chat_ollama(self, messages: List[Dict[str, Any]], use_tools: bool) -> LLMResponse:
        base_url = str(self.config.get("ai", "ollama_url", "http://127.0.0.1:11434")).rstrip("/")
        model = str(self.config.get("ai", "ollama_model", "llama3.2"))
        temp = float(self.config.get("ai", "temperature", 0.6))
        timeout_s = float(self.config.get("ai", "timeout_s", 60))

        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temp},
        }
        if use_tools:
            payload["tools"] = openai_tools_payload()

        try:
            resp = httpx.post(f"{base_url}/api/chat", json=payload, timeout=timeout_s)
            # If the selected local model does not support native tool calling, retry without tools param
            if resp.status_code == 400 and use_tools and "tool" in resp.text.lower():
                payload.pop("tools", None)
                resp = httpx.post(f"{base_url}/api/chat", json=payload, timeout=timeout_s)
            resp.raise_for_status()
            data = resp.json()
        except httpx.ConnectError:
            return LLMResponse(
                provider="ollama",
                model=model,
                error=(
                    f"Ollama is not reachable at {base_url}. "
                    "Start Ollama (e.g. `ollama serve`) and ensure a model is installed (`ollama pull llama3.2`), "
                    "or switch to a cloud provider in Settings → AI Model."
                ),
            )
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:250] if exc.response is not None else str(exc)
            return LLMResponse(provider="ollama", model=model, error=f"Ollama error ({exc.response.status_code}): {detail}")
        except Exception as exc:
            return LLMResponse(provider="ollama", model=model, error=f"Ollama request failed: {exc}")

        msg = data.get("message") or {}
        content = str(msg.get("content") or "").strip()
        tool_calls: List[ToolCallRequest] = []
        for i, tc in enumerate(msg.get("tool_calls") or [], start=1):
            fn = tc.get("function") or {}
            name = str(fn.get("name") or "")
            raw_args = fn.get("arguments") or {}
            if isinstance(raw_args, str):
                try:
                    raw_args = json.loads(raw_args)
                except Exception:
                    raw_args = {}
            if name:
                tool_calls.append(ToolCallRequest(id=f"ollama_{i}", name=name, arguments=raw_args if isinstance(raw_args, dict) else {}))

        if not tool_calls and content:
            content, tool_calls = extract_json_tool_calls(content)

        return LLMResponse(content=content, tool_calls=tool_calls, provider="ollama", model=model)

    def _chat_openai_compat(self, messages: List[Dict[str, Any]], use_tools: bool) -> LLMResponse:
        base_url = str(self.config.get("ai", "openai_base_url", "https://api.openai.com/v1")).rstrip("/")
        model = str(self.config.get("ai", "openai_model", "gpt-4o-mini"))
        temp = float(self.config.get("ai", "temperature", 0.6))
        timeout_s = float(self.config.get("ai", "timeout_s", 60))
        api_key = self.secrets.get_secret("openai_api_key")

        if not api_key:
            return LLMResponse(
                provider="openai_compatible",
                model=model,
                error="No API key configured. Add your key in Settings → AI Model (stored securely in Windows Credential Vault).",
            )

        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temp,
        }
        if use_tools:
            payload["tools"] = openai_tools_payload()
            payload["tool_choice"] = "auto"

        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        try:
            resp = httpx.post(f"{base_url}/chat/completions", json=payload, headers=headers, timeout=timeout_s)
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:250] if exc.response is not None else str(exc)
            return LLMResponse(provider="openai_compatible", model=model, error=f"API error ({exc.response.status_code}): {detail}")
        except Exception as exc:
            return LLMResponse(provider="openai_compatible", model=model, error=f"API request failed: {exc}")

        choices = data.get("choices") or []
        if not choices:
            return LLMResponse(provider="openai_compatible", model=model, error="Empty response from API.")
        msg = choices[0].get("message") or {}
        content = str(msg.get("content") or "").strip()
        tool_calls: List[ToolCallRequest] = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except Exception:
                args = {}
            if fn.get("name"):
                tool_calls.append(ToolCallRequest(id=str(tc.get("id") or ""), name=str(fn["name"]), arguments=args))

        return LLMResponse(content=content, tool_calls=tool_calls, provider="openai_compatible", model=model)

    def _chat_gemini(self, messages: List[Dict[str, Any]], use_tools: bool) -> LLMResponse:
        model = str(self.config.get("ai", "gemini_model", "gemini-3.5-flash-lite")).removeprefix("models/")
        temp = float(self.config.get("ai", "temperature", 0.6))
        timeout_s = float(self.config.get("ai", "timeout_s", 60))
        api_key = self.secrets.get_secret("gemini_api_key")

        if not api_key:
            return LLMResponse(
                provider="gemini",
                model=model,
                error="No Gemini API key configured. Add it in Settings → AI Model.",
            )
        if not is_chat_gemini_model(model):
            return LLMResponse(
                provider="gemini",
                model=model,
                error=(
                    f"'{model}' is a specialized (e.g. TTS/image) model and cannot be used for chat or tool calling. "
                    "Switch to 'gemini-2.5-flash' or 'gemini-2.5-pro' in Settings → AI Model."
                ),
            )

        system_parts: List[str] = []
        contents: List[Dict[str, Any]] = []
        for m in messages:
            role = m.get("role")
            if role == "system":
                system_parts.append(str(m.get("content", "")))
            elif role == "user":
                contents.append({"role": "user", "parts": [{"text": str(m.get("content", ""))}]})
            elif role == "assistant":
                parts: List[Dict[str, Any]] = []
                if m.get("content"):
                    parts.append({"text": str(m["content"])})
                for tc in m.get("tool_calls") or []:
                    fn = tc.get("function") or {}
                    args = fn.get("arguments") or {}
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except Exception:
                            args = {}
                    part_obj: Dict[str, Any] = {"functionCall": {"name": fn.get("name", ""), "args": args}}
                    sig = tc.get("thought_signature") or fn.get("thought_signature")
                    if sig:
                        part_obj["thoughtSignature"] = sig
                    parts.append(part_obj)
                if parts:
                    contents.append({"role": "model", "parts": parts})
            elif role == "tool":
                fr_part = {
                    "functionResponse": {
                        "name": str(m.get("name", "tool")),
                        "response": {"result": str(m.get("content", ""))},
                    }
                }
                # Group consecutive tool responses into a single user turn (Gemini REST requirement)
                if contents and contents[-1]["role"] == "user" and any("functionResponse" in p for p in contents[-1]["parts"]):
                    contents[-1]["parts"].append(fr_part)
                else:
                    contents.append({"role": "user", "parts": [fr_part]})

        payload: Dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": temp},
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n".join(system_parts)}]}
        if use_tools:
            payload["tools"] = gemini_tools_payload()

        url_tpl = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}

        # If the selected model hits a demand spike (HTTP 503) or rate limit (HTTP 429),
        # automatically try lightweight low-quota Gemini fallbacks in order.
        fallback_order = [
            model,
            "gemini-3.1-flash-lite",
            "gemini-flash-lite-latest",
            "gemini-3.5-flash-lite",
            "gemini-3.5-flash",
        ]
        tried: List[str] = []
        candidates_to_try: List[str] = []
        for cand in fallback_order:
            if cand not in candidates_to_try and is_chat_gemini_model(cand):
                candidates_to_try.append(cand)

        data: Optional[Dict[str, Any]] = None
        used_model = model
        last_err = ""
        for cand in candidates_to_try:
            tried.append(cand)
            try:
                resp = httpx.post(url_tpl.format(model=cand), headers=headers, json=payload, timeout=timeout_s)
                if resp.status_code in (429, 503):
                    last_err = f"{cand} busy (HTTP {resp.status_code})"
                    continue
                if resp.status_code == 404 and cand != model:
                    continue
                resp.raise_for_status()
                data = resp.json()
                used_model = cand
                break
            except httpx.HTTPStatusError as exc:
                detail = exc.response.text[:300] if exc.response is not None else str(exc)
                return LLMResponse(provider="gemini", model=cand, error=f"Gemini error ({exc.response.status_code}): {detail}")
            except httpx.TimeoutException:
                last_err = f"{cand} timed out"
                continue
            except Exception as exc:
                return LLMResponse(provider="gemini", model=cand, error=f"Gemini request failed: {exc}")

        if data is None:
            return LLMResponse(
                provider="gemini",
                model=model,
                error=(
                    f"Gemini models are temporarily busy ({last_err}). "
                    f"Tried: {', '.join(tried)}. Try again in a few seconds or switch to Ollama in Settings."
                ),
            )

        cands = data.get("candidates") or []
        if not cands:
            return LLMResponse(provider="gemini", model=used_model, error="Empty response from Gemini.")
        parts = (cands[0].get("content") or {}).get("parts") or []
        text_chunks: List[str] = []
        tool_calls: List[ToolCallRequest] = []
        for idx, pt in enumerate(parts, start=1):
            if "text" in pt and not pt.get("thought"):
                text_chunks.append(str(pt["text"]))
            elif "functionCall" in pt:
                fc = pt["functionCall"]
                tool_calls.append(ToolCallRequest(
                    id=f"gem_{idx}",
                    name=str(fc.get("name", "")),
                    arguments=dict(fc.get("args") or {}),
                    thought_signature=str(pt.get("thoughtSignature") or ""),
                ))
        return LLMResponse(content="\n".join(text_chunks).strip(), tool_calls=tool_calls, provider="gemini", model=used_model)
