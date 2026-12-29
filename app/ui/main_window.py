"""The main window: grouped navigation (collapsible), a top bar with universal search and
notifications, the pages, a status bar, the command palette and the tray."""

from __future__ import annotations

import os
import time
from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import QEvent, QSize, Qt, QTimer
from PyQt6.QtGui import QAction, QCloseEvent, QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QPushButton,
    QStackedWidget,
    QStatusBar,
    QSystemTrayIcon,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME
from ..services.conversations import ConversationStore
from . import icons
from . import theme as T
from .pages.arm import ArmPage
from .pages.cockpit import CockpitPage
from .pages.companion import CompanionPage
from .pages.engineering import EngineeringPage
from .pages.forge import ForgePage
from .pages.home import HomePage
from .pages.memory import MemoryPage
from .pages.obsidian import ObsidianPage
from .pages.orbit import OrbitPage
from .pages.reflection import ReflectionPage
from .pages.settings import SettingsPage
from .pages.tasks import TasksPage
from .pages.trust import TrustPage
from .pages.workspace import WorkspacePage
from .widgets import label, run_bg

#: How often due reminders are checked (the core's scheduler marks them due; we deliver them).
REMINDER_POLL_MS = 15_000

#: The sections, in groups. Names are stable identifiers (settings, tests and the palette use them).
NAV: List[Tuple[str, List[Tuple[str, str]]]] = [
    ("Overview", [("Home", "home"), ("Cockpit", "cockpit")]),
    ("Conversation", [("Companion", "chat"), ("ORBIT", "orbit")]),
    ("Knowledge", [("Memory", "memory"), ("Obsidian", "obsidian")]),
    ("Creation", [("Engineering", "engineering"), ("Forge", "forge"), ("Workspace", "workspace")]),
    ("Organisation", [("Reminders & tasks", "tasks")]),
    ("Laboratory", [("Robot arm", "robot"), ("Reflection", "reflection")]),
    ("System", [("Trust & safety", "shield"), ("Settings", "settings")]),
]
SECTION_ICON = {name: ic for _, items in NAV for name, ic in items}
SECTION_GROUP = {name: g for g, items in NAV for name, _ in items}
#: section names used by older versions (a saved "last section" keeps working)
LEGACY_SECTIONS = {"Robot arm (simulation)": "Robot arm"}
KIND_ICON = {"section": "chevron-right", "command": "bolt", "conversation": "chat", "memory": "memory", "reminder": "clock", "file": "file", "activity": "shield"}
KIND_LABEL = {"section": "Go to", "command": "Command", "conversation": "Conversation", "memory": "Memory", "reminder": "Reminder", "file": "File", "activity": "Activity"}


class Notifications:
    """What happened while you were elsewhere: reminders, failures, results, the morning brief. With a `path`
    (Presence Phase K) the history is kept on disk (atomic writes; the last 200 items from the last 14 days), so
    notices held during quiet hours or missed while away are still there after a restart."""

    MAX_ITEMS, KEEP_DAYS = 200, 14

    def __init__(self, path: str = ""):
        self.items: List[Dict[str, object]] = []
        self.unread = 0
        self.listeners: List[Callable[[], None]] = []
        self.path = path
        if path:
            self._load()

    def _load(self) -> None:
        from state_io import read_json_state

        try:
            data = read_json_state(self.path) if os.path.exists(self.path) else None
        except Exception:
            data = None
        if not isinstance(data, dict):
            return
        cutoff = time.strftime("%Y-%m-%d", time.localtime(time.time() - self.KEEP_DAYS * 86400))
        keep = []
        for it in data.get("items", [])[: self.MAX_ITEMS]:
            if isinstance(it, dict) and isinstance(it.get("title"), str) and str(it.get("date", "")) >= cutoff:
                keep.append({k: it[k] for k in ("title", "body", "tone", "time", "source", "date", "key", "count", "held", "priority") if k in it})
        self.items = keep
        self.unread = max(0, min(int(data.get("unread", 0) or 0), len(keep)))

    def _save(self) -> None:
        if not self.path:
            return
        from state_io import atomic_write_json

        atomic_write_json(self.path, {"version": 1, "unread": self.unread, "items": self.items[: self.MAX_ITEMS]})

    def _changed(self) -> None:
        self._save()
        for fn in self.listeners:
            fn()

    def add(self, title: str, body: str = "", tone: str = "info", source: str = "", key: str = "",
            held: bool = False, priority: str = "normal") -> None:
        self.items.insert(0, {"title": title, "body": body, "tone": tone, "time": time.strftime("%H:%M"), "source": source,
                              "date": time.strftime("%Y-%m-%d"), "key": key, "count": 1, "held": held, "priority": priority})
        del self.items[self.MAX_ITEMS:]
        self.unread += 1
        self._changed()

    def bump(self, key: str) -> bool:
        """A repeat of a recent event: count it on its row instead of adding another."""
        for it in self.items:
            if key and it.get("key") == key:
                it["count"] = int(it.get("count", 1) or 1) + 1
                it["time"] = time.strftime("%H:%M")
                self._changed()
                return True
        return False

    def read_all(self) -> None:
        self.unread = 0
        self._changed()

    def clear(self) -> None:
        self.items.clear()
        self.unread = 0
        self._changed()


