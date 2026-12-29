"""Linux adapter: XDG folders, an XDG autostart entry, Secret Service through `keyring`.
Built to the contract; tray and notifications depend on the desktop environment."""

from __future__ import annotations

import os

from .base import Platform


def _xdg(var: str, fallback: str) -> str:
    return os.environ.get(var) or os.path.join(os.path.expanduser("~"), fallback)


class LinuxPlatform(Platform):
    name = "linux"

    def data_dir(self) -> str:
        return self._ensure(os.path.join(_xdg("XDG_DATA_HOME", ".local/share"), "prometheus"))

    def default_workspace(self) -> str:
        return os.path.join(os.path.expanduser("~"), "Prometheus Workspace")

    def credential_backend(self) -> str:
        return "Secret Service (GNOME Keyring / KWallet)"

    def _autostart(self) -> str:
        return os.path.join(_xdg("XDG_CONFIG_HOME", ".config"), "autostart", "prometheus.desktop")

    def launch_at_login(self) -> bool:
        return os.path.exists(self._autostart())

    def set_launch_at_login(self, enabled: bool, command: str) -> None:
        path = self._autostart()
        if not enabled:
            if os.path.exists(path):
                os.remove(path)
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"[Desktop Entry]\nType=Application\nName=Prometheus\nExec={command}\nX-GNOME-Autostart-enabled=true\n")

    def foreground_window(self):
        """X11 only, through xprop when it is installed (EWMH _NET_ACTIVE_WINDOW). Wayland gives no such access."""
        import shutil
        import subprocess

        if os.environ.get("WAYLAND_DISPLAY") or not os.environ.get("DISPLAY") or not shutil.which("xprop"):
            return None
        try:
            root = subprocess.run(["xprop", "-root", "_NET_ACTIVE_WINDOW"], capture_output=True, text=True, timeout=0.5).stdout
            wid = root.strip().split()[-1]
            if not wid.startswith("0x") or wid == "0x0":
                return None
            out = subprocess.run(["xprop", "-id", wid, "WM_CLASS", "_NET_WM_NAME", "_NET_WM_PID"], capture_output=True, text=True, timeout=0.5).stdout
        except (OSError, subprocess.SubprocessError, IndexError):
            return None
        info = {"app": "", "title": "", "pid": ""}
        for line in out.splitlines():
            if line.startswith("WM_CLASS") and '"' in line:
                info["app"] = line.split('"')[-2]
            elif line.startswith("_NET_WM_NAME") and '"' in line:
                info["title"] = line.split("=", 1)[1].strip().strip('"')
            elif line.startswith("_NET_WM_PID") and "=" in line:
                info["pid"] = line.split("=", 1)[1].strip()
        return info if info["app"] or info["title"] else None

    def notes(self) -> list[str]:
        return ["Linux support is built but has not been tested on a desktop session. The tray needs a desktop with tray support; some (stock GNOME) hide it."]
