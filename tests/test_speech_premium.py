"""Presence Phase G: the optional premium voice (ElevenLabs, the owner's own account). Network is replaced by a
stand-in opener: api.elevenlabs.io is not reachable from the test machines, and no paid call is made."""

import io
import json
import os
import time
import urllib.error

import numpy as np
import pytest

from app.services import speech as S

KEY = "sk_test_0123456789abcdef0123456789abcdef"
VOICE = "JBFqnCBsd6RMkjVDRZzb"


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class Opener:
    def __init__(self, body=b"", error=None):
        self.body, self.error, self.requests = body, error, []

    def __call__(self, req, timeout=None):
        self.requests.append((req, timeout))
        if self.error is not None:
            raise self.error
        return _Resp(self.body)


def _http_error(code, payload):
    return urllib.error.HTTPError("https://api.elevenlabs.io/v1/x", code, "err", {}, io.BytesIO(json.dumps(payload).encode()))


def _engine(opener, consent=True, key=KEY):
    return S.PremiumEngine(key_fn=lambda: key, consent_fn=lambda: consent, opener=opener)


def _pcm(n=2205):
    t = np.arange(n) / S.PREMIUM_RATE
    return (np.sin(2 * np.pi * 220 * t) * 12000).astype("<i2").tobytes()


def test_request_is_the_documented_one_and_audio_is_decoded():
    op = Opener(_pcm())
    eng = _engine(op)
    used = []
    eng.on_usage = used.append
    audio, sr = eng.synth("Hello there.", VOICE, 1.0)
    req, timeout = op.requests[0]
    assert req.full_url == f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE}?output_format=pcm_22050"
    assert req.get_method() == "POST" and timeout == eng.timeout
    assert req.get_header("Xi-api-key") == KEY and req.get_header("Content-type") == "application/json"
    body = json.loads(req.data)
    assert body == {"text": "Hello there.", "model_id": S.PREMIUM_MODEL}          # no voice_settings at 1.0×
    assert sr == 22050 and audio.dtype == np.float32 and len(audio) == 2205 and 0.3 < np.abs(audio).max() <= 1.0
    assert used == [len("Hello there.")]
    eng.synth("Faster.", VOICE, 1.5)
    assert json.loads(op.requests[1][0].data)["voice_settings"] == {"speed": 1.2}  # clamped to ElevenLabs' range
    eng.synth("Slower.", VOICE, 0.5)
    assert json.loads(op.requests[2][0].data)["voice_settings"] == {"speed": 0.7}


def test_nothing_is_sent_without_consent_key_or_a_valid_voice():
    for eng, voice, words in ((_engine(Opener(_pcm()), consent=False), VOICE, "not switched on"),
                              (_engine(Opener(_pcm()), key=""), VOICE, "No ElevenLabs key"),
                              (_engine(Opener(_pcm())), "../../v1/user", "not valid")):
        with pytest.raises(S.SpeechError, match=words):
            eng.synth("Hi.", voice, 1.0)
        assert eng.opener.requests == []


@pytest.mark.parametrize("code,payload,words", [
    (401, {"detail": {"status": "invalid_api_key", "message": "Invalid API key"}}, "refused the key (invalid_api_key)"),
    (429, {"detail": {"status": "too_many_concurrent_requests"}}, "rate limit"),
    (401, {"detail": {"status": "quota_exceeded"}}, "refused the key"),
    (402, {"detail": {"status": "payment_required"}}, "characters or rate limit"),
    (404, {"detail": {"status": "voice_not_found"}}, "does not know this voice"),
    (500, {}, "server problem (HTTP 500)"),
    (422, {"detail": {"status": "<script>x</script>"}}, "rejected the request (HTTP 422)"),
])
def test_errors_are_sentences_without_the_key(code, payload, words):
    eng = _engine(Opener(error=_http_error(code, payload)))
    with pytest.raises(S.SpeechError) as e:
        eng.synth("Hi.", VOICE, 1.0)
    msg = str(e.value)
    assert words in msg and KEY not in msg and "<script>" not in msg