class CommandPalette(QDialog):
    """Ctrl+K: go to a section, run a command, or search conversations, memory, reminders, files and
    activity. Every entry runs real application code."""

    def __init__(self, entries: List[tuple], search_fn: Optional[Callable[[str], list]] = None, open_result: Optional[Callable[[dict], None]] = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Search and commands")
        self.setModal(True)
        self.resize(680, 520)
        self.entries = entries  # (label, callable, kind)
        self.search_fn, self.open_result = search_fn, open_result
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search conversations, memory, files, reminders… or type a command")
        self.search.setAccessibleName("Command search")
        self.list = QListWidget()
        self.list.setObjectName("plain")
        self.list.setIconSize(QSize(16, 16))
        self.hint = label("Enter to open · Esc to close", "faint")
        lay.addWidget(self.search)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.hint)
        self._found: list = []
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(180)
        self._debounce.timeout.connect(self._run_search)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._run_current)
        self.list.itemActivated.connect(lambda _: self._run_current())
        self._filter("")

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up) and self.search.hasFocus():
            step = 1 if e.key() == Qt.Key.Key_Down else -1
            row = self.list.currentRow() + step
            while 0 <= row < self.list.count() and not (self.list.item(row).flags() & Qt.ItemFlag.ItemIsEnabled):
                row += step
            if 0 <= row < self.list.count():
                self.list.setCurrentRow(row)
            return
        super().keyPressEvent(e)

    def _add(self, kind: str, title: str, detail: str, data, q: str = "") -> None:
        import html as _h

        def mark(text: str) -> str:
            t = _h.escape(text)
            if q and len(q) >= 2:
                i = text.lower().find(q.lower())
                if i >= 0:
                    t = _h.escape(text[:i]) + f'<b style="color:{T.HIGHLIGHT};">' + _h.escape(text[i:i + len(q)]) + "</b>" + _h.escape(text[i + len(q):])
            return t

        item = QListWidgetItem(icons.icon(KIND_ICON.get(kind, "bolt"), T.TEXT_SECONDARY), "")
        item.setData(Qt.ItemDataRole.UserRole, data)
        item.setToolTip(f"{title} — {detail}" if detail else title)
        item.setSizeHint(QSize(0, 50 if detail else 32))
        self.list.addItem(item)
        lab = QLabel(f'<span style="color:{T.TEXT};">{mark(title)}</span>' + (f'<br/><span style="color:{T.TEXT_FAINT}; font-size:8pt;">{mark(detail)}</span>' if detail else ""))
        lab.setTextFormat(Qt.TextFormat.RichText)
        lab.setContentsMargins(26, 2, 6, 2)
        lab.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.list.setItemWidget(item, lab)

    def _header(self, text: str) -> None:
        h = QListWidgetItem(text.upper())
        h.setFlags(Qt.ItemFlag.NoItemFlags)
        f = h.font()
        f.setPointSizeF(8)
        f.setBold(True)
        h.setFont(f)
        h.setForeground(__import__("PyQt6.QtGui", fromlist=["QColor"]).QColor(T.ACCENT))
        self.list.addItem(h)

    def _render(self, q: str) -> None:
        row = self.list.currentRow()
        self.list.clear()
        t = q.lower().strip()
        sections = [e for e in self.entries if e[2] == "section" and (not t or t in e[0].lower())]
        commands = [e for e in self.entries if e[2] == "command" and (not t or t in e[0].lower())]
        if sections:
            self._header("Go to")
            for name, fn, kind in sections:
                self._add(kind, name, "", ("run", fn), t)
        if commands:
            self._header("Commands")
            for name, fn, kind in commands:
                self._add(kind, name, "", ("run", fn), t)
        if t:
            for kind in ("conversation", "memory", "reminder", "file", "activity"):
                found = [r for r in self._found if r["kind"] == kind]
                if found:
                    self._header({"conversation": "Conversations", "memory": "Memory", "reminder": "Reminders", "file": "Workspace files", "activity": "Activity"}[kind])
                    for r in found:
                        self._add(r["kind"], r["title"], r.get("detail", ""), ("open", r), t)
        selectable = [i for i in range(self.list.count()) if self.list.item(i).flags() & Qt.ItemFlag.ItemIsEnabled]
        if selectable:
            self.list.setCurrentRow(row if row in selectable else selectable[0])

    def _filter(self, text: str) -> None:
        if not text.strip():
            self._found = []
        self._render(text)
        if self.search_fn and len(text.strip()) >= 2:
            self._debounce.start()
        else:
            self.hint.setText("Type to search conversations, memory, reminders, workspace files and activity · Enter opens · Esc closes")

    def _run_search(self) -> None:
        q = self.search.text()
        self.hint.setText("Searching your data…")

        def done(results):
            if self.search.text() != q:
                return
            self._found = results or []
            n = len(self._found)
            self.hint.setText(f"{n} result{'s' if n != 1 else ''} in your data · Enter opens · Esc closes" if n else "Nothing in conversations, memory, reminders, workspace files or activity matches. Try fewer or different words.")
            self._render(q)

        run_bg(lambda: self.search_fn(q), done, lambda m: self.hint.setText(f"Search failed: {m.splitlines()[0]}"), owner=self)

    def _run_current(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        payload = item.data(Qt.ItemDataRole.UserRole)
        if not payload:
            return
        how, data = payload
        self.accept()
        if how == "run":
            data()
        elif self.open_result:
            self.open_result(data)


class NavBar(QWidget):
    """Grouped, collapsible navigation. Each section is a checkable button with an icon and a tooltip."""

    def __init__(self, names: List[str], on_select: Callable[[str], None], collapsed: bool, on_collapse: Callable[[bool], None]):
        super().__init__()
        self.setObjectName("sidebar")
        self.on_select, self.on_collapse = on_select, on_collapse
        self.buttons: Dict[str, QToolButton] = {}
        self.group_labels: List[QLabel] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 16, 10, 10)
        lay.setSpacing(2)
        top = QHBoxLayout()
        self.mark = QLabel()
        self.mark.setPixmap(icons.pixmap("sun", T.ACCENT, 22))
        self.brand = QLabel(APP_NAME.upper())
        self.brand.setObjectName("brand")
        top.addWidget(self.mark)
        top.addWidget(self.brand, 1)
        lay.addLayout(top)
        lay.addSpacing(10)
        # the sections scroll when the window is too short for all of them (instead of squeezing the text)
        from PyQt6.QtWidgets import QScrollArea

        self.scroll = QScrollArea()
        self.scroll.setObjectName("navScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea#navScroll, QScrollArea#navScroll > QWidget > QWidget { background: transparent; }")
        host = QWidget()
        items_lay = QVBoxLayout(host)
        items_lay.setContentsMargins(0, 0, 0, 0)
        items_lay.setSpacing(2)
        self.scroll.setWidget(host)
        lay.addWidget(self.scroll, 1)
        outer, lay = lay, items_lay
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for gname, items in NAV:
            gl = label(gname.upper(), "navGroup", wrap=False)
            self.group_labels.append(gl)
            lay.addWidget(gl)
            for name, ic in items:
                if name not in names:
                    continue
                b = QToolButton()
                b.setObjectName("navItem")
                b.setText(name.replace("&", "&&"))  # '&' would otherwise become a keyboard mnemonic
                b.setIcon(icons.icon(ic, T.TEXT_SECONDARY, active=T.ACCENT))
                b.setIconSize(QSize(18, 18))
                b.setCheckable(True)
                b.setToolTip(name)
                b.setAccessibleName(name)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setSizePolicy(b.sizePolicy().horizontalPolicy().Expanding, b.sizePolicy().verticalPolicy())
                b.clicked.connect(lambda _=False, n=name: self.on_select(n))
                self.group.addButton(b)
                self.buttons[name] = b
                lay.addWidget(b)
        lay.addStretch(1)
        lay = outer
        self.hint = label("Ctrl+K search · Esc stop", "faint", wrap=False)
        lay.addWidget(self.hint)
        self.toggle = QToolButton()
        self.toggle.setObjectName("collapse")
        self.toggle.setAccessibleName("Collapse navigation")
        self.toggle.clicked.connect(lambda: self.set_collapsed(not self.collapsed, notify=True))
        lay.addWidget(self.toggle, 0, Qt.AlignmentFlag.AlignLeft)
        self.collapsed = False
        self.set_collapsed(collapsed)

    def set_collapsed(self, collapsed: bool, notify: bool = False) -> None:
        self.collapsed = collapsed
        style = Qt.ToolButtonStyle.ToolButtonIconOnly if collapsed else Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        for b in self.buttons.values():
            b.setToolButtonStyle(style)
        for w in (self.brand, self.hint, *self.group_labels):
            w.setVisible(not collapsed)
        self.setFixedWidth(64 if collapsed else 232)
        self.toggle.setIcon(icons.icon("chevron-right" if collapsed else "chevron-left", T.TEXT_FAINT))
        self.toggle.setToolTip("Expand navigation" if collapsed else "Collapse navigation")
        self.toggle.setAccessibleName(self.toggle.toolTip())
        if notify:
            self.on_collapse(collapsed)

    def select(self, name: str) -> None:
        b = self.buttons.get(name)
        if b is not None and not b.isChecked():
            b.setChecked(True)
        if b is not None:
            self.scroll.ensureWidgetVisible(b, 0, 8)


