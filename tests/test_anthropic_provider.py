"""Presence Phase H: the optional Anthropic provider and the routing profiles. The SDK client is a stand-in:
api.anthropic.com is not reachable from the test machines and no paid request is made."""

import json
import os
import sys
from types import SimpleNamespace as NS

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import anthropic_provider as A  # noqa: E402


# ---------------------------------------------------------------- translation
def test_messages_translate_to_anthropic_shape():
    hist = [
        {"role": "system", "content": "You are PROMETHEUS."},
        {"role": "system", "content": "Recalled: the owner likes tea."},
        {"role": "user", "content": "Read a.txt"},
        {"role": "assistant", "content": "Reading.", "tool_calls": [
            {"id": "call_1", "type": "function", "function": {"name": "read_file", "arguments": '{"path": "a.txt"}'}},
            {"id": "call.2!", "type": "function", "function": {"name": "list_dir", "arguments": "not json"}}]},
        {"role": "tool", "tool_call_id": "call_1", "content": "hello"},
        {"role": "tool", "tool_call_id": "call.2!", "content": ""},
        {"role": "user", "content": [{"type": "text", "text": "And this picture"},
                                     {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]},
        {"role": "system", "content": "Mid-conversation note."},
        {"role": "user", "content": "  "},
    ]
    system, msgs = A.convert_messages(hist)
    assert system == "You are PROMETHEUS.\n\nRecalled: the owner likes tea."
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "system"]
    tu = msgs[1]["content"]
    assert tu[0] == {"type": "text", "text": "Reading."}
    assert tu[1] == {"type": "tool_use", "id": "call_1", "name": "read_file", "input": {"path": "a.txt"}}
    assert tu[2]["id"] == "call_2_" and tu[2]["input"] == {}
    res = msgs[2]["content"]                      # both results and the next user turn merged into one user turn
    assert res[0] == {"type": "tool_result", "tool_use_id": "call_1", "content": "hello"}
    assert res[1] == {"type": "tool_result", "tool_use_id": "call_2_", "content": "(empty result)"}
    assert res[2] == {"type": "text", "text": "And this picture"}
    assert res[3] == {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}}
    assert msgs[3] == {"role": "system", "content": "Mid-conversation note."}


def test_history_starting_with_the_assistant_gets_a_user_turn_first():
    _, msgs = A.convert_messages([{"role": "assistant", "content": "Hello again."}])
    assert msgs[0]["role"] == "user" and msgs[1] == {"role": "assistant", "content": [{"type": "text", "text": "Hello again."}]}


def test_tools_translate():
    tools = [{"type": "function", "function": {"name": "read_file", "description": "Read", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}}},
             {"type": "function", "function": {"name": "now"}}, {"type": "other"}]
    out = A.convert_tools(tools)
    assert out[0] == {"name": "read_file", "description": "Read", "input_schema": {"type": "object", "properties": {"path": {"type": "string"}}}}
    assert out[1]["input_schema"] == {"type": "object", "properties": {}} and len(out) == 2


# ---------------------------------------------------------------- a stand-in SDK
def _block(**kw):
    return NS(**kw)


def _message(content, stop="end_turn", model="claude-opus-5-6", details=None):
    return NS(content=content, stop_reason=stop, stop_details=details, model=model,
              usage=NS(input_tokens=100, output_tokens=20, cache_read_input_tokens=5, cache_creation_input_tokens=0))


class _Stream:
    def __init__(self, events, final):
        self.events, self.final, self.closed = events, final, False

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.closed = True

    def __iter__(self):
        return iter(self.events)

    def get_final_message(self):
        return self.final


class FakeSDK:
    def __init__(self, replies=(), streams=(), fail_first=None):
        self.calls, self.replies, self.streams, self.fail_first = [], list(replies), list(streams), fail_first
        self.beta = NS(messages=NS(create=self._create, stream=self._stream))

    def _maybe_fail(self):
        if self.fail_first is not None:
            e, self.fail_first = self.fail_first, None
            raise e

    def _create(self, **kw):
        self.calls.append(kw)
        self._maybe_fail()
        return self.replies.pop(0)

    def _stream(self, **kw):
        self.calls.append(kw)
        self._maybe_fail()
        return self.streams.pop(0)