def test_network_failure_and_empty_audio():
    with pytest.raises(S.SpeechError, match="could not be reached"):
        _engine(Opener(error=urllib.error.URLError("no route"))).synth("Hi.", VOICE, 1.0)
    with pytest.raises(S.SpeechError, match="no audio"):
        _engine(Opener(b"")).synth("Hi.", VOICE, 1.0)


def test_list_voices_keeps_only_valid_ids_and_short_names():
    payload = {"voices": [{"voice_id": VOICE, "name": "George"}, {"voice_id": "bad id!", "name": "x"},
                          {"voice_id": "abcdefghij", "name": "  Very   long " + "n" * 100}]}
    op = Opener(json.dumps(payload).encode())
    eng = _engine(op)
    got = eng.list_voices()
    assert got[0] == (VOICE, "George") and got[1][0] == "abcdefghij" and len(got[1][1]) <= 60 and len(got) == 2
    req = op.requests[0][0]
    assert req.full_url == "https://api.elevenlabs.io/v1/voices" and req.get_method() == "GET" and req.data is None
    assert dict(eng.voices()) == dict(got)


class _Local:
    name, online = "local", False

    def __init__(self):
        self.calls = []

    def check(self, voice):
        pass

    def synth(self, text, voice, speed):
        self.calls.append((text, voice))
        return np.zeros(100, np.float32), 16000


class _Player:
    def __init__(self):
        self.played = []

    def play(self, data, sr, level):
        self.played.append((len(data), sr))
        return len(data)

    def abort(self):
        pass


def _service(monkeypatch, tmp_path, local_voices):
    monkeypatch.setattr(S, "installed_voices", lambda d: list(local_voices))
    local = _Local()
    prem = _engine(Opener(error=_http_error(401, {"detail": {"status": "invalid_api_key"}})))
    player = _Player()
    prefs = lambda: {"enabled": True, "engine": "premium", "voice": VOICE, "speed": 1.0, "voice_local": "en_GB-alba-medium"}
    svc = S.SpeechService(str(tmp_path), prefs, player=player, engines={"local": local, "premium": prem})
    errors = []
    svc.on_error = errors.append
    return svc, local, player, errors


def _wait(cond, t=3.0):
    end = time.monotonic() + t
    while time.monotonic() < end and not cond():
        time.sleep(0.01)
    return cond()


def test_a_failing_premium_voice_falls_back_to_the_local_voice_and_says_so(monkeypatch, tmp_path):
    svc, local, player, errors = _service(monkeypatch, tmp_path, ["en_GB-alba-medium"])
    try:
        svc.speak("First sentence. Second sentence.")
        assert _wait(lambda: len(player.played) >= 1 and not svc.is_busy)
        assert local.calls and local.calls[0][1] == "en_GB-alba-medium"
        assert len(errors) == 1 and "refused the key" in errors[0] and "voice on this computer" in errors[0]
    finally:
        svc.shutdown()


def test_without_a_local_voice_the_failure_is_reported_and_nothing_plays(monkeypatch, tmp_path):
    svc, local, player, errors = _service(monkeypatch, tmp_path, [])
    try:
        svc.speak("Hello.")
        assert _wait(lambda: errors and not svc.is_busy)
        assert player.played == [] and local.calls == [] and "refused the key" in errors[0]
    finally:
        svc.shutdown()


class FakeSettings(dict):
    def get(self, k, d=None):
        return super().get(k, d)

    def set(self, k, v):
        self[k] = v


def test_prefs_choose_the_premium_voice_setting():
    s = FakeSettings(speech_enabled=True, speech_engine="premium", speech_voice_premium="abcdefghij",
                     speech_voice_local="en_GB-alba-medium", speech_speed=1.0)
    p = S.prefs_from(s)()
    assert p["voice"] == "abcdefghij" and p["voice_local"] == "en_GB-alba-medium"


class _Keyring:
    def __init__(self):
        self.d = {}

    def get_password(self, svc, name):
        return self.d.get((svc, name))

    def set_password(self, svc, name, value):
        self.d[(svc, name)] = value

    def delete_password(self, svc, name):
        self.d.pop((svc, name), None)


