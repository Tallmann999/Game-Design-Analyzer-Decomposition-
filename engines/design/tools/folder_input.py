"""Read-only inventory of one explicitly selected local game directory.

Never discover projects in the parent directory. There is no on-disk cache.
The inventory includes source names; source files are never opened here.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import stat
import struct
from functools import lru_cache

MAX_FILES = 120_000
_CODE_DIR = Path(__file__).absolute().parent
_TOOL_DIR = _CODE_DIR.parent
_IGNORED = {
    ".git", ".svn", ".hg", ".env", "node_modules", "__pycache__", "venv",
    "$recycle.bin", "system volume information", "desktop.ini", "thumbs.db",
    "__macosx", "deriveddatacache", "разборы", "планы зон",
}
_CLOUD = {
    "onedrive", "icloud", "iclouddrive", "icloud drive", "dropbox",
    "google drive", "googledrive", "яндекс.диск", "yandexdisk", "облако mail.ru",
}
_PRIVATE = {".pem", ".pfx", ".p12", ".keystore", ".jks", ".ppk"}
_CODE = frozenset((
    ".c .cc .cpp .cxx .h .hpp .m .mm .cs .csx .fs .vb .java .kt .kts .swift "
    ".go .rs .pas .gd .gdc .gdshader .lua .luau .py .pyc .pyo .pyw .rb .php "
    ".js .cjs .mjs .jsx .ts .tsx .dart .as .hx .sql .html .htm .css .scss "
    ".bat .cmd .ps1 .psm1 .vbs .sh .bash .zsh .gradle .pl .r .gml .rpy "
    ".glsl .shader .hlsl .frag .vert .compute .cginc .asm .smali .dex .class "
    ".exe .com .dll .dylib .so .pyd .sys .wasm .binobj .o .objcode .pdb"
).split())
_BAD_ATTRS = (
    0x00000002 | 0x00000004 | 0x00000400 | 0x00001000 |  # hidden/system/reparse/offline
    0x00040000 | 0x00080000 | 0x00100000 | 0x00400000    # recall/pinned/unpinned/recall
)
_PREFIX = b"game-folder-v1\0"


def _skip_name(name: str) -> bool:
    key = name.casefold()
    return (key.startswith((".", "onedrive - ", "dropbox (", "google drive ("))
            or key in _IGNORED or key in _CLOUD
            or key in {"id_rsa", "id_dsa", "id_ed25519", "id_ecdsa"}
            or os.path.splitext(key)[1] in _PRIVATE)


def _unsafe(info: os.stat_result) -> bool:
    return bool(stat.S_ISLNK(info.st_mode) or
                getattr(info, "st_file_attributes", 0) & _BAD_ATTRS)


def _root(directory: Path) -> Path:
    root = Path(os.path.abspath(os.fspath(directory)))
    if root in (_CODE_DIR, _TOOL_DIR) or _CODE_DIR in root.parents:
        raise ValueError("Выберите папку исходников, а не каталог инструмента.")
    if root == root.parent or (os.name == "nt" and root.drive.startswith("\\\\")):
        raise ValueError("Выберите конкретную локальную папку исходников.")
    # lstat inspects only the exact path component, without listing any siblings.
    # Reject linked ancestors as well as a junction passed as the root itself.
    for part in (*reversed(root.parents), root):
        if part == part.parent:
            continue
        info = part.lstat()
        if (_unsafe(info) or not stat.S_ISDIR(info.st_mode)
                or part.name.casefold() in _CLOUD
                or part.name.casefold().startswith("onedrive - ")):
            raise ValueError("Нужна обычная локальная папка без ссылок и облачных каталогов.")
    if _skip_name(root.name):
        raise ValueError("Служебная или скрытая папка не подходит для разбора.")
    return root


def _generated(names: set[str]) -> bool:
    # Check filenames only. A JSON asset with an incidental matching name
    # must not suppress a whole directory.
    return ({"summary.json", "objects.jsonl", "containers.json"} <= names or
            {"index.html", "design.html", "files.json", "issues.json"} <= names or
            {"экран и зоны.html", "visual.json", "координаты кнопок.csv"} <= names or
            {"разобрать игру.cmd", "tools"} <= names or
            {"atlas.py", "folder_input.py", "launch.py"} <= names)


def list_files(directory: Path) -> list[tuple[Path, str]]:
    """Return absolute paths and case-preserving, slash-separated relative names.

    An over-limit or changing folder raises an error instead of silently
    returning a partial inventory as a complete cache key.
    """
    root = _root(directory)
    device = root.lstat().st_dev
    results: list[tuple[Path, str]] = []
    stack = [root]
    visited = set()
    while stack:
        here = stack.pop()
        info = here.lstat()
        if _unsafe(info) or info.st_dev != device or not stat.S_ISDIR(info.st_mode):
            continue
        if info.st_ino:
            identity = (info.st_dev, info.st_ino)
            if identity in visited:
                continue
            visited.add(identity)
        if len(visited) > MAX_FILES:
            raise ValueError("В выбранной папке более 120 000 каталогов.")
        files, children, names = [], [], set()
        with os.scandir(here) as entries:
            for entry in entries:
                if _skip_name(entry.name):
                    continue
                path = here / entry.name
                if path in (_TOOL_DIR, _CODE_DIR) or not path.is_relative_to(root):
                    continue
                item = entry.stat(follow_symlinks=False)
                if _unsafe(item) or (item.st_dev and item.st_dev != device):
                    continue
                if stat.S_ISDIR(item.st_mode):
                    children.append(path)
                elif stat.S_ISREG(item.st_mode):
                    files.append(path)
                else:
                    continue
                names.add(entry.name.casefold())
                if len(files) > MAX_FILES or len(children) > MAX_FILES:
                    raise ValueError("В одном каталоге более 120 000 записей.")
        if _generated(names):
            continue
        if len(results) + len(files) > MAX_FILES:
            raise ValueError("В выбранной папке более 120 000 файлов. Выберите подпапку.")
        if len(stack) + len(children) > MAX_FILES:
            raise ValueError("В выбранной папке слишком много каталогов.")
        stack.extend(children)
        results.extend((path, path.relative_to(root).as_posix()) for path in files)
    results.sort(key=lambda pair: (pair[1].casefold(), pair[1]))
    return results


def _signature(info: os.stat_result) -> tuple[int, ...]:
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


@lru_cache(maxsize=MAX_FILES)
def _content(path: Path, sig: tuple[int, ...]) -> bytes:
    # File content never enters the cache. Only SHA-256 and metadata do.
    flags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) |
             getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        # Windows reports creation time as st_ctime on lstat, but some
        # Python builds put the change timestamp there for an open handle.
        if (not stat.S_ISREG(opened.st_mode) or _signature(opened)[:4] != sig[:4]
                or _unsafe(path.lstat())):
            raise OSError("Файл изменился после обхода папки.")
        value = hashlib.file_digest(stream, "sha256").digest()
        if (_signature(os.fstat(stream.fileno())) != _signature(opened)
                or _signature(path.lstat()) != sig):
            raise OSError("Файл изменился при чтении.")
    return value


def digest(directory: Path) -> str:
    """Hash the current inventory, including directory hierarchy but no absolute paths."""
    digestor = hashlib.sha256(_PREFIX)
    for path, relative in list_files(directory):
        info = path.lstat()
        if _unsafe(info) or not stat.S_ISREG(info.st_mode):
            raise OSError("Состав выбранной папки изменился.")
        name = relative.encode("utf-8", "surrogatepass")
        digestor.update(struct.pack(">I", len(name)))
        digestor.update(name)
        digestor.update(struct.pack(">Q", info.st_size))
        if path.suffix.casefold() in _CODE:
            digestor.update(b"C" + str(info.st_mtime_ns).encode("ascii") + b"\0")
        else:
            digestor.update(b"D" + _content(path, _signature(info)))
    return digestor.hexdigest()