class _HTTP400(Exception):
    status_code = 400


TOOL_REPLY = [_block(type="thinking", thinking="", signature="sig"), _block(type="text", text="Let me look."),
              _block(type="tool_use", id="toolu_01", name="read_file", input={"path": "a.txt"})]


def test_completion_request_and_response():
    sdk = FakeSDK(replies=[_message(TOOL_REPLY, stop="tool_use")])
    c = A.AnthropicClient(sdk_client=sdk)
    seen = []
    c.usage_hook = lambda m, r: seen.append((m, r.usage.prompt_tokens, r.usage.completion_tokens))
    r = c.completion([{"role": "system", "content": "S"}, {"role": "user", "content": "hi"}],
                     tools=[{"type": "function", "function": {"name": "read_file", "parameters": {}}}], max_tokens=1200, effort="high")
    kw = sdk.calls[0]
    assert kw["model"] == "claude-opus-5-6" and kw["max_tokens"] == A.MIN_MAX_TOKENS and kw["system"] == "S"
    assert kw["output_config"] == {"effort": "high"} and kw["tools"][0]["name"] == "read_file"
    assert kw["thinking"] == {"type": "adaptive", "block_binding": {"prefix_mismatch_behavior": "drop_block"}}
    assert kw["fallbacks"] == "default" and set(kw["betas"]) == {A.BINDING_BETA, A.FALLBACK_BETA}
    msg = r.choices[0].message
    assert msg.content == "Let me look." and r.choices[0].finish_reason == "tool_calls"
    assert msg.tool_calls[0].id == "toolu_01" and json.loads(msg.tool_calls[0].function.arguments) == {"path": "a.txt"}
    assert seen == [("claude-opus-5-6", 105, 20)]


def test_haiku_gets_no_server_fallback_and_effort_defaults_to_medium():
    sdk = FakeSDK(replies=[_message([_block(type="text", text="ok")], model="claude-haiku-5-5")])
    A.AnthropicClient(sdk_client=sdk).completion([{"role": "user", "content": "hi"}], model="claude-haiku-5-5")
    kw = sdk.calls[0]
    assert "fallbacks" not in kw and kw["betas"] == [A.BINDING_BETA] and kw["output_config"] == {"effort": "medium"}


def test_claudes_own_blocks_are_replayed_unchanged():
    sdk = FakeSDK(replies=[_message(TOOL_REPLY, stop="tool_use"), _message([_block(type="text", text="Done.")])])
    c = A.AnthropicClient(sdk_client=sdk)
    r = c.completion([{"role": "user", "content": "read a.txt"}])
    tc = r.choices[0].message.tool_calls[0]
    history = [{"role": "user", "content": "read a.txt"},
               {"role": "assistant", "content": "Let me look.", "tool_calls": [
                   {"id": tc.id, "type": "function", "function": {"name": tc.function.name, "arguments": tc.function.arguments}}]},
               {"role": "tool", "tool_call_id": tc.id, "content": "hello"}]
    c.completion(history)
    replayed = sdk.calls[1]["messages"][1]["content"]
    assert replayed == TOOL_REPLY and replayed[0].type == "thinking"     # the same block objects, thinking included


def test_a_model_that_refuses_the_beta_extras_is_retried_without_them():
    sdk = FakeSDK(replies=[_message([_block(type="text", text="ok")])], fail_first=_HTTP400("block_binding: Extra inputs are not permitted"))
    c = A.AnthropicClient(sdk_client=sdk)
    assert c.completion([{"role": "user", "content": "hi"}]).choices[0].message.content == "ok"
    assert "betas" in sdk.calls[0] and "betas" not in sdk.calls[1] and "thinking" not in sdk.calls[1]


def test_other_errors_are_not_retried():
    sdk = FakeSDK(fail_first=_HTTP400("messages: at least one message is required"))
    with pytest.raises(_HTTP400):
        A.AnthropicClient(sdk_client=sdk).completion([{"role": "user", "content": "hi"}])
    assert len(sdk.calls) == 1