def test_the_key_is_kept_in_the_credential_store_and_not_in_the_environment(monkeypatch):
    from app.credentials import KNOWN_KEYS, CredentialStore

    monkeypatch.delenv(S.PREMIUM_KEY, raising=False)
    store = CredentialStore(backend=_Keyring())
    store.set(S.PREMIUM_KEY, KEY)
    assert store.get(S.PREMIUM_KEY) == KEY and S.PREMIUM_KEY not in os.environ
    assert S.PREMIUM_KEY not in KNOWN_KEYS and S.PREMIUM_KEY not in store.status()   # not offered as a model provider
    store.delete(S.PREMIUM_KEY)
    assert store.get(S.PREMIUM_KEY) is None


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_bridge_counts_characters_per_month_and_reads_the_key(qapp, tmp_path, monkeypatch):
    from app.credentials import CredentialStore
    from app.ui.speech_bridge import SpeechBridge

    monkeypatch.delenv(S.PREMIUM_KEY, raising=False)
    s = FakeSettings(speech_enabled=True, speech_engine="premium", speech_premium_consent=False, speech_speed=1.0,
                     speech_premium_usage={"month": "1999-01", "chars": 999})
    b = SpeechBridge(str(tmp_path), s)
    try:
        b._creds = CredentialStore(backend=_Keyring())
        assert b.premium_key() == ""
        b._creds.set(S.PREMIUM_KEY, KEY)
        assert b.premium_key() == ""                 # cached until forgotten
        b.forget_key()
        assert b.premium_key() == KEY
        prem = b.service.engines["premium"]
        assert prem.key_fn() == KEY and not prem.consent_fn()
        s["speech_premium_consent"] = True
        assert prem.consent_fn()
        b._count_usage(120)
        b._count_usage(30)
        assert b.premium_usage() == 150 and s["speech_premium_usage"]["month"] == time.strftime("%Y-%m")   # old month reset
        assert "ElevenLabs" in b.describe() and not b.local
    finally:
        b.shutdown()


def test_voice_settings_premium_panel(qapp, tmp_path, monkeypatch):
    from app.credentials import CredentialStore
    from app.ui.speech_bridge import SpeechBridge
    from app.ui.voice_settings import SpokenReplies

    monkeypatch.delenv(S.PREMIUM_KEY, raising=False)
    s = FakeSettings(speech_enabled=True, speech_engine="premium", speech_premium_consent=True, speech_speed=1.0,
                     speech_voice_premium="abcdefghij", speech_voice_local="en_GB-alba-medium", speech_voice_online="en-US-ChristopherNeural")
    b = SpeechBridge(str(tmp_path), s)
    store = CredentialStore(backend=_Keyring())
    b._creds = store
    ui = SpokenReplies(b, s, str(tmp_path), creds=store)
    try:
        assert ui.prem_rb.isChecked() and not ui.premium_box.isHidden()
        assert "not saved yet" in ui.key_status.text() and not ui.load_voices.isEnabled()
        assert ui.voice.currentData() == "abcdefghij"          # a saved voice not in the list is kept and shown
        assert "No ElevenLabs key" in ui.status.text()
        ui.key_edit.setText(KEY)
        ui._save_key()
        assert ui.key_edit.text() == "" and store.get(S.PREMIUM_KEY) == KEY and KEY not in ui.key_status.text()
        assert "credential store" in ui.key_status.text() and ui.load_voices.isEnabled()
        assert b.premium_key() == KEY and "On · speech is generated by ElevenLabs" in ui.status.text()
        assert "characters sent to ElevenLabs" in ui.usage.text()
        ui._remove_key()
        assert store.get(S.PREMIUM_KEY) is None and b.premium_key() == ""
        s["speech_engine"] = "local"
        ui.local_rb.setChecked(True)
        ui.refresh()
        assert ui.premium_box.isHidden()
    finally:
        ui.deleteLater()
        b.shutdown()
