# PyInstaller spec for Prometheus Desktop (one-folder build). Run from the repository root:
#   pyinstaller packaging/prometheus.spec --noconfirm
# Only source files and two read-only reference files are bundled. No personal state (memory,
# sessions, audit log, settings) and no .env or keys: those live in the user's data folder and the
# OS credential store, never in the install folder.
import os

from PyInstaller.utils.hooks import collect_dynamic_libs

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))  # noqa: F821 (SPECPATH is defined by PyInstaller)

CORE_MODULES = [
    "prometheus", "gui_orb", "gui_markdown", "gui_config", "gui_session", "gui_birth", "state_io",
    "safety", "memory_graph", "skill_forge", "patch_gate", "reflection", "engineering", "arm_sim",
    "obsidian_memory", "sibling_adapter", "arm_bridge", "arm_gesture", "risk",
    # the optional Anthropic provider (imported when an Anthropic key is set) and its SDK
    "anthropic_provider", "anthropic",
    # the engineering laboratory (imported lazily by the engineering_lab tool and the desktop lab)
    "eng", "eng._util", "eng.calibration", "eng.hil", "eng.arm_dynamics", "eng.arm_benchmark", "eng.gesture_lab", "eng.structures",
    "eng.machine", "eng.optimize", "eng.atmosphere", "eng.compressible", "eng.propulsion", "eng.trajectory", "eng.control",
    "eng.uncertainty", "eng.experiments", "eng.plots", "eng.report", "eng.registry", "eng.metadata", "eng.units", "eng.projects", "eng.compare", "eng.studies", "eng.advisor",
    "eng.firmware_native", "eng.arm_validation", "app.services.arm_link",
    # the Cockpit (imported by the window; the orb, settings and gestures lazily). cv2/mediapipe are NOT bundled:
    # gestures say they are unavailable without them
    "app.services.cockpit", "app.services.telemetry", "app.services.gestures", "app.ui.pages.cockpit", "app.ui.orb_window",
    "app.ui.cockpit_settings", "psutil",
    # pyserial: the Robot arm → Controller link lists and opens serial ports (P5); pure Python, ~100 KB
    "serial", "serial.tools", "serial.tools.list_ports", "serial.tools.list_ports_windows", "serial.serialwin32",
    "PyQt6.QtSvg", "PyQt6.QtSvgWidgets",
    # Presence: wake word and voice activity run in-process through sherpa-onnx (its native libraries are collected
    # below); the models themselves are downloaded on demand into the data folder, never bundled
    "app.services.presence", "app.services.presence.state", "app.services.presence.hotkey", "app.services.presence.privacy",
    "app.services.presence.models", "app.services.presence.wake", "app.services.presence.vad", "app.services.presence.audio",
    "app.services.presence.transcript", "app.services.presence.echo", "app.services.presence.spoken", "app.services.presence.diagnostics", "app.services.presence.awareness", "app.services.presence.consent", "app.services.presence.proactive", "app.services.presence.engineering_events", "app.ui.presence_bridge", "app.ui.presence_settings", "sherpa_onnx",
]

a = Analysis(  # noqa: F821
    [os.path.join(ROOT, "app", "launcher.py")],
    pathex=[ROOT],
    hiddenimports=CORE_MODULES + ["app.application", "keyring.backends.Windows", "win32ctypes.core", "unittest"],
    binaries=collect_dynamic_libs("sherpa_onnx"),
    datas=[
        (os.path.join(ROOT, "permissions.example.json"), "."),
        (os.path.join(ROOT, "evals", "results.json"), "evals"),
    ],
    # Voice input (Whisper/PyTorch) is optional and multi-gigabyte: not bundled. Settings → Voice says so.
    excludes=["torch", "whisper", "openai_whisper", "tkinter", "matplotlib", "IPython", "pytest", "PyQt6.QtWebEngineCore", "PyQt6.QtQuick", "PyQt6.QtQml", "PyQt6.QtMultimedia"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Prometheus",
    console=False,
    icon=os.path.join(SPECPATH, "prometheus.ico"),  # noqa: F821
    version=os.path.join(SPECPATH, "version_info.txt") if os.path.exists(os.path.join(SPECPATH, "version_info.txt")) else None,  # noqa: F821
)
coll = COLLECT(exe, a.binaries, a.datas, name="Prometheus")  # noqa: F821