def _events():
    return [
        NS(type="message_start"),
        NS(type="content_block_start", index=0, content_block=_block(type="thinking")),
        NS(type="content_block_delta", index=0, delta=NS(type="thinking_delta", thinking="")),
        NS(type="content_block_start", index=1, content_block=_block(type="text")),
        NS(type="content_block_delta", index=1, delta=NS(type="text_delta", text="Let me ")),
        NS(type="content_block_delta", index=1, delta=NS(type="text_delta", text="look.")),
        NS(type="content_block_start", index=2, content_block=_block(type="tool_use", id="toolu_01", name="read_file")),
        NS(type="content_block_delta", index=2, delta=NS(type="input_json_delta", partial_json='{"path": ')),
        NS(type="content_block_delta", index=2, delta=NS(type="input_json_delta", partial_json='"a.txt"}')),
        NS(type="message_delta"),
    ]


def test_stream_yields_openai_shaped_chunks_the_core_can_read():
    import prometheus as p

    s = _Stream(_events(), _message(TOOL_REPLY, stop="tool_use"))
    sdk = FakeSDK(streams=[s])
    c = A.AnthropicClient(sdk_client=sdk)
    used = []
    c.usage_hook = lambda m, r: used.append(r.usage.total_tokens)
    content, calls = p._consume_stream(c.completion([{"role": "user", "content": "hi"}], stream=True))
    assert content == "Let me look."
    assert calls == [{"id": "toolu_01", "name": "read_file", "arguments": '{"path": "a.txt"}'}]
    assert s.closed and used == [125]
    assert c.memory.get("Let me look.", ["toolu_01"]) == TOOL_REPLY


def test_a_refusal_with_no_output_is_said_in_words():
    final = _message([], stop="refusal", details=NS(category="cyber", explanation="x"))
    sdk = FakeSDK(streams=[_Stream([NS(type="message_start")], final)])
    chunks = list(A.AnthropicClient(sdk_client=sdk).completion([{"role": "user", "content": "hi"}], stream=True))
    text = "".join(ch.choices[0].delta.content or "" for ch in chunks)
    assert "declined" in text and "cyber" in text and chunks[-1].choices[0].finish_reason == "content_filter"


# ---------------------------------------------------------------- routing profiles
class FakeClient:
    def __init__(self, name, fail=None):
        self.provider, self.default_model, self.fail, self.calls = name, f"{name}-default", fail, []

    def completion(self, **kw):
        self.calls.append(kw)
        if self.fail:
            raise self.fail
        return NS(choices=[NS(message=NS(content=self.provider, tool_calls=None))], usage=None)


class _RateLimited(Exception):
    status_code = 429


@pytest.fixture
def router(tmp_path, monkeypatch):
    import prometheus as p

    monkeypatch.setattr(p, "USAGE_LOG_FILE", str(tmp_path / "usage.jsonl"))
    saved = dict(p.ROUTING), list(p.PROVIDER_PRIORITY)

    def make(names, fail=()):
        r = p.RotatingLLMRouter.__new__(p.RotatingLLMRouter)
        r._clients = {n: FakeClient(n, _RateLimited("rate limit") if n in fail else None) for n in names}
        r._cooldowns, r._usage_totals = {}, {}
        r.last_used_provider = r.last_used_model = r.last_fallback = None
        if "anthropic" in r._clients:
            r._clients["anthropic"].usage_hook = lambda m, resp: None
        return r

    yield p, make
    p.ROUTING.update(saved[0])
    p.PROVIDER_PRIORITY[:] = saved[1]


ALL = ["openrouter", "groq", "cerebras", "ollama", "anthropic"]


def test_paid_off_never_plans_anthropic_in_any_profile(router):
    p, make = router
    p.PROVIDER_PRIORITY[:] = ["anthropic", "groq", "openrouter", "cerebras"]
    r = make(ALL)
    for prof in p.ROUTING_PROFILES:
        p.set_routing(prof, False)
        assert "anthropic" not in r._plan(), prof


