"""Install the exact prebuilt Windows wheels in a private embedded Python.
No system installation, registry changes, game paths, pip or external installer.
"""
from __future__ import annotations

import hashlib
import io
import secrets
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import time
from urllib.request import urlopen
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / ".runtime" / "py312"
READY = PYTHON / "ready-v1"
LIMIT = 48 * 1024**2
WHEEL = re.compile(r"https://files\.pythonhosted\.org/packages/[a-f0-9/]+/([A-Za-z0-9_.+-]+\.whl)#sha256=([a-f0-9]{64})")


def lock():
    entries = []
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = WHEEL.fullmatch(line.strip())
        if not match:
            raise ValueError("Invalid locked wheel URL in requirements.txt")
        filename, digest = match.groups()
        entries.append((filename, line.split("#")[0].strip(), digest))
    if not entries:
        raise ValueError("The package list is empty")
    return entries


def fetch(url, digest, cached):
    if cached.is_file() and cached.stat().st_size <= LIMIT:
        data = cached.read_bytes()
        if hashlib.sha256(data).hexdigest() == digest:
            return data
    for attempt in range(3):
        try:
            with urlopen(url, timeout=90) as stream:
                data = stream.read(LIMIT + 1)
            if len(data) > LIMIT or hashlib.sha256(data).hexdigest() != digest:
                raise OSError(f"Download of {cached.name} incomplete or SHA-256 mismatch ({len(data)} bytes)")
            cached.write_bytes(data)
            return data
        except OSError as exc:
            if attempt == 2:
                raise
            print(f"{exc}. Retrying...", flush=True)
            time.sleep(2 + attempt)


def unpack(data, dest):
    # This lock includes only flat wheels. Never run setup scripts.
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(item.file_size for item in archive.infolist()) > 160 * 1024**2:
            raise ValueError("Package exceeds the uncompressed size limit")
        for item in archive.infolist():
            name = PurePosixPath(item.filename)
            if (not name.parts or name.is_absolute() or ".." in name.parts or
                    "\\" in item.filename or ":" in item.filename or
                    name.parts[0].endswith(".data") or name.suffix == ".pth"):
                raise ValueError("Unsupported wheel layout")
            if item.is_dir():
                continue
            path = dest.joinpath(*name.parts)
            if not path.resolve().is_relative_to(dest):
                raise ValueError("Invalid destination")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as f:
                f.write(archive.read(item))


def prepare():
    if (sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32 or
            Path(sys.executable).resolve().parent != PYTHON or PYTHON.resolve() != PYTHON):
        raise RuntimeError("Run Start.cmd from a local Windows x64 folder.")
    entries = lock()
    cache = PYTHON / "downloads"
    cache.mkdir(exist_ok=True)
    if cache.resolve() != cache:
        raise ValueError("Invalid download directory.")
    for number, (name, url, checksum) in enumerate(entries, 1):
        print(f"[{number}/{len(entries)}] {name}", flush=True)
        fetch(url, checksum, cache / name)
    # Inherit the installation folder's permissions, including read access
    # when the folder is copied to another local Windows user account.
    dest = PYTHON / ("packages-" + secrets.token_hex(6))
    dest.mkdir()
    for name, url, checksum in entries:
        unpack(fetch(url, checksum, cache / name), dest)
    # Pin relative paths so that a prepared folder can also be moved offline.
    config = PYTHON / "python312._pth"
    new = PYTHON / (dest.name + ".tmp")
    new.write_text("python312.zip\n.\n" + dest.name + "\n", encoding="ascii")
    new.replace(config)
    check = ("import UnityPy, numpy, PIL.Image, lz4.block, reportlab.pdfgen.canvas; "
             "import astc_encoder, texture2ddecoder, etcpak; print('Local runtime OK')")
    subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", check],
                   check=True, cwd=PYTHON)
    READY.write_text(dest.name + "\n", encoding="ascii")
    for name, _, _ in entries:
        try:
            (cache / name).unlink(missing_ok=True)
        except OSError:
            pass


if __name__ == "__main__":
    try:
        prepare()
    except Exception as exc:
        print("Local setup failed:", exc, file=sys.stderr)
        raise SystemExit(1)

