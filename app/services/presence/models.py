"""Presence's local voice models: the wake-word spotter and the voice-activity detector.

Downloaded only when the person turns the wake word on (about 18 MB), from the official sherpa-onnx releases on
github.com, through the same pinned downloader as speech recognition (`local_stt.download`: allowed hosts only,
size cap, SHA-256 checked before anything is kept). From the archive only the four files the spotter needs are
extracted, each checked against its own SHA-256; nothing else in the archive is written to disk.

* Keyword spotter: sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01 (Apache-2.0), int8.
* Voice activity: Silero VAD (MIT), as packaged by sherpa-onnx.
"""

from __future__ import annotations

import hashlib
import os
import tarfile
import threading
import urllib.request
from typing import Callable, Dict, Optional, Tuple

from .. import local_stt
from ..local_stt import Asset, SetupError

KWS_ARCHIVE = Asset(
    "kws-zipformer-gigaspeech-3.3M-2024-01-01",
    "Wake-word spotter (sherpa-onnx, Apache-2.0)",
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/kws-models/sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01.tar.bz2",
    "f170013b4716e41b62b9bfd809687c207cef798ef9bc6534d524e17af9b6561a",
    17,
    "Official release from github.com/k2-fsa/sherpa-onnx",
)
_ROOT = "sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01/"
#: local name -> (path inside the archive, SHA-256, largest acceptable size in bytes)
KWS_FILES: Dict[str, Tuple[str, str, int]] = {
    "encoder.int8.onnx": (_ROOT + "encoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx",
                          "1e721676515bcd42a186979733981213c66c80db680e1cc582dfedf3be76e678", 8_000_000),
    "decoder.int8.onnx": (_ROOT + "decoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx",
                          "e40ff43297abe815e8898494c17e71bba2152d9d40fa3eb803f75d0f7533329a", 1_000_000),
    "joiner.int8.onnx": (_ROOT + "joiner-epoch-12-avg-2-chunk-16-left-64.int8.onnx",
                         "eae9da0c7e1e6c6a3f4cc42d167899c388f6c6701b94cb96320e4f55df79624c", 1_000_000),
    "tokens.txt": (_ROOT + "tokens.txt", "fd2ded4050a55d2b1578870ba8697d02371980217806b7558bd0a5cc60f3ba53", 100_000),
}
VAD = Asset(
    "silero-vad",
    "Voice-activity detector (Silero VAD, MIT)",
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx",
    "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6",
    1,
    "Official release from github.com/k2-fsa/sherpa-onnx",
)


def folder(data_dir: str) -> str:
    return os.path.join(data_dir, "presence", "models")


def kws_dir(data_dir: str) -> str:
    return os.path.join(folder(data_dir), "kws")


def vad_path(data_dir: str) -> str:
    return os.path.join(folder(data_dir), "silero_vad.onnx")


def runtime_available() -> Tuple[bool, str]:
    """Whether the sherpa-onnx runtime can be imported here."""
    try:
        import sherpa_onnx  # noqa: F401
    except Exception as e:  # ImportError, or a native library that fails to load
        return False, f"The sherpa-onnx runtime is not available ({type(e).__name__})."
    return True, ""


def status(data_dir: str) -> Dict[str, object]:
    wake = all(os.path.isfile(os.path.join(kws_dir(data_dir), n)) for n in KWS_FILES)
    vad = os.path.isfile(vad_path(data_dir))
    rt, why = runtime_available()
    ready = wake and vad and rt
    if ready:
        text = "Ready: wake word and voice detection run on this computer."
    elif not rt:
        text = why
    else:
        text = "Not downloaded yet (about 18 MB, from the official sherpa-onnx releases)."
    return {"ready": ready, "wake": wake, "vad": vad, "runtime": rt, "text": text}


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def extract_kws(archive: str, dest_dir: str) -> None:
    """Extract only the spotter's four files, by exact name, each size-capped and checked by SHA-256."""
    os.makedirs(dest_dir, exist_ok=True)
    with tarfile.open(archive, "r:bz2") as tf:
        for local, (inner, sha, cap) in KWS_FILES.items():
            try:
                m = tf.getmember(inner)
            except KeyError:
                raise SetupError(f"the wake-word archive has no {inner}") from None
            if not m.isfile() or m.size > cap:
                raise SetupError(f"{inner}: not a regular file of the expected size")
            src = tf.extractfile(m)
            if src is None:
                raise SetupError(f"{inner}: could not be read")
            target = os.path.join(dest_dir, local)
            part = target + ".part"
            h = hashlib.sha256()
            with src, open(part, "wb") as out:
                for block in iter(lambda: src.read(1 << 20), b""):
                    h.update(block)
                    out.write(block)
            if h.hexdigest() != sha:
                os.remove(part)
                raise SetupError(f"{local}: does not match its published checksum, so it was deleted")
            os.replace(part, target)


def setup(data_dir: str, progress: Optional[Callable[[str, int, int], None]] = None,
          cancel: Optional[threading.Event] = None, opener: Callable = urllib.request.urlopen) -> Dict[str, object]:
    """Download and install whatever is missing. Raises SetupError (or local_stt.Cancelled)."""
    st = status(data_dir)
    if not st["wake"]:
        tmp = os.path.join(folder(data_dir), "download", "kws.tar.bz2")
        try:
            local_stt.download(KWS_ARCHIVE, tmp, (lambda g, t: progress("wake", g, t)) if progress else None,
                               cancel, opener)
            extract_kws(tmp, kws_dir(data_dir))
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
            try:
                os.rmdir(os.path.dirname(tmp))
            except OSError:
                pass
    if not st["vad"]:
        local_stt.download(VAD, vad_path(data_dir), (lambda g, t: progress("vad", g, t)) if progress else None,
                           cancel, opener)
    return status(data_dir)


def verify(data_dir: str) -> bool:
    """Re-check the installed files against their pinned SHA-256 (used by the CI check and diagnostics)."""
    try:
        ok = all(_sha256(os.path.join(kws_dir(data_dir), n)) == sha for n, (_i, sha, _c) in KWS_FILES.items())
        return ok and _sha256(vad_path(data_dir)) == VAD.sha256
    except OSError:
        return False