class MainWindow(QMainWindow):
    def __init__(self, core, settings, creds, platform, paths, frozen: bool, icon: QIcon):
        super().__init__()
        self.core, self.settings, self.creds, self.platform, self.paths = core, settings, creds, platform, paths
        self._quitting = False
        self.after_launch: list = []
        self.launch = None
        self.notifications = Notifications(os.path.join(self.paths.data_dir, "notifications.json"))
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(icon)
        self.setMinimumSize(QSize(1040, 680))
        self.resize(1360, 860)

        self.conversations = ConversationStore(paths.data_dir)
        # each page shows its navigation group as an eyebrow above the title
        for name, cls in (("Home", HomePage), ("Companion", CompanionPage), ("ORBIT", OrbitPage), ("Memory", MemoryPage), ("Engineering", EngineeringPage), ("Forge", ForgePage), ("Workspace", WorkspacePage), ("Reminders & tasks", TasksPage), ("Obsidian", ObsidianPage), ("Robot arm", ArmPage), ("Reflection", ReflectionPage), ("Trust & safety", TrustPage), ("Settings", SettingsPage)):
            cls.eyebrow = SECTION_GROUP[name]
        from .speech_bridge import SpeechBridge

        # one speech service for the whole app (Companion and ORBIT share engine, voice, speed and the speaker)
        self.speech = SpeechBridge(paths.data_dir, settings, parent=self)
        self.companion = CompanionPage(core, settings, self.conversations, speech=self.speech)
        self.orbit = OrbitPage(core, settings, self.conversations, speech=self.speech, notify=lambda text, detail="", tone="ok": self.notify(text, tone, detail, "ORBIT"))
        self.pages: Dict[str, QWidget] = {
            "Home": HomePage(core, settings, self.conversations, self),
            "Companion": self.companion,
            "ORBIT": self.orbit,
            "Memory": MemoryPage(core),
            "Obsidian": ObsidianPage(core, self.companion),
            "Engineering": EngineeringPage(core),
            "Forge": ForgePage(core, frozen),
            "Workspace": WorkspacePage(core),
            "Reminders & tasks": TasksPage(core),
            "Robot arm": ArmPage(core),
            "Reflection": ReflectionPage(core),
            "Trust & safety": TrustPage(core, settings),
            "Settings": SettingsPage(core, settings, creds, platform, paths),
        }
        # the Cockpit is added last so the Ctrl+1…9 section shortcuts keep their places
        self.cockpit = CockpitPage(core, settings, self.conversations, self.companion, paths.data_dir, arm_page=self.pages["Robot arm"],
                                   notifications=self.notifications, open_item=self.open_spatial_item, go=self.go)
        self.pages["Cockpit"] = self.cockpit
        self.settings_page: SettingsPage = self.pages["Settings"]  # type: ignore[assignment]
        self.settings_page.attach_speech(self.speech)

        central = QWidget()
        central.setObjectName("root")
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.nav = NavBar(list(self.pages), self.go, bool(settings.get("nav_collapsed")), lambda c: settings.set("nav_collapsed", c))
        row.addWidget(self.nav)

        main = QWidget()
        main.setObjectName("workspace")
        mv = QVBoxLayout(main)
        mv.setContentsMargins(0, 0, 0, 0)
        mv.setSpacing(0)
        self.topbar = self._topbar()
        mv.addWidget(self.topbar)
        self.stack = QStackedWidget()
        for page in self.pages.values():
            self.stack.addWidget(page)
        mv.addWidget(self.stack, 1)
        row.addWidget(main, 1)
        self.setCentralWidget(central)
        from .feedback import ActivityDrawer, ToastHost

        self.toasts = ToastHost(self, lambda: bool(self.settings.get("reduced_motion")))
        self.activity = ActivityDrawer(self, self.go)
        self.activity.clear_btn.clicked.connect(lambda: (self.notifications.clear(), self.activity.hide()))

        # status bar: provider, background activity, orb state
        sb = QStatusBar()
        self.setStatusBar(sb)
        self.sb_provider = QLabel()
        self.sb_state = QLabel()
        self.sb_busy = QLabel()
        sb.addWidget(self.sb_provider, 1)
        sb.addPermanentWidget(self.sb_busy)
        sb.addPermanentWidget(self.sb_state)
        self.companion.state_changed.connect(self._state)
        self.companion.busy_changed.connect(lambda b: self.sb_busy.setText("Working…" if b else ""))
        self._state("IDLE")
        self._setup_orb()
        self._gesture_cam = None
        from PyQt6.QtCore import QObject, pyqtSignal

        class _GestureBridge(QObject):
            event = pyqtSignal(str, str)          # crosses from the camera thread to the window's thread

        self._gesture_bridge = _GestureBridge(self)
        self._gesture_bridge.event.connect(self._gesture_event)
        app = QApplication.instance()
        if app is not None:
            app.applicationStateChanged.connect(lambda _s: self._sync_orb())
        self._update_provider()

        # settings → behaviour
        self.settings_page.behaviour_changed.connect(self._apply_behaviour)
        self.settings_page.restart_requested.connect(self._restart_needed)
        self.settings_page.voice_changed.connect(lambda: (self.companion.refresh_voice(), self.orbit.refresh_voice()))

        # shortcuts
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self.open_palette)
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self._new_conversation)
        QShortcut(QKeySequence("Ctrl+,"), self, activated=lambda: self.go("Settings"))
        QShortcut(QKeySequence("Ctrl+Q"), self, activated=self.quit)
        QShortcut(QKeySequence("Ctrl+Shift+O"), self, activated=lambda: self.go("ORBIT"))
        QShortcut(QKeySequence("Ctrl+Shift+Space"), self, activated=self._presence_talk)
        self.orbit.immersive_changed.connect(self._immersive)
        QShortcut(QKeySequence("Ctrl+B"), self, activated=lambda: self.nav.set_collapsed(not self.nav.collapsed, notify=True))
        for i, name in enumerate(list(self.pages)[:9]):
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, activated=lambda n=name: self.go(n))

        # tray
        self.tray = None
        self.private_action: Optional[QAction] = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(icon, self)
            self.tray.setToolTip(APP_NAME)
            menu = QMenu()
            for text, fn in (("Show Prometheus", self.show_and_raise), ("New conversation", self._new_conversation), ("Stop current request", self.companion.stop)):
                a = QAction(text, menu)
                a.triggered.connect(fn)
                menu.addAction(a)
            self.private_action = QAction("Private mode (microphone off)", menu)
            self.private_action.setCheckable(True)
            self.private_action.toggled.connect(lambda on: self.presence.set_private(on))
            menu.addAction(self.private_action)
            menu.addSeparator()
            q = QAction("Quit Prometheus", menu)
            q.triggered.connect(self.quit)
            menu.addAction(q)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(lambda r: self.show_and_raise() if r in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick) else None)
            self.tray.show()
            self._tray_menu = menu

        # due reminders: delivered to the window (and a notification) while the app runs
        self.reminder_timer = QTimer(self)
        self.reminder_timer.timeout.connect(self.check_reminders)
        self.reminder_timer.start(REMINDER_POLL_MS)

        self._setup_presence()
        self._setup_awareness()
        self._setup_proactive()
        self._apply_behaviour()
        geo = settings.get("window_geometry")
        if isinstance(geo, list) and len(geo) == 4 and all(isinstance(v, int) for v in geo) and geo[2] >= 800 and geo[3] >= 500:
            self.setGeometry(*geo)
        last = LEGACY_SECTIONS.get(settings.get("last_section"), settings.get("last_section"))
        start = "Cockpit" if settings.get("cockpit_open_at_start") else last if last in self.pages else "Home"
        self.go(start)

    # ----- launch -----
    def play_launch(self, cinematic: bool = False) -> None:
        """Stellar Genesis, once per application start (never on tray restore or navigation). The cinematic
        version plays on the first launch and once after a feature update (or when asked from Settings), the
        everyday version on other starts, and a still frame under Reduce motion."""
        callbacks, self.after_launch = self.after_launch, []
        run_after = lambda: [QTimer.singleShot(150, cb) for cb in callbacks]  # noqa: E731
        from .. import __version__
        from ..services import launch_sequence as ls

        reduced = bool(self.settings.get("reduced_motion"))
        if cinematic:
            mode = ls.REDUCED if reduced else ls.CINEMATIC
        else:
            mode = ls.choose_mode(bool(self.settings.get("launch_animation")), reduced,
                                  self.settings.get("launch_intro_seen"), __version__)
        if mode is None:
            run_after()
            return
        first = cinematic or self.settings.get("launch_intro_seen") != ls.intro_key(__version__)
        try:
            from .launch import LaunchOverlay

            if getattr(self, "launch", None) is not None and self.launch.isVisible():
                self.launch.finish()
            timeline = ls.GenesisTimeline(mode, first=first)
            self.launch = LaunchOverlay(self, timeline, ls.gather_boot_checks(self.core, self.settings), self._launch_target)
            self.launch.done.connect(run_after)
            self.launch.start()
            if first:  # seen, even if skipped (as the first-launch introduction always has been)
                self.settings.set("launch_intro_seen", ls.intro_key(__version__))
        except Exception as e:  # the app is already usable; never let the animation block it
            self.statusBar().showMessage(f"Launch animation skipped: {e}", 6000)
            run_after()

    def _launch_target(self):
        """Where the launch sun lands: the Home sun's centre and radius, in window pixels (None off Home)."""
        home = self.pages.get("Home")
        sun = getattr(home, "sun", None)
        if home is None or sun is None or self.stack.currentWidget() is not home or not sun.isVisible():
            return None
        from .sun import glyph_radius

        c = sun.mapTo(self, sun.rect().center())
        return float(c.x()), float(c.y()), glyph_radius(sun.width(), sun.height())

    # ----- top bar -----
    def _topbar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("topbar")
        bar.setFixedHeight(56)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(24, 10, 18, 10)
        lay.setSpacing(10)
        self.crumb = label("", "faint", wrap=False)
        lay.addWidget(self.crumb)
        lay.addStretch(1)
        search = QPushButton(icons.icon("search", T.TEXT_FAINT), "  Search everything…        Ctrl+K")
        search.setObjectName("searchField")
        search.setAccessibleName("Search everything")
        search.setCursor(Qt.CursorShape.PointingHandCursor)
        search.clicked.connect(self.open_palette)
        lay.addWidget(search)
        self.camera_pill = label("●  CAMERA ON · gestures", "pill", wrap=False)
        self.camera_pill.setStyleSheet("background: rgba(255,107,94,0.14); color: #FF9A90; border: 1px solid rgba(255,107,94,0.4); font-weight: 600;")
        self.camera_pill.setToolTip("The camera is on for hand gestures. Frames stay on this computer and are not kept. Settings → Cockpit turns it off.")
        self.camera_pill.setAccessibleName("Camera on for hand gestures")
        self.camera_pill.hide()
        lay.addWidget(self.camera_pill)
        self.route_pill = label("", "pill", wrap=False)
        lay.addWidget(self.route_pill)
        self.orb_btn = QPushButton("Floating orb")
        self.orb_btn.setCheckable(True)
        self.orb_btn.setChecked(bool(self.settings.get("cockpit_orb")))
        self.orb_btn.setAccessibleName("Floating orb: show a small always-on-top sun when you switch to another app")
        self.orb_btn.setToolTip("A small always-on-top sun that shows the real state while you are in other apps. Click it to come back.")
        self.orb_btn.toggled.connect(self._orb_toggled)
        lay.addWidget(self.orb_btn)
        self.auto_pill = label("AUTO-APPROVE ON", "pill", wrap=False)
        self.auto_pill.setStyleSheet(T.pill_style("err"))
        self.auto_pill.setToolTip("Tools with real-world effects run without asking. Turn it off in Settings.")
        lay.addWidget(self.auto_pill)
        self.bell = QToolButton()
        self.bell.setIconSize(QSize(18, 18))
        self.bell.setAccessibleName("Notifications")
        self.bell.clicked.connect(self.toggle_activity)
        lay.addWidget(self.bell)
        self.notifications.listeners.append(self._bell_badge)
        self._bell_badge()
        return bar

    def _bell_badge(self) -> None:
        n = self.notifications.unread
        self.bell.setIcon(icons.icon("bell", T.ACCENT if n else T.TEXT_SECONDARY))
        self.bell.setText(str(n) if n else "")
        self.bell.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon if n else Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.bell.setToolTip(f"{n} new notifications" if n else "Notifications")

    def toggle_activity(self) -> None:
        d = self.activity
        if d.isVisible():
            d.hide()
            return
        try:
            audit = list(reversed(self.core.audit_tail(60)))
        except Exception:
            audit = []
        d.fill(self.notifications.items, audit)
        self._place_overlays()
        d.show()
        d.raise_()
        self.notifications.read_all()

    def notify(self, text: str, tone: str = "ok", detail: str = "", source: str = "") -> None:
        """A toast for the result of an action; kept in the activity centre; announced to screen readers."""
        self.toasts.show(text, tone, detail)
        self.notifications.add(text, detail, tone, source or self.current_section())
        self.setAccessibleDescription(f"{text}. {detail}".strip())

    def _place_overlays(self) -> None:
        w = min(420, max(320, self.width() // 3))
        top = 56
        self.activity.setGeometry(self.width() - w, top, w, self.height() - top - (self.statusBar().height() if self.statusBar() else 0))
        self.toasts.place()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if hasattr(self, "activity"):
            self._place_overlays()
        if getattr(self, "launch", None) is not None:
            try:
                self.launch.setGeometry(self.rect())
            except RuntimeError:
                self.launch = None

    # ----- navigation -----
    def go(self, name: str) -> None:
        name = LEGACY_SECTIONS.get(name, name)
        if name not in self.pages:
            return
        if hasattr(self, "_gesture_bridge"):
            QTimer.singleShot(0, self._sync_gestures)
        if name != "ORBIT" and getattr(self, "orbit", None) is not None and self.orbit.immersive:
            self.orbit.set_immersive(False)
        page = self.pages[name]
        self.stack.setCurrentWidget(page)
        self.nav.select(name)
        self.crumb.setText(f"{SECTION_GROUP.get(name, '')}  /  {name}")
        self.settings.set("last_section", name)
        try:
            page.refresh()
        except Exception as e:
            self.statusBar().showMessage(f"Could not refresh {getattr(page, 'title', name)}: {e}", 8000)
            self.notify(f"Could not load {name}", str(e), "err")

    def current_section(self) -> str:
        w = self.stack.currentWidget()
        return next((n for n, p in self.pages.items() if p is w), "")

    def open_palette(self) -> None:
        entries = [(f"Go to {n}", (lambda n=n: self.go(n)), "section") for n in self.pages]
        entries += [
            ("New conversation", self._new_conversation, "command"),
            ("Open ORBIT", lambda: self.go("ORBIT"), "command"),
            ("Talk in ORBIT", self._orbit_talk, "command"),
            ("Plan this conversation in ORBIT", self.plan_in_orbit, "command"),
            ("New ORBIT session", lambda: (self.go("ORBIT"), self.orbit.new_session()), "command"),
            ("Stop current request", self.companion.stop, "command"),
            ("Open the Cockpit", lambda: self.go("Cockpit"), "command"),
            ("Interrupt everything (reply, tools, speech, arm E-STOP)", self.cockpit.interrupt, "command"),
            ("Show or hide the floating orb", lambda: self.orb_btn.toggle(), "command"),
            ("Reconnect providers", self._reconnect, "command"),
            ("Toggle navigation", lambda: self.nav.set_collapsed(not self.nav.collapsed, notify=True), "command"),
            ("Quit Prometheus", self.quit, "command"),
        ]
        from ..services import search

        ws = self.core.paths().get("workspace", "")
        CommandPalette(entries, lambda q: search.search(self.core, self.conversations, q, ws), self.open_result, self).exec()

    def open_result(self, r: dict) -> None:
        kind = r.get("kind")
        if kind == "conversation":
            self.go("Companion")
            self.companion.open_conversation(r["target"])
        elif kind == "memory":
            self.go("Memory")
            page = self.pages["Memory"]
            if hasattr(page, "show_query"):
                page.show_query(r["title"][:60])
        elif kind == "reminder":
            self.go("Reminders & tasks")
        elif kind == "file":
            self.go("Workspace")
            page = self.pages["Workspace"]
            if hasattr(page, "reveal"):
                page.reveal(r["target"])
        elif kind == "activity":
            self.go("Trust & safety")

    # ----- Presence -----
    def _setup_presence(self) -> None:
        from .presence_bridge import PresenceBridge

        self.presence = PresenceBridge(self.settings, self, data_dir=self.paths.data_dir)
        self.presence.talk.connect(self._presence_talk)
        self.presence.private_changed.connect(self._private_changed)
        self.presence.heard.connect(self._presence_heard)
        self.presence.transition.connect(self._presence_transition)
        self.presence.level.connect(self.companion._audio_level)
        self.presence.barged_in.connect(self._presence_barged_in)
        svc = getattr(self.speech, "service", None)
        if svc is not None:                             # barge-in: the player feeds the echo canceller's reference
            self.presence.stop_speech = svc.stop        # thread-safe: called the moment barge-in fires
            if hasattr(svc, "player"):
                svc.player.tap = self.presence.reference.push
        ps = self.settings_page.presence
        ps.shortcut_requested.connect(lambda combo: self.presence.set_combo(combo))
        ps.changed.connect(self._presence_setting)
        ps.download_requested.connect(self.presence.setup_models)
        self.presence.shortcut_changed.connect(ps.show_status)
        self.presence.voice_changed.connect(ps.show_voice)
        self.presence.setup_progress.connect(ps.show_progress)
        # the floating orb shows the voice pipeline: phase, microphone, captions of what was heard and said
        self._presence_interrupted = False
        self._presence_phase = self.presence.pipeline.phase   # as of the last transition handled here
        self.presence.mic_changed.connect(self._orb_microphone)
        self.presence.level.connect(lambda lv: self.orb.set_level(lv) if self.presence.pipeline.phase in ("wake", "capturing") else None)
        self.companion.spoken_line.connect(lambda line: self._caption("PROMETHEUS", line, "accent", max(3.0, 0.42 * len(line.split()) + 1.5)))
        self.orb.caption.clicked.connect(self._caption_clicked)
        self._orb_microphone(self.presence.microphone())
        self._private_changed(self.presence.private(), announce=False)
        st = self.presence.start_shortcut()
        if st.conflict:
            self.notify("Talk shortcut not registered", "warn", st.sentence() + " Settings → Presence.", "Settings")
        self.presence.start_voice()

    # ----- proactive notices (Presence Phase K) -----
    def _setup_proactive(self) -> None:
        from ..services.presence.proactive import Proactive

        self.proactive = Proactive(self.settings)
        self._last_kind = ""
        self.companion.activity.connect(self._companion_event)
        self.companion.approval.connect(self._approval_event)
        self.companion.tool_detail.connect(self._engineering_event)

    def _engineering_event(self, tool: str, args: dict, result: dict) -> None:
        """Phase L: a test run, build, recorded experiment or project milestone that really happened becomes a notice."""
        from ..services.presence.engineering_events import classify

        ev = classify(tool, args, result, self.companion.conv.get("mission"))
        if ev is not None:
            self.announce(ev.title, ev.body, ev.priority, ev.tone, ev.source, ev.key, ev.category)

    def _away(self) -> bool:
        return not (self.isVisible() and self.isActiveWindow() and not self.isMinimized())

    def announce(self, title: str, body: str = "", priority: str = "normal", tone: str = "info", source: str = "", key: str = "",
                 category: str = "") -> str:
        """One real event, delivered by priority, quiet hours and whether you are in front. Returns what happened."""
        from ..services.presence.proactive import Notice

        d = self.proactive.offer(Notice(title, body, priority, tone, source, key, category), away=self._away())
        if d.merged:
            self.notifications.bump(key)
            return "merged"
        self.notifications.add(title + (" (held: quiet hours)" if d.held else ""), body, tone, source, key, d.held, priority)
        if d.toast:
            self.toasts.show(title, tone, body)
        if d.caption:
            self._caption(title.upper()[:28], body or title, "warn" if tone in ("warn", "err") else "accent", 8)
        if d.tray and self.tray is not None:
            self.tray.showMessage(APP_NAME, d.tray_text or (f"{title}: {body}" if body else title),
                                  QSystemTrayIcon.MessageIcon.Warning if tone in ("warn", "err") else QSystemTrayIcon.MessageIcon.Information, 10_000)
        if d.speak and (getattr(self.companion.tts, "enabled", False) or getattr(self.companion.tts, "local", False)):
            self.companion.tts.speak(f"{title}. {body}"[:220], force=True)
        return "held" if d.held else "shown"

    def _companion_event(self, kind: str, text: str) -> None:
        """Real Companion events that matter when you are not looking: a reply finished, something failed."""
        if not self._away():
            return
        if kind == "companion" and text.startswith("Reply finished"):
            last = next((str(m.get("content") or "") for m in reversed(self.companion.messages) if m.get("role") == "assistant" and m.get("content")), "")
            first = " ".join(last.split())[:140]
            m = self.companion.conv.get("mission")
            if m:   # a Forge mission's turn ended: say which mission, it may be waiting for the next step from you
                from ..services.forge_missions import DISCIPLINES

                name = DISCIPLINES.get(m.get("discipline", ""), {}).get("name", "Forge")
                self.announce(f"{name} mission: step finished", f"{m.get('project', '')} — {first}" if first else str(m.get("project", "")),
                              "normal", "ok", "Companion", f"mission:{m.get('id', '')}:{len(self.companion.messages)}", "engineering")
            else:
                self.announce("Prometheus answered", first or text, "normal", "ok", "Companion", f"reply:{len(self.companion.messages)}", "replies")
        elif kind == "error":
            self.announce("Something failed", text[:160], "normal", "err", "Companion", f"error:{text[:60]}", "problems")

    def _approval_event(self, what: str, tool: str) -> None:
        if what == "waiting" and self._away():
            p = getattr(self.companion, "pending", None)
            self.announce("Needs your OK", (p.title if p is not None else tool) + " — the work is paused until you answer.",
                          "urgent", "warn", "Companion", f"approval:{getattr(p, 'id', tool)}", "approvals")

    def _maybe_brief(self) -> None:
        """The morning brief, once a day at the chosen time (or the first moment after it that Prometheus runs)."""
        pr = getattr(self, "proactive", None)
        if pr is None or not pr.brief_due():
            return
        from ..services import workspace_info

        try:
            jobs = list(self.core.p.scheduler_engine.list_jobs() or [])
        except Exception:
            jobs = []
        try:
            root = self.core.paths().get("workspace", "")
            changed = [f["rel"] for f in workspace_info.recent_files(root, days=1, limit=20)] if root else []
        except Exception:
            changed = []
        title, lines = pr.compose_brief(jobs, changed, self.companion.approval_waiting())
        pr.mark_brief()
        self.companion.add("Morning brief", "\n".join(lines), T.AMBER)
        self.announce(title, " ".join(lines)[:300], "normal", "accent", "Companion", "brief:" + time.strftime("%Y-%m-%d"))

    # ----- desktop awareness (Presence Phase I) -----
    def _setup_awareness(self) -> None:
        from ..services import workspace_info
        from ..services.presence import privacy
        from ..services.presence.awareness import Awareness

        def reminders():
            return list(self.core.p.scheduler_engine.list_jobs() or [])

        def recent(root):
            return [f["rel"] for f in workspace_info.recent_files(root, days=1, limit=3)]

        self.awareness = Awareness(self.settings, self.platform, privacy.GATE,
                                   workspace_fn=lambda: self.core.paths().get("workspace", ""), reminders_fn=reminders, recent_fn=recent)
        self.core.p.DESKTOP_CONTEXT_FN = self.awareness.context     # read by the core's one context builder, per request
        self._look: Optional[dict] = None
        self._look_timer = QTimer(self)
        self._look_timer.setSingleShot(True)
        self._look_timer.timeout.connect(self._look_capture)
        self.companion.screen_look_requested.connect(self._look_at_screen)
        self.companion.stop_requested.connect(lambda: self._look_cancel("Cancelled: Prometheus did not look at your screen."))
        try:  # the window you switch to is noted a moment after Prometheus loses focus (only if allowed)
            from PyQt6.QtWidgets import QApplication

            QApplication.instance().applicationStateChanged.connect(
                lambda st: QTimer.singleShot(800, self.awareness.sample) if st != Qt.ApplicationState.ApplicationActive else None)
        except Exception:
            pass

    def _screen_grab(self):
        """One picture of the screen under the pointer (the primary screen otherwise). Replaced in tests."""
        from PyQt6.QtGui import QCursor, QGuiApplication

        scr = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        return scr.grabWindow(0)

    def _look_at_screen(self, text: str) -> None:
        from ..services.presence import privacy
        from ..services.presence.awareness import LOOK_DELAY_MS

        if self._look is not None:
            self.companion.look_not_taken(text, "Already about to look at your screen.")
            return
        if privacy.GATE.private:
            self.companion.look_not_taken(text, "Private mode is on, so Prometheus did not look at your screen. Nothing was sent.")
            return
        if self.settings.get("presence_screen_look") is False:
            self.companion.look_not_taken(text, "Looking at your screen is off (Settings → Presence). Nothing was sent.")
            return
        router = self.core.router
        if not getattr(router, "configured", False):
            self.companion.look_not_taken(text, "No model provider is configured, so nothing was sent.")
            return
        if not router.sees_images():
            self.companion.look_not_taken(text, router.why_no_vision() + " Nothing was sent.")
            return
        secs = LOOK_DELAY_MS / 1000
        self._look = {"text": text, "hid": []}
        self.companion.add("System", f"Looking at your screen in {secs:g} s. Press Esc or Stop, or click the orb's caption, to cancel.", T.WARN)
        self._orb_badge_look(True)
        self._caption("LOOKING", f"Looking at your screen in {secs:g} s — click to cancel.", "warn", 0)
        self.activity_log_note("presence", "Asked to look at the screen (countdown started)")
        self._look_timer.start(LOOK_DELAY_MS)

    def activity_log_note(self, kind: str, text: str) -> None:
        try:
            self.cockpit.feed.add("system", text)
        except Exception:
            pass

    def _orb_badge_look(self, on: bool) -> None:
        orb = getattr(self, "orb", None)
        if orb is None:
            return
        if on:
            orb.set_state(self.cockpit.cstate, 0, "looking")
        else:
            self._orb_state(self.cockpit.cstate)

    def _look_cancel(self, why: str) -> None:
        if self._look is None:
            return
        self._look_timer.stop()
        look, self._look = self._look, None
        self._orb_badge_look(False)
        if getattr(self, "orb", None) is not None and self.orb.caption.label == "LOOKING":
            self.orb.caption.clear()
        self.companion.look_not_taken(look["text"], why)

    def _look_capture(self) -> None:
        """Hide Prometheus's own windows for a moment so the picture shows your screen, then take it."""
        if self._look is None:
            return
        hid = []
        for w in (self, getattr(self, "orb", None), getattr(getattr(self, "orb", None), "caption", None)):
            if w is not None and w.isVisible():
                w.hide()
                hid.append(w)
        self._look["hid"] = hid
        QTimer.singleShot(250 if hid else 0, self._look_take)

    def _look_take(self) -> None:
        from ..services.presence.awareness import encode

        look = self._look
        if look is None:
            return
        shot, err = None, ""
        try:
            shot = encode(self._screen_grab())
        except Exception as e:
            err = f"The screen could not be captured ({type(e).__name__}). Nothing was sent."
        for w in look["hid"]:
            w.show()
        if self in look["hid"]:
            self.show_and_raise()
        self._look = None
        self._orb_badge_look(False)
        if getattr(self, "orb", None) is not None and self.orb.caption.label == "LOOKING":
            self.orb.caption.clear()
        if shot is None:
            self.companion.look_not_taken(look["text"], err)
            return
        self.activity_log_note("presence", f"Looked at the screen ({shot.width}×{shot.height}, sent with one message, not kept)")
        if self.current_section() != "Companion":
            self.go("Companion")
        self.companion.send(look["text"], image=shot, shown=True)

    def _presence_setting(self, key: str) -> None:
        if key in ("cockpit_orb", "presence_orb_mode", "presence_orb_size"):
            self.orb.set_size(str(self.settings.get("presence_orb_size") or "default"))
            if self.orb_btn.isChecked() != bool(self.settings.get("cockpit_orb")):
                self.orb_btn.setChecked(bool(self.settings.get("cockpit_orb")))   # writes the setting and syncs
            self._sync_orb()
        elif key == "presence_private":
            self.presence.set_private(bool(self.settings.get("presence_private")))
        elif key == "presence_hotkey_global":
            self.presence.start_shortcut()
        elif key == "presence_barge_in" and self.settings.get("presence_barge_in"):
            self.presence.start_voice()                   # the engine opens the microphone while a reply plays
        elif key in ("presence_wake", "presence_wake_sensitivity"):
            st = self.presence.start_voice()
            if key == "presence_wake" and self.settings.get("presence_wake") and st["stt"] and not st["models"].get("ready") and st["models"].get("runtime", True):
                self.presence.setup_models()          # turning it on is the request to download its models

    def _presence_transition(self, t) -> None:
        """Real pipeline events: the Companion's sun and state line, the tray tooltip, and bringing the window up
        when the wake word is heard from another app."""
        self._presence_phase = t.after                  # the event being handled, not the live phase (it may be ahead)
        if t.event == "wake_detected" and getattr(self, "awareness", None) is not None and not self.isActiveWindow():
            self.awareness.sample()                     # the app you were in when you said its name (if allowed)
        self._presence_interrupted = (t.event == "barge_in" and t.accepted) or (self._presence_interrupted and t.after == "capturing")
        self.companion.presence_phase(t.after, interrupted=self._presence_interrupted)
        self._orb_state(self.cockpit.cstate)
        orb_on = getattr(self, "orb", None) is not None and self.orb.isVisible()
        if t.event == "wake_detected" and not self.isActiveWindow() and not orb_on:
            self.show_and_raise()                       # no orb on screen: the window is where you see it listening
        if orb_on:
            if t.after == "wake":
                self._caption("HEARD YOU", "Yes?", "highlight", 0)
            elif t.after == "capturing":
                self._caption("STOPPED · LISTENING" if self._presence_interrupted else "LISTENING", "Go ahead, I'm listening.", "highlight", 0)
            elif t.after == "transcribing":
                self._caption("TRANSCRIBING", "Checking your words on this computer…", "accent", 0)
            elif t.before in ("wake", "capturing", "transcribing") and self.orb.caption.label in ("HEARD YOU", "LISTENING", "STOPPED · LISTENING", "TRANSCRIBING"):
                self.orb.caption.clear()
        if self.tray is not None:
            words = {"monitoring": "listening for “Prometheus”", "wake": "listening", "capturing": "listening",
                     "transcribing": "turning your words into text", "private": "Private mode: microphone off",
                     "error": "voice stopped — Settings → Presence"}.get(t.after, "")
            self.tray.setToolTip(f"{APP_NAME} — {words}" if words else APP_NAME)
        if t.after == "error" and t.detail:
            self.statusBar().showMessage(t.detail, 8000)

    def _presence_barged_in(self) -> None:
        """The person talked over a reply: the speech already stopped; say so and show listening. The rest of a
        reply that is still streaming is not spoken."""
        self.companion.hush()
        self.statusBar().showMessage("You talked over the reply, so it stopped. Listening…", 5000)
        if self.tray is not None:
            self.tray.setToolTip(f"{APP_NAME} — stopped speaking, listening")
        if self.current_section() not in ("Companion", "Cockpit", "ORBIT"):
            self.go("Companion")

    def _presence_heard(self, heard) -> None:
        """A hands-free request was transcribed: assess it, then send it or put it in the box."""
        from ..services.presence.transcript import assess

        if heard.error:
            self.companion.voice_heard("", False, f"Speech recognition failed: {heard.error}"[:200])
            return
        if heard.text.strip() and self.companion.approval_waiting() and getattr(self.companion, "pending", None) is not None:
            # an approval is waiting: these words answer it (short replies like "yes" skip the hands-free checks)
            if self.current_section() != "Companion":
                self.go("Companion")
            out = self.companion.approval_words(heard.text, by_voice=True, heard_at=(heard.started or None))
            self._caption({"approved": "APPROVED", "denied": "DENIED"}.get(out, "NEEDS YOUR OK"), f"“{heard.text.strip()[:80]}”",
                          "highlight" if out == "approved" else "warn", 5)
            return
        hands_free = str(self.settings.get("presence_submit") or "hands_free") == "hands_free"
        v = assess(heard.text, heard.speech_s, hands_free)
        if self.current_section() in ("Cockpit", "ORBIT") and v.text:
            self.cockpit_or_orbit_text(v.text)
            return
        if self.current_section() != "Companion" and v.text:
            self.go("Companion")
        outcome = self.companion.voice_heard(v.text, v.submit, v.reason)
        if outcome == "sent":
            self._caption("YOU", f"“{v.text}”", "highlight", 5)
        elif outcome == "box":
            self._caption("IN THE BOX", f"“{v.text}” — {v.reason or 'check it and press Send.'} Click to open.", "warn", 8)
        elif v.reason:
            self._caption("NOTHING SENT", v.reason, "neutral", 5)

    def cockpit_or_orbit_text(self, text: str) -> None:
        """Hands-free words while the Cockpit or ORBIT is in front go into its box (not sent by themselves)."""
        page = self.cockpit if self.current_section() == "Cockpit" else self.orbit
        box = getattr(page, "input", None) or getattr(page, "composer", None)
        if box is not None and hasattr(box, "setText"):
            box.setText(text)
            box.setFocus()
        else:
            self.go("Companion")
            self.companion.voice_heard(text, False, "")

    def _private_changed(self, on: bool, announce: bool = True) -> None:
        if on:                                          # close every microphone that is open right now
            self.companion.set_listening(False)
            if getattr(self.orbit, "listening", False):
                self.orbit._stop_listening()
        if getattr(self, "private_action", None) is not None and self.private_action.isChecked() != on:
            self.private_action.blockSignals(True)
            self.private_action.setChecked(on)
            self.private_action.blockSignals(False)
        self.settings_page.presence.show_private(on)
        if announce:
            self.statusBar().showMessage("Private mode on: the microphone is off." if on else "Private mode off.", 5000)

    def _presence_talk(self) -> None:
        """The talk shortcut, from any app (system-wide) or in the window: one path. Talks where you are (the
        Cockpit or ORBIT); elsewhere the Companion's Talk, whose words go into the box for you to check."""
        if self.presence.private():
            self.notify("Private mode is on", "info", "The microphone stays off. Turn Private mode off in the tray menu or Settings → Presence.", "Settings")
            return
        if not self.isActiveWindow():
            if getattr(self, "awareness", None) is not None:
                self.awareness.sample()                 # the app you pressed the shortcut in (if allowed)
            self.show_and_raise()
        section = self.current_section()
        if section in ("Cockpit", "ORBIT"):
            self._orbit_talk()
            return
        if self.presence.can_talk():                    # hands-free: stops by itself when you finish speaking
            if section != "Companion":
                self.go("Companion")
            self.companion.set_listening(False)
            self.companion.hush()
            self.presence.talk_now()
            return
        if not self.companion.mic_available():
            self.notify("Voice input is not set up", "warn", "Settings → Voice → Set up voice input. You can type meanwhile.", "Settings")
            return
        if section != "Companion":
            self.go("Companion")
        self.companion.set_listening(not self.companion.listening())

    # ----- ORBIT -----
    def _orbit_talk(self) -> None:
        if self.current_section() == "Cockpit":
            self.cockpit.toggle_talk()                 # in the Cockpit, Ctrl+Shift+Space talks there
            return
        self.go("ORBIT")
        self.orbit.talk_shortcut()

    def plan_in_orbit(self, objective: str = "") -> None:
        """Contextual entry: start an ORBIT session from what you were doing (the open conversation's
        last message, a Forge objective, a workspace folder). Only text you already wrote is carried over."""
        if not objective:
            msgs = [m for m in self.companion.messages if m.get("role") == "user" and isinstance(m.get("content"), str)]
            objective = msgs[-1]["content"].strip() if msgs else ""
        self.go("ORBIT")
        self.orbit.new_session(objective[:600], {"from": self.current_section()})

    def _immersive(self, on: bool) -> None:
        """Immersive ORBIT: only the stage and its panels; Esc or Exit immersive brings the window back."""
        self.nav.setVisible(not on)
        self.topbar.setVisible(not on)
        self.statusBar().setVisible(not on)
        if on and self.current_section() != "ORBIT":
            self.go("ORBIT")

    def _new_conversation(self) -> None:
        self.go("Companion")
        self.companion.new_conversation()

    def _reconnect(self) -> None:
        ok = self.core.reload_router()
        self._update_provider()
        self.companion.refresh()
        self.notify("Providers reconnected" if ok else "No provider could be configured", "" if ok else "Add a key in Settings, or start Ollama.", "ok" if ok else "warn")

    # ----- status -----
    def _state(self, state: str) -> None:
        from .pages.companion import ORB_STATES

        _, text, colour = ORB_STATES.get(state, ORB_STATES["IDLE"])
        self.sb_state.setText(f"● {text}")
        self.sb_state.setStyleSheet(f"color: {colour};")
        if state in ("SUCCESS", "IDLE", "ERROR"):
            self._update_provider()

    def _update_provider(self) -> None:
        r = self.core.router
        auto = bool(self.settings.get("auto_approve"))
        self.auto_pill.setVisible(auto)
        if not r.configured:
            self.sb_provider.setText(f"No provider: {r.error}")
            self.route_pill.setText("No provider")
            self.route_pill.setStyleSheet(T.pill_style("warn"))
            self.route_pill.setToolTip("Add a key in Settings → Providers, or start Ollama.")
            return
        used = r.last_used_provider or r.provider
        model = r.last_used_model or r.default_model
        self.sb_provider.setText(f"{used} · {model}" + ("  ·  AUTO-APPROVE ON" if auto else ""))
        self.route_pill.setText(f"{used} · {model}")
        self.route_pill.setStyleSheet(T.pill_style("ok" if r.last_used_provider else "neutral"))
        self.route_pill.setToolTip("Last provider and model used" if r.last_used_provider else "Configured; not used yet in this session")

    # ----- behaviour -----
    def _apply_behaviour(self) -> None:
        reduced = bool(self.settings.get("reduced_motion"))
        self.companion.set_reduced_motion(reduced)
        self.orbit.set_reduced_motion(reduced)
        home = self.pages.get("Home")
        if hasattr(home, "set_reduced_motion"):
            home.set_reduced_motion(reduced)
        self.cockpit.set_reduced_motion(reduced)
        self.cockpit.set_telemetry_rate(self.settings.get("cockpit_telemetry") == "slow")
        if getattr(self, "orb", None) is not None:
            self.orb.set_reduced_motion(reduced)
            if self.orb_btn.isChecked() != bool(self.settings.get("cockpit_orb")):
                self.orb_btn.blockSignals(True)
                self.orb_btn.setChecked(bool(self.settings.get("cockpit_orb")))
                self.orb_btn.blockSignals(False)
            if hasattr(self.settings_page, "presence"):
                self.settings_page.presence.show_orb()
            self._sync_orb()
        if hasattr(self, "_gesture_bridge"):
            self._sync_gestures()
        self._update_provider()

    def _restart_needed(self) -> None:
        self.statusBar().showMessage("The new workspace applies the next time Prometheus starts. Quit and reopen it.", 0)
        self.settings_page.ws_lbl.setText(f"{self.settings.get('workspace')}  (applies after restart)")

    def check_reminders(self) -> None:
        try:
            due = self.core.drain_due()
        except Exception as e:
            self.statusBar().showMessage(f"Reminder check failed: {e}", 8000)
            return
        for job in due:
            text = str(job.get("text") or job.get("task") or "Reminder")
            self.companion.add("Reminder", text, T.AMBER)
            # a reminder is something you asked for: urgent (it breaks through quiet hours); shown in the window too
            key = f"reminder:{job.get('id', '')}:{job.get('next_fire', '') or job.get('fired_at', '') or text[:40]}"
            if getattr(self, "proactive", None) is not None:
                self.announce("Reminder", text, "urgent", "accent", "Reminders & tasks", key)
            else:
                self.notify("Reminder", text, "accent", "Reminders & tasks")
        self._maybe_brief()

    # ----- window lifecycle -----
    def show_and_raise(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def changeEvent(self, e: QEvent) -> None:
        if e.type() == QEvent.Type.WindowStateChange:
            self.companion.pause_animation(self.isMinimized())
            self._sync_orb()
            if hasattr(self, "_gesture_bridge"):
                self._sync_gestures()
        elif e.type() == QEvent.Type.ActivationChange:
            self.companion.set_window_active(self.isActiveWindow())
            self._sync_orb()
        super().changeEvent(e)

    def hideEvent(self, e) -> None:
        self.companion.pause_animation(True)
        super().hideEvent(e)
        self._sync_orb()
        if hasattr(self, "_gesture_bridge"):
            self._sync_gestures()

    def showEvent(self, e) -> None:
        self.companion.pause_animation(False)
        super().showEvent(e)
        self._sync_orb()

    # ----- the floating orb -----
    def _setup_orb(self) -> None:
        from .orb_window import FloatingOrb

        self.orb = FloatingOrb(self.settings)
        self.orb.open_cockpit.connect(lambda: (self.show_and_raise(), self.go("Cockpit")))
        self.orb.talk.connect(lambda: (self.show_and_raise(), self.go("Cockpit"), self.cockpit.toggle_talk()))
        self.orb.interrupt.connect(self.cockpit.interrupt)
        self.orb.hide_requested.connect(lambda: self.orb_btn.setChecked(False))
        self.settings_page.cockpit.reset_orb.connect(self.orb.place)
        self.cockpit.state_changed.connect(self._orb_state)
        self.companion.approval.connect(lambda *_a: self._orb_state(self.cockpit.cstate))
        self.companion.audio_level.connect(self.orb.set_level)
        self.orb.set_reduced_motion(bool(self.settings.get("reduced_motion")))
        self._orb_state(self.cockpit.cstate)

    def _orb_state(self, state: str) -> None:
        if getattr(self, "orb", None) is None:
            return
        waiting = self.companion.approval_waiting()
        display = ""
        if getattr(self, "presence", None) is not None:
            from ..services.presence.state import display_state

            display = display_state(state, getattr(self, "_presence_phase", "off"), getattr(self, "_presence_interrupted", False), waiting)
        before = self.orb.display
        self.orb.set_state(state, 1 if waiting else 0, display)
        if display == "approval" and before != "approval":
            self._caption("NEEDS YOUR OK", "One approval is waiting. Click to review it.", "warn", 0)
        elif before == "approval" and display != "approval" and self.orb.caption.label == "NEEDS YOUR OK":
            self.orb.caption.clear()
        elif display == "error" and before != "error":
            self._caption("SOMETHING FAILED", self.companion.last_error or "Something went wrong. Click for details.", "err", 6)

    def _orb_microphone(self, mic: dict) -> None:
        if getattr(self, "orb", None) is not None:
            self.orb.set_microphone(mic)

    def _caption(self, label: str, text: str, tone: str = "accent", seconds: float = 4.0) -> None:
        """A line beside the floating orb, only while the orb is on screen (the window shows the same itself)."""
        orb = getattr(self, "orb", None)
        if orb is not None and orb.isVisible():
            orb.caption.show_text(label, text, tone, seconds)

    def _orb_toggled(self, on: bool) -> None:
        self.settings.set("cockpit_orb", on)
        if hasattr(self.settings_page, "presence"):
            self.settings_page.presence.show_orb()
        if on:
            self.orb.place()
            always = self.settings.get("presence_orb_mode") == "always"
            self.notify("Floating orb on", "ok", ("It stays over every app" if always else "It appears when you switch to another app")
                        + "; click it to come back. Settings → Presence changes when it shows and its size.", "Settings")
        self._sync_orb()

    def _sync_orb(self) -> None:
        orb = getattr(self, "orb", None)
        if orb is None:
            return
        from .orb_window import application_active, orb_should_show

        # "in front": one of Prometheus's own windows is the active one (the orb never takes focus)
        show = orb_should_show(bool(self.settings.get("cockpit_orb")) and not self._quitting,
                               application_active() or self.isActiveWindow(), self.isVisible(), self.isMinimized(),
                               str(self.settings.get("presence_orb_mode") or "away"))
        if show and not orb.isVisible():
            orb.show()
        elif not show and orb.isVisible():
            orb.hide()

    # ----- hand gestures (experimental) -----
    def _sync_gestures(self) -> None:
        """The camera runs only while gestures are on (with consent), the Cockpit is on screen and the window
        is not minimised or hidden. Anything else closes it."""
        from ..services import gestures

        want = (bool(self.settings.get("cockpit_gestures")) and bool(self.settings.get("cockpit_gesture_consent"))
                and self.current_section() == "Cockpit" and self.isVisible() and not self.isMinimized() and not self._quitting)
        if want and gestures.availability()[0]:
            if self._gesture_cam is None:
                self._gesture_cam = gestures.GestureCamera(lambda name, detail: self._gesture_bridge.event.emit(name, detail))
                self._gesture_cam.start()
        elif self._gesture_cam is not None:
            cam, self._gesture_cam = self._gesture_cam, None
            cam.stop()
            self.camera_pill.hide()

    def _gesture_event(self, name: str, detail: str) -> None:
        if name == "camera_on":
            self.camera_pill.show()
        elif name == "camera_off":
            self.camera_pill.hide()
        elif name == "interrupt":
            self.cockpit.feed.add("you", "Gesture: open hand held for one second")
            self.cockpit.interrupt()
        elif name == "error":
            self.camera_pill.hide()
            self._gesture_cam = None
            self.cockpit.feed.add("error", f"Gestures stopped: {detail}")
            self.notify("Hand gestures stopped", "warn", detail, "Cockpit")

    def open_spatial_item(self, item: dict) -> None:
        """Double-click on the Cockpit's spatial workspace: open the item in its own section."""
        kind, iid = item.get("kind"), item.get("id", "")
        if kind == "conversation":
            self.go("Companion")
            self.companion.open_conversation(iid)
        elif kind in ("project", "experiment"):
            self.go("Engineering")
            page = self.pages["Engineering"]
            if kind == "project" and hasattr(page, "projects"):
                page.mode.button(2).setChecked(True)
                page._mode(2)
                page.projects._select(iid)
        elif kind == "reminder":
            self.go("Reminders & tasks")
        elif kind == "memory":
            self.go("Memory")
            page = self.pages["Memory"]
            if hasattr(page, "show_query"):
                page.show_query(str(item.get("text", ""))[:60])

    def closeEvent(self, e: QCloseEvent) -> None:
        if not self._quitting and self.tray is not None and self.settings.get("close_to_tray"):
            e.ignore()
            self.hide()
            self.tray.showMessage(APP_NAME, "Still running in the tray. Quit from the tray menu.", QSystemTrayIcon.MessageIcon.Information, 4000)
            return
        self._shutdown()
        e.accept()
        QApplication.instance().quit()

    def quit(self) -> None:
        self._quitting = True
        self.close()

    def _caption_clicked(self) -> None:
        if getattr(self, "_look", None) is not None:
            self._look_cancel("Cancelled: Prometheus did not look at your screen.")
            return
        self.show_and_raise()
        self.go("Companion")

    def _shutdown(self) -> None:
        self.reminder_timer.stop()
        aw = getattr(self, "awareness", None)
        if aw is not None and getattr(self.core.p, "DESKTOP_CONTEXT_FN", None) == aw.context:   # bound methods: ==, not is
            self.core.p.DESKTOP_CONTEXT_FN = None
        self._quitting = True
        if getattr(self, "presence", None) is not None:
            self.presence.shutdown()                    # releases the system-wide shortcut first
        if getattr(self, "_gesture_cam", None) is not None:
            self._gesture_cam.stop()
            self._gesture_cam = None
        if getattr(self, "orb", None) is not None:
            self.orb.hide()
            self.orb.close()
        try:
            g = self.geometry()
            self.settings.set("window_geometry", [g.x(), g.y(), g.width(), g.height()])
        except Exception:
            pass
        self.companion.shutdown()
        try:
            self.pages["Robot arm"].shutdown()          # disarms and closes a controller link, if one is open
        except Exception:
            pass
        self.orbit.shutdown()
        self.speech.shutdown()
        if self.tray is not None:
            self.tray.hide()