def test_profiles_order_and_claude_tier(router):
    p, make = router
    p.PROVIDER_PRIORITY[:] = ["groq", "openrouter", "cerebras"]
    r = make(ALL)
    p.set_routing("fast", True)
    assert r._plan()[:3] == ["anthropic", "groq", "cerebras"]
    r.completion(messages=[{"role": "user", "content": "hi"}])
    assert r._clients["anthropic"].calls[0]["model"] == "claude-haiku-5-5" and r._clients["anthropic"].calls[0]["effort"] == "low"
    p.set_routing("heavy", True)
    r.completion(messages=[{"role": "user", "content": "hi"}])
    assert r._clients["anthropic"].calls[1]["model"] == "claude-opus-5-6" and r._clients["anthropic"].calls[1]["effort"] == "high"
    assert r.last_used_model == "claude-opus-5-6" and r.routing_status()["anthropic_effort"] == "high"
    p.set_routing("standard", True)
    assert r.provider == "anthropic" and r.default_model == "claude-sonnet-5-6"
    p.set_routing("standard", False)
    assert r._plan() == ["groq", "openrouter", "cerebras", "ollama"] and r.default_model == "groq-default"
    p.set_routing("local", True)
    assert r._plan() == ["ollama"]


def test_a_free_provider_never_falls_back_to_a_paid_one(router):
    p, make = router
    p.PROVIDER_PRIORITY[:] = ["groq", "openrouter", "cerebras"]
    p.set_routing("standard", False)
    r = make(["groq", "anthropic"], fail=("groq",))
    with pytest.raises(_RateLimited):
        r.completion(messages=[{"role": "user", "content": "hi"}])
    assert r._clients["anthropic"].calls == []


def test_paid_first_falls_back_to_free_and_says_so(router):
    p, make = router
    p.set_routing("standard", True)
    r = make(["anthropic", "groq"], fail=("anthropic",))
    out = r.completion(messages=[{"role": "user", "content": "hi"}])
    assert out.choices[0].message.content == "groq"
    assert r.last_fallback == {"from": "anthropic", "to": "groq", "reason": "_RateLimited (HTTP 429)", "cost": "cheaper (free provider)"}
    r.completion(messages=[{"role": "user", "content": "hi"}])      # anthropic now cooling down: groq is first, no fallback
    assert r.last_fallback is None


def test_manual_uses_anthropic_only_where_listed(router):
    p, make = router
    p.set_routing("manual", True)
    p.PROVIDER_PRIORITY[:] = ["groq", "openrouter"]
    r = make(["groq", "anthropic"])
    assert r._plan() == ["groq"]
    p.PROVIDER_PRIORITY[:] = ["groq", "anthropic"]
    assert r._plan() == ["groq", "anthropic"]
    r._clients["anthropic"].calls.clear()
    r.completion(messages=[{"role": "user", "content": "hi"}])
    assert "effort" not in (r._clients["groq"].calls[0])


def test_only_a_paid_key_with_paid_off_explains_itself(router):
    p, make = router
    p.set_routing("standard", False)
    r = make(["anthropic"])
    with pytest.raises(RuntimeError, match="paid providers are switched off"):
        r.completion(messages=[{"role": "user", "content": "hi"}])
    p.set_routing("local", False)
    with pytest.raises(RuntimeError, match="Local profile"):
        r.completion(messages=[{"role": "user", "content": "hi"}])


def test_saved_routing_settings_are_validated():
    import gui_config
    import gui_orb

    assert gui_config._coerce("routing_profile", "HEAVY") == "heavy"
    assert gui_config._coerce("routing_profile", "turbo") == ""
    assert gui_config._coerce("allow_paid_providers", "yes") is False
    cfg = NS(get=lambda k, d=None: {"routing_profile": "", "provider_priority": ["groq"]}.get(k, d))
    assert gui_orb.routing_profile_of(cfg) == "manual"
    cfg = NS(get=lambda k, d=None: {"routing_profile": "", "provider_priority": []}.get(k, d))
    assert gui_orb.routing_profile_of(cfg) == "standard"


def test_the_anthropic_key_is_a_known_provider_key():
    from app.credentials import KNOWN_KEYS

    assert "ANTHROPIC_API_KEY" in KNOWN_KEYS and "paid" in KNOWN_KEYS["ANTHROPIC_API_KEY"]
