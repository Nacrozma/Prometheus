"""Presence Phase F: the spoken track (what is said aloud, kept separate from the written answer) and the floating
orb's Presence states, microphone dot, caption and sizes."""

import os

import pytest

from app.services.presence import spoken as SP
from app.services.presence import state as S


def _feed(reply, sentences):
    return [x for x in (reply.feed(s) for s in sentences) if x]


LONG = ["Paris will be sunny tomorrow with a high of 21 degrees.",
        "Rain is unlikely until Thursday evening.",
        "Winds stay light from the west all day long, and the humidity is moderate, so it should feel pleasant outside.",
        "Here is the hour-by-hour forecast:",
        "- 09:00, 15 degrees."]


def test_brief_says_the_opening_then_points_to_the_screen():
    r = SP.SpokenReply("voice", by_voice=True)
    said = _feed(r, LONG)
    assert said == LONG[:3]                       # 38 words; the colon line introduces a list
    assert r.cut and r.finish() == SP.ON_SCREEN


def test_brief_keeps_to_the_word_budget_and_three_sentences():
    long_ones = ["This sentence has exactly twelve words in it for the budget test."] * 5
    r = SP.SpokenReply("voice", by_voice=True)
    assert len(_feed(r, long_ones)) == 3          # 36 words; a fourth would pass 40
    r = SP.SpokenReply("voice", by_voice=True)
    assert len(_feed(r, ["Yes.", "No.", "Maybe.", "Later."])) == 3
    assert r.finish() == SP.ON_SCREEN


def test_brief_stops_at_a_list_or_a_colon_line():
    r = SP.SpokenReply("always", by_voice=False)
    assert _feed(r, ["Three options.", "- First option.", "Second sentence."]) == ["Three options."]
    r = SP.SpokenReply("always", by_voice=False)
    assert _feed(r, ["Sure.", "The steps are:", "Open it."]) == ["Sure."]


def test_short_answer_has_no_closing_line():
    r = SP.SpokenReply("voice", by_voice=True)
    assert _feed(r, ["It is 4 pm in Tokyo."]) == ["It is 4 pm in Tokyo."]
    assert r.finish() == ""


def test_typed_requests_are_read_in_full_by_default_and_never_style_reads_everything():
    for style, by_voice in (("voice", False), ("never", True)):
        r = SP.SpokenReply(style, by_voice=by_voice)
        assert _feed(r, LONG) == LONG and r.finish() == ""


def test_code_is_said_once_as_on_screen():
    r = SP.SpokenReply("voice", by_voice=True)
    said = _feed(r, ["Here is the function. I've put the code in the console.", "It returns a list."])
    assert said == ["Here is the function.", "It returns a list."]
    assert r.finish() == SP.CODE_ON_SCREEN
    full = SP.SpokenReply("never", by_voice=True)
    assert _feed(full, ["I've put the code in the console."]) == [SP.CODE_ON_SCREEN]
    only_code = SP.SpokenReply("voice", by_voice=True)
    assert _feed(only_code, ["I've put the code in the console."]) == []
    assert only_code.finish() == SP.CODE_ON_SCREEN


def test_a_very_long_first_sentence_is_cut_to_its_first_clause():
    words = "The analysis of the three suppliers shows, after weighing price, delivery and quality across every order " \
            + " ".join(["placed in the last twelve months"] * 8) + "."
    r = SP.SpokenReply("voice", by_voice=True)
    said = r.feed(words)
    assert said.endswith(".") and len(said.split()) <= SP.BUDGET_WORDS and r.cut
    assert r.finish() == SP.ON_SCREEN


def test_acknowledgement_once_per_reply_rotates_and_uses_the_name_once_per_session():
    session = SP.SessionVoice()
    a = SP.SpokenReply("voice", True, "Sam", session)
    assert a.ack() == "On it, Sam." and a.ack() == ""
    b = SP.SpokenReply("voice", True, "Sam", session)
    second = b.ack()
    assert second and "Sam" not in second and second != "On it."
    c = SP.SpokenReply("voice", True, "", session)
    c.feed("Done already.")
    assert c.ack() == ""                          # something was already said: no acknowledgement
    assert SP.SpokenReply("voice", False).ack() == ""   # typed requests are never acknowledged aloud


def test_failure_is_said_once_for_voice_requests_only():
    r = SP.SpokenReply("voice", True)
    assert r.fail() == SP.FAILED and r.fail() == "" and r.finish() == ""
    assert SP.SpokenReply("voice", False).fail() == ""


