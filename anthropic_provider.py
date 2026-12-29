"""Anthropic (Claude) as an optional, paid provider behind Prometheus's OpenAI-shaped router.

The router and everything that reads it (terminal loop, HUD, desktop) speak the OpenAI chat shape:
`choices[0].message` / `choices[0].delta` with `content` and `tool_calls`. This module talks to the
Anthropic Messages API through the official `anthropic` SDK and translates both ways, so nothing else
in Prometheus has to change:

* requests: OpenAI messages and function tools -> Anthropic `system`, `messages` (text, images,
  tool_use, tool_result blocks) and `tools` (`input_schema`);
* responses: Anthropic content -> an OpenAI-shaped response, or a stream of OpenAI-shaped chunks.

Claude's own content blocks (its thinking, text, tool calls and any refusal-fallback marker) are kept,
keyed by the tool calls and text they produced, and replayed unchanged when that assistant turn comes
back in the history: the API asks for them unchanged. The core rebuilds its system prompt each turn,
which invalidates earlier blocks, so every request also sets
`thinking.block_binding.prefix_mismatch_behavior: "drop_block"`: blocks whose conversation changed are
dropped by the API instead of failing the request.

Used only when the owner has saved an Anthropic key and switched paid providers on (see
`prometheus.ROUTING`). The key comes from the environment (the system credential store loads it) and is
never logged or put in an error.

API shapes follow the Anthropic Python SDK documentation as of 2026-12-29 (streaming events,
`output_config.effort`, adaptive thinking, `fallbacks="default"` under beta
`server-side-fallback-2026-07-01`, `block_binding` under beta `thinking-binding-controls-2026-08-01`).
No live request has been made from the build environment.
"""

from __future__ import annotations

import json
import logging
import os
import re
from collections import OrderedDict
from types import SimpleNamespace
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

logger = logging.getLogger("prometheus.anthropic")

KEY_ENV = "ANTHROPIC_API_KEY"
BASE_URL = "https://api.anthropic.com"
DEFAULT_MODEL = "claude-opus-5-6"
EFFORTS = ("low", "medium", "high", "xhigh", "max")
DEFAULT_EFFORT = "medium"
#: adaptive thinking counts against max_tokens; the core's own caps are sized for models that don't think
MIN_MAX_TOKENS = 16000
FALLBACK_BETA = "server-side-fallback-2026-07-01"
BINDING_BETA = "thinking-binding-controls-2026-08-01"
#: models with no server-side refusal fallback
NO_SERVER_FALLBACK = ("claude-haiku",)
_ID_OK = re.compile(r"[^A-Za-z0-9_-]")
_DATA_URL = re.compile(r"^data:(image/(?:png|jpeg|gif|webp));base64,(.+)$", re.S)
_STOP = {"end_turn": "stop", "stop_sequence": "stop", "pause_turn": "stop", "tool_use": "tool_calls",
         "max_tokens": "length", "refusal": "content_filter", "model_context_window_exceeded": "length"}


def _ns(**kw) -> SimpleNamespace:
    return SimpleNamespace(**kw)


def _tool_id(raw: Any, n: int) -> str:
    s = _ID_OK.sub("_", str(raw or ""))[:64]
    return s or f"call_{n}"


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(p.get("text", "")) for p in content if isinstance(p, dict) and p.get("type") == "text")
    return "" if content is None else str(content)


def _user_blocks(content: Any) -> List[Dict[str, Any]]:
    if not isinstance(content, list):
        t = _text_of(content)
        return [{"type": "text", "text": t}] if t.strip() else []
    out: List[Dict[str, Any]] = []
    for part in content:
        if not isinstance(part, dict):
            continue
        if part.get("type") == "text" and str(part.get("text", "")).strip():
            out.append({"type": "text", "text": str(part["text"])})
        elif part.get("type") == "image_url":
            url = str((part.get("image_url") or {}).get("url", ""))
            m = _DATA_URL.match(url)
            if m:
                out.append({"type": "image", "source": {"type": "base64", "media_type": m.group(1), "data": m.group(2)}})
            elif url.startswith("https://"):
                out.append({"type": "image", "source": {"type": "url", "url": url}})
    return out


