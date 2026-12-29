"""Presence Phase K: proactive notices — priorities, quiet hours, dedupe, bursts, history, morning brief."""

import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.services.presence import proactive as P  # noqa: E402


class Settings(dict):
    def get(self, k, d=None):
        return super().get(k, d)

    def set(self, k, v):
        self[k] = v


def at(hh, mm=0, day=30):
    return time.struct_time((2026, 12, day, hh, mm, 0, 2, 364, 0))


def make(hh=12, mm=0, **s):
    st = Settings({"show_notifications": True, **s})
    clock = {"t": 1_000_000.0, "local": at(hh, mm)}
    pr = P.Proactive(st, clock=lambda: clock["t"], local=lambda _t: clock["local"])
    return pr, st, clock


def test_quiet_ranges_cross_midnight():
    rng = P.QUIET["22-07"]
    assert P.in_range(23 * 60, rng) and P.in_range(3 * 60, rng) and not P.in_range(7 * 60, rng) and not P.in_range(12 * 60, rng)
    assert P.in_range(0, P.QUIET["00-08"]) and not P.in_range(8 * 60, P.QUIET["00-08"])
    assert not P.in_range(0, None)


def test_in_front_toast_away_tray_and_caption():
    pr, _, _ = make()
    d = pr.offer(P.Notice("Answered", priority="normal"), away=False)
    assert d.toast and not d.tray and not d.caption and d.history
    d = pr.offer(P.Notice("Answered 2", priority="normal"), away=True)
    assert not d.toast and d.tray and d.caption


def test_low_is_history_only_and_tray_respects_setting():
    pr, st, _ = make()
    d = pr.offer(P.Notice("FYI", priority="low"), away=True)
    assert d.history and not (d.toast or d.tray or d.caption or d.speak)
    st["show_notifications"] = False
    assert not pr.offer(P.Notice("x"), away=True).tray


def test_quiet_hours_hold_all_but_urgent_and_never_speak():
    pr, st, _ = make(23, presence_quiet="22-07", presence_notice_voice=True)
    d = pr.offer(P.Notice("Reply done"), away=True)
    assert d.held and not (d.toast or d.tray or d.caption or d.speak) and pr.held[-1].title == "Reply done"
    u = pr.offer(P.Notice("Reminder", priority="urgent"), away=True)
    assert not u.held and u.tray and u.caption and not u.speak         # urgent breaks through, silently


def test_urgent_speaks_only_when_allowed():
    pr, st, _ = make()
    assert not pr.offer(P.Notice("R1", priority="urgent"), away=True).speak
    st["presence_notice_voice"] = True
    assert pr.offer(P.Notice("R2", priority="urgent"), away=True).speak
    assert not pr.offer(P.Notice("N", priority="normal"), away=True).speak


def test_duplicates_merge_within_ten_minutes():
    pr, _, clock = make()
    assert not pr.offer(P.Notice("Failed", key="error:x"), away=True).merged
    clock["t"] += 60
    d = pr.offer(P.Notice("Failed", key="error:x"), away=True)
    assert d.merged and not d.history and not d.tray
    clock["t"] += P.DEDUPE_S + 1
    assert not pr.offer(P.Notice("Failed", key="error:x"), away=True).merged
    assert not pr.offer(P.Notice("No key"), away=True).merged and not pr.offer(P.Notice("No key"), away=True).merged


def test_bursts_fold_into_one_tray_line():
    pr, _, clock = make()
    shown = []
    for i in range(6):
        d = pr.offer(P.Notice(f"Update {i}"), away=True)
        shown.append(d.tray)
        clock["t"] += 5
    assert shown[0] and shown.count(True) < 6
    assert "6 updates" in d.tray_text and "Update 5" in d.tray_text
    assert pr.offer(P.Notice("Reminder", priority="urgent"), away=True).tray   # urgent is never folded away


def test_brief_schedule_once_a_day():
    pr, st, clock = make(7, 45, presence_brief="08:00")
    assert not pr.brief_due()
    clock["local"] = at(8, 5)
    assert pr.brief_due()
    pr.mark_brief()
    assert st["presence_brief_last"] == "2026-12-30" and not pr.brief_due()
    clock["local"] = at(8, 5, day=31)
    assert pr.brief_due()
    st["presence_brief"] = "off"
    assert not pr.brief_due()
    pr2, _, c2 = make(8, 30, presence_brief="08:00", presence_quiet="00-08")
    assert pr2.brief_due()
    c2["local"] = at(7, 59)
    assert not pr2.brief_due()


def test_brief_is_made_from_real_data_only():
    pr, st, _ = make(8, 10, presence_quiet="22-07")
    jobs = [{"text": "Call Sam", "next_fire": "2026-12-30T09:00"}, {"text": "Gym", "next_fire": "2026-12-30T18:30"},
            {"text": "Tomorrow thing", "next_fire": "2026-12-31T09:00"}]
    pr.held.append(P.Notice("Reply done"))
    title, lines = pr.compose_brief(jobs, ["src/a.py", "notes.md"], waiting=True)
    text = "\n".join(lines)
    assert title == "Good morning"
    assert "2 reminders" in text and "09:00 Call Sam" in text and "18:30 Gym" in text and "Tomorrow" not in text
    assert "While it was quiet: 1 notice" in text and "src/a.py" in text and "approval is still waiting" in text
    _, empty = P.Proactive(Settings(), local=lambda _t: at(8)).compose_brief([], [], False)
    assert empty == ["No reminders today."]


# ---------------------------------------------------------------- persistent history (the window's Notifications)
try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from app.ui.main_window import Notifications
except Exception as e:  # pragma: no cover
    Notifications = None


@pytest.mark.skipif(Notifications is None, reason="PyQt6 unavailable")
def test_history_persists_counts_and_clears(tmp_path):
    path = str(tmp_path / "notifications.json")
    n = Notifications(path)
    n.add("Reminder", "Call Sam", "accent", "Reminders & tasks", key="r:1", priority="urgent")
    n.add("Reply done", "", "ok", key="reply:3", held=True)
    assert n.bump("r:1") and not n.bump("missing")
    again = Notifications(path)
    assert [i["title"] for i in again.items] == ["Reply done", "Reminder"] and again.unread == 2
    assert again.items[1]["count"] == 2 and again.items[0]["held"] is True
    again.read_all()
    assert Notifications(path).unread == 0
    again.clear()
    assert Notifications(path).items == []


@pytest.mark.skipif(Notifications is None, reason="PyQt6 unavailable")
def test_history_drops_old_and_malformed_rows(tmp_path):
    import json

    path = tmp_path / "notifications.json"
    path.write_text(json.dumps({"version": 1, "unread": 99, "items": [
        {"title": "fresh", "date": time.strftime("%Y-%m-%d"), "tone": "info", "time": "09:00"},
        {"title": "old", "date": "2020-01-01", "tone": "info", "time": "09:00"},
        {"title": 5}, "junk"]}), encoding="utf-8")
    n = Notifications(str(path))
    assert [i["title"] for i in n.items] == ["fresh"] and n.unread == 1