def test_silence_stops_the_rest_of_the_reply():
    r = SP.SpokenReply("never", True)
    assert r.feed("First.") == "First."
    r.silence()
    assert r.feed("Second.") == "" and r.finish() == "" and r.ack() == ""


def test_whole_reply_without_streaming():
    r = SP.SpokenReply("voice", by_voice=True)
    lines = r.whole("**Paris** will be sunny. Rain is unlikely.\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n" + " ".join(["More words here."] * 12))
    assert lines[0] == "Paris will be sunny." and "|" not in " ".join(lines)
    assert r.finish() == SP.ON_SCREEN


def test_clean_name():
    assert SP.clean_name("  Sam  O'Neil ") == "Sam O'Neil"
    assert SP.clean_name("<script>alert(1)</script>") == "scriptalert1script"
    assert len(SP.clean_name("x" * 100)) == 40


def test_microphone_indicator_includes_the_open_device():
    assert S.microphone(S.OFF)["dot"] == "off"
    assert S.microphone(S.OFF, device_open=True)["dot"] == "monitoring"
    assert S.microphone(S.PRIVATE, device_open=True)["dot"] == "private"
    assert S.microphone(S.MONITORING, device_open=True)["dot"] == "monitoring"


# ----- the orb (offscreen Qt) -----
@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


class _Settings(dict):
    def get(self, k, d=None):
        return super().get(k, d)

    def set(self, k, v):
        self[k] = v


def _orb(qapp, **kw):
    from app.ui.orb_window import FloatingOrb

    orb = FloatingOrb(_Settings({"cockpit_orb_pos": {}, **kw}))
    orb.screens_fn = lambda: [{"name": "a", "x": 0, "y": 0, "w": 1440, "h": 900, "primary": True, "dpr": 1.0}]
    orb.place()
    return orb


def test_orb_shows_presence_states_microphone_and_sizes(qapp):
    from PyQt6.QtGui import QImage, QPainter

    from app.ui.orb_window import orb_should_show, paint_mic

    orb = _orb(qapp, presence_orb_size="small")
    assert orb.width() == 72
    orb.set_size("large")
    assert orb.width() == 128 and orb.x() + 128 <= 1440
    orb.set_state("idle", 0, "wake")
    assert orb.state == "listening" and orb.info["name"] == "heard you" and orb.info["line"] == "Yes?"
    orb.set_state("thinking", 0, "transcribing")
    assert orb.state == "thinking" and "words" in orb.info["line"]
    orb.set_state("speaking", 0, "speaking")
    assert orb.state == "speaking"
    orb.set_microphone(S.microphone(S.CAPTURING))
    assert "Listening" in orb.accessibleDescription()
    orb.set_microphone(S.microphone(S.PRIVATE))
    assert "Private" in orb.toolTip()
    # the dot is drawn only while the microphone is open (or crossed out in Private mode)
    for dot, drawn in (("recording", True), ("monitoring", True), ("private", True), ("off", False), ("closed", False)):
        img = QImage(96, 96, QImage.Format.Format_ARGB32)
        img.fill(0)
        p = QPainter(img)
        paint_mic(p, 96, 96, dot)
        p.end()
        assert (img.pixelColor(16, 80).alpha() > 0) == drawn, dot
    assert orb_should_show(True, True, True, False, "always") and not orb_should_show(True, True, True, False, "away")
    assert orb_should_show(True, False, True, False, "away") and not orb_should_show(False, False, True, False, "always")
    orb.caption.close()
    orb.close()


def test_orb_caption_sits_beside_the_orb_on_the_roomier_side(qapp):
    orb = _orb(qapp)
    orb.move(1300, 400)
    orb.show()
    orb.caption.show_text("you", "“What is on my calendar today?”", "highlight", 0)
    cap = orb.caption
    assert cap.isVisible() and cap.label == "YOU" and cap.left_side and cap.geometry().right() < orb.x()
    orb.move(20, 400)
    assert not cap.left_side and cap.x() > orb.geometry().right()
    cap.show_text("prometheus", "x" * 400, "accent", 0)
    assert cap.text.endswith("…") and len(cap.text) <= 160
    orb.hide()
    assert not cap.isVisible()
    cap.show_text("you", "not shown while the orb is hidden", "highlight", 0)
    assert not cap.isVisible()
    cap.close()
    orb.close()