def convert_tools(tools: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    out = []
    for t in tools or []:
        fn = t.get("function") if isinstance(t, dict) and t.get("type") == "function" else None
        if not fn or not fn.get("name"):
            continue
        schema = dict(fn.get("parameters") or {})
        schema.setdefault("type", "object")
        schema.setdefault("properties", {})
        out.append({"name": str(fn["name"]), "description": str(fn.get("description") or ""), "input_schema": schema})
    return out


class BlockMemory:
    """Claude's raw content blocks per assistant turn, so the turn can be replayed unchanged. Keyed by the
    turn's tool-call ids, or by its text when it made no calls. Bounded; lives for this process only."""

    def __init__(self, limit: int = 256):
        self.limit = limit
        self._d: "OrderedDict[str, list]" = OrderedDict()

    @staticmethod
    def key(text: str, call_ids: List[str]) -> str:
        return "calls:" + ",".join(call_ids) if call_ids else "text:" + text.strip()[:4000]

    def put(self, text: str, call_ids: List[str], blocks: list) -> None:
        if not blocks:
            return
        k = self.key(text, call_ids)
        self._d[k] = list(blocks)
        self._d.move_to_end(k)
        while len(self._d) > self.limit:
            self._d.popitem(last=False)

    def get(self, text: str, call_ids: List[str]) -> Optional[list]:
        return self._d.get(self.key(text, call_ids))


def convert_messages(messages: List[Dict[str, Any]], memory: Optional[BlockMemory] = None) -> Tuple[str, List[Dict[str, Any]]]:
    """OpenAI chat messages -> (system, Anthropic messages). Leading system messages become `system`; later
    ones stay as mid-conversation system messages. Consecutive same-role turns are merged."""
    system_parts: List[str] = []
    out: List[Dict[str, Any]] = []
    seen_other = False
    n = 0

    def add(role: str, blocks: list) -> None:
        if not blocks:
            return
        if out and out[-1]["role"] == role and role != "system":
            out[-1]["content"].extend(blocks)
        else:
            out.append({"role": role, "content": list(blocks)})

    for m in messages:
        role = m.get("role")
        if role == "system":
            text = _text_of(m.get("content"))
            if not seen_other:
                if text.strip():
                    system_parts.append(text)
            elif text.strip():
                out.append({"role": "system", "content": text})
            continue
        seen_other = True
        if role == "user":
            add("user", _user_blocks(m.get("content")))
        elif role == "assistant":
            text = _text_of(m.get("content"))
            calls = m.get("tool_calls") or []
            ids = []
            for c in calls:
                n += 1
                ids.append(_tool_id(c.get("id"), n))
            cached = memory.get(text, ids) if memory else None
            if cached is not None:
                add("assistant", cached)
                continue
            blocks: list = [{"type": "text", "text": text}] if text.strip() else []
            for c, tid in zip(calls, ids):
                fn = c.get("function") or {}
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except (TypeError, ValueError):
                    args = {}
                blocks.append({"type": "tool_use", "id": tid, "name": str(fn.get("name") or "unknown_tool"),
                               "input": args if isinstance(args, dict) else {"value": args}})
            add("assistant", blocks or [{"type": "text", "text": "(no reply)"}])
        elif role == "tool":
            n += 1
            add("user", [{"type": "tool_result", "tool_use_id": _tool_id(m.get("tool_call_id"), n),
                          "content": _text_of(m.get("content")) or "(empty result)"}])
    if out and out[0]["role"] != "user":
        out.insert(0, {"role": "user", "content": [{"type": "text", "text": "(The conversation continues.)"}]})
    return "\n\n".join(system_parts), out


def _block_type(b: Any) -> str:
    return str(getattr(b, "type", None) or (b.get("type") if isinstance(b, dict) else ""))


def _refusal_text(stop_details: Any) -> str:
    cat = getattr(stop_details, "category", None) if stop_details is not None else None
    return "Claude declined this request" + (f" ({cat})." if cat else ".") + " Nothing was changed."


class AnthropicClient:
    """Same surface as prometheus.MultiProviderClient: provider, default_model, client, completion(),
    generate(). `effort` sets output_config.effort; `usage_hook(model, response)` is called once per
    request, streamed ones included, with an OpenAI-shaped usage block."""

    provider = "anthropic"

    def __init__(self, model: Optional[str] = None, sdk_client: Any = None):
        if sdk_client is None:
            try:
                import anthropic
            except ImportError:
                raise ImportError("The 'anthropic' package is required for the Anthropic provider. Run: pip install anthropic") from None
            sdk_client = anthropic.Anthropic(api_key=os.getenv(KEY_ENV, "").strip() or None, timeout=120.0, max_retries=2)
        self.client = sdk_client
        self.default_model = model or DEFAULT_MODEL
        self.effort = DEFAULT_EFFORT
        self.memory = BlockMemory()
        self.usage_hook: Callable[[str, Any], None] = lambda model, resp: None
        self._no_extras: set = set()  # models that refused the beta extras: send without them

    # --- request ---
    def _params(self, messages, tools, max_tokens: int, model: str, effort: Optional[str]) -> Dict[str, Any]:
        system, msgs = convert_messages(messages, self.memory)
        p: Dict[str, Any] = {"model": model, "max_tokens": max(int(max_tokens or 0), MIN_MAX_TOKENS), "messages": msgs,
                             "output_config": {"effort": effort if effort in EFFORTS else self.effort}}
        if system:
            p["system"] = system
        ts = convert_tools(tools)
        if ts:
            p["tools"] = ts
        if model not in self._no_extras:
            betas = [BINDING_BETA]
            p["thinking"] = {"type": "adaptive", "block_binding": {"prefix_mismatch_behavior": "drop_block"}}
            if not model.startswith(NO_SERVER_FALLBACK):
                betas.append(FALLBACK_BETA)
                p["fallbacks"] = "default"
            p["betas"] = betas
        return p

    def _extras_refused(self, e: Exception, model: str) -> bool:
        """A 400 that names the beta extras: remember to send this model's requests without them."""
        status = getattr(e, "status_code", None)
        msg = str(e)
        if status == 400 and model not in self._no_extras and any(w in msg for w in ("block_binding", "fallbacks", "anthropic-beta", "beta")):
            self._no_extras.add(model)
            logger.warning("[ANTHROPIC] %s refused the beta extras; continuing without them.", model)
            return True
        return False

    # --- response ---
    def _remember(self, content: list) -> Tuple[str, list]:
        text = "".join(getattr(b, "text", "") for b in content if _block_type(b) == "text")
        calls = [b for b in content if _block_type(b) == "tool_use"]
        self.memory.put(text, [str(getattr(b, "id", "")) for b in calls], content)
        return text, calls

    @staticmethod
    def _usage(msg: Any) -> SimpleNamespace:
        u = getattr(msg, "usage", None)
        inp = int(getattr(u, "input_tokens", 0) or 0) + int(getattr(u, "cache_read_input_tokens", 0) or 0) + int(getattr(u, "cache_creation_input_tokens", 0) or 0)
        out = int(getattr(u, "output_tokens", 0) or 0)
        return _ns(prompt_tokens=inp, completion_tokens=out, total_tokens=inp + out)

    def _shape(self, msg: Any) -> SimpleNamespace:
        text, calls = self._remember(list(getattr(msg, "content", []) or []))
        stop = getattr(msg, "stop_reason", None)
        if stop == "refusal" and not text and not calls:
            text = _refusal_text(getattr(msg, "stop_details", None))
        tool_calls = [_ns(id=str(b.id), type="function", function=_ns(name=str(b.name), arguments=json.dumps(b.input or {})))
                      for b in calls] or None
        message = _ns(role="assistant", content=text or None, tool_calls=tool_calls)
        return _ns(choices=[_ns(index=0, message=message, finish_reason=_STOP.get(stop or "", "stop"))],
                   usage=self._usage(msg), model=getattr(msg, "model", None))

    # --- public ---
    def completion(self, messages: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]] = None, max_tokens: int = 1200,
                   model: Optional[str] = None, fallback_models: Optional[List[str]] = None, stream: bool = False,
                   effort: Optional[str] = None, **_ignored) -> Any:
        use_model = model or self.default_model
        if stream:
            return self._stream(messages, tools, max_tokens, use_model, effort)
        for attempt in (1, 2):
            try:
                msg = self.client.beta.messages.create(**self._params(messages, tools, max_tokens, use_model, effort))
                break
            except Exception as e:
                if attempt == 1 and self._extras_refused(e, use_model):
                    continue
                raise
        shaped = self._shape(msg)
        try:
            self.usage_hook(use_model, shaped)
        except Exception:
            pass
        return shaped

    def _stream(self, messages, tools, max_tokens: int, model: str, effort: Optional[str]) -> Iterator[SimpleNamespace]:
        def chunk(content: Optional[str] = None, calls: Optional[list] = None, finish: Optional[str] = None) -> SimpleNamespace:
            return _ns(choices=[_ns(index=0, delta=_ns(role="assistant", content=content, tool_calls=calls), finish_reason=finish)])

        def gen() -> Iterator[SimpleNamespace]:
            params = self._params(messages, tools, max_tokens, model, effort)
            for attempt in (1, 2):
                try:
                    mgr = self.client.beta.messages.stream(**params)
                    stream = mgr.__enter__()
                    break
                except Exception as e:
                    if attempt == 1 and self._extras_refused(e, model):
                        params = self._params(messages, tools, max_tokens, model, effort)
                        continue
                    raise
            index_of: Dict[int, int] = {}  # Anthropic block index -> OpenAI tool_call index
            said_text = False
            final = None
            try:
                for ev in stream:
                    et = getattr(ev, "type", "")
                    if et == "content_block_start" and _block_type(ev.content_block) == "tool_use":
                        i = index_of[ev.index] = len(index_of)
                        b = ev.content_block
                        yield chunk(calls=[_ns(index=i, id=str(b.id), type="function", function=_ns(name=str(b.name), arguments=""))])
                    elif et == "content_block_delta":
                        d = ev.delta
                        dt = getattr(d, "type", "")
                        if dt == "text_delta" and d.text:
                            said_text = True
                            yield chunk(content=d.text)
                        elif dt == "input_json_delta" and ev.index in index_of and d.partial_json:
                            yield chunk(calls=[_ns(index=index_of[ev.index], id=None, type="function", function=_ns(name=None, arguments=d.partial_json))])
                final = stream.get_final_message()
            finally:
                mgr.__exit__(None, None, None)
            stop = getattr(final, "stop_reason", None)
            if final is not None:
                self._remember(list(final.content or []))
                if stop == "refusal" and not said_text and not index_of:
                    yield chunk(content=_refusal_text(getattr(final, "stop_details", None)))
                try:
                    self.usage_hook(model, _ns(usage=self._usage(final)))
                except Exception:
                    pass
            yield chunk(finish=_STOP.get(stop or "", "stop"))

        return gen()

    def generate(self, prompt_or_messages, history: Optional[List[Dict[str, Any]]] = None, **kwargs) -> str:
        if isinstance(prompt_or_messages, str):
            messages = list(history or []) + [{"role": "user", "content": prompt_or_messages}]
        else:
            messages = prompt_or_messages
        r = self.completion(messages=messages, **kwargs)
        return r.choices[0].message.content or ""


__all__ = ["AnthropicClient", "convert_messages", "convert_tools", "BlockMemory", "DEFAULT_MODEL", "KEY_ENV"]
