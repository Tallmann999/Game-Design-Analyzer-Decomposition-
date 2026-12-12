"""Локальная библиотека PNG для технического разбора APK/ZIP/Unity.

Файлы из архива никогда не определяют путь записи. В галерею попадает первый
кадр каждого доступного растрового изображения. Превью старого отчёта служат
только резервным источником и имеют явную пометку previewOnly.
"""
from __future__ import annotations

import io
import json
import ntpath
import re
import shutil
import sys
import tempfile
import warnings
import zipfile
from collections import Counter
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
for folder in (TOOLS, TOOLS / "deps"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
from PIL import Image

MiB = 1024**2
MAX_COUNT = 100_000
MAX_INPUT = 8192*MiB
MAX_OUTPUT = 12288*MiB
MAX_PIXELS = 4096*8192
MAX_SIDECAR = 256*MiB
MAX_FILE = 96*MiB
FOLDERS = {"Texture2D":"Текстуры", "Sprite":"Спрайты", "Cubemap":"Кубические карты",
           "Image":"Картинки"}
FORMATS = ("PNG","JPEG","WEBP","GIF","BMP","ICO","TIFF","TGA","DDS","JPEG2000","AVIF","PCX")
EXTS = {".png",".jpg",".jpe",".jpeg",".jfif",".webp",".gif",".bmp",".ico",".tif",".tiff",
        ".tga",".dds",".jp2",".avif",".pcx"}
ARCHIVES = {".zip",".apk",".aab",".ipa",".obb",".xapk",".apks"}
SENSITIVE = re.compile(r"password|credentials?|keystore|secret|\.(?:dll|so|dex|exe|js|bat|cmd|ps1|py|vbs|jar|sh|class)$",re.I)


class Exhausted(RuntimeError):
    """Лимит всего запуска, в отличие от ошибки одного объекта."""


def clean(value, limit=1024):
    return str(value or "").encode("utf-8","replace").decode().replace("\x00","")[:limit]


def dimensions(w,h):
    if not (0 < w <= 16384 and 0 < h <= 16384 and w*h <= MAX_PIXELS):
        raise ValueError(f"Недоступный размер {w} × {h}, максимум 32 Мп")


def inside(parent, name):
    target = parent / name
    if not target.resolve().is_relative_to(parent.resolve()):
        raise ValueError("Путь выходит за пределы каталога")
    return target


def atomic(path, data):
    # Замена после завершённой записи, в том числе при повторном запуске.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.close()
            temp.replace(path)
        finally:
            f.close()
            temp.unlink(missing_ok=True)


def dump(path, value):
    atomic(path,json.dumps(value,ensure_ascii=False,separators=(",",":")).encode("utf-8","replace"))


class Catalog:
    def __init__(self, out, context):
        self.out, self.context = Path(out).resolve(),context
        self.root = inside(self.out, "Ресурсы")
        self.root.mkdir(exist_ok=True,parents=True)
        self.dirs = {}
        self.rows = {}
        self.omitted, self.log = Counter(), []
        self.remaining = min(MAX_OUTPUT, max(0,shutil.disk_usage(self.root).free-256*MiB))
        self.input, self.entries = 0,0
        self.sidecars = {}
        self.sidecar_size = 0

    def issue(self, key, source, error):
        self.omitted[key] += 1
        if len(self.log)<3000:
            self.log.append(dict(type=key, source=clean(source,360), error=clean(error,280) or type(error).__name__))

    def write(self, folder, uid, im):
        if folder not in self.dirs:
            target = inside(self.root,folder)
            target.mkdir(exist_ok=True)
            self.dirs[folder] = target
        data = io.BytesIO()
        im.save(data, format="PNG", compress_level=1)
        length = data.tell()
        if length>self.remaining:
            raise Exhausted("Лимит PNG или недостаточно места, оставляем 256 МиБ свободными")
        self.remaining -= length
        atomic(self.dirs[folder] / (uid+".png"), data.getbuffer())
        return folder+"/"+uid+".png"

    def save(self, im, uid, kind, name, path="", **extra):
        if uid in self.rows:
            raise ValueError(f"Повтор ID {uid}")
        if not re.fullmatch(r"(?:img|[0-9]+)_-?[0-9]+(?:_[0-9]+)?",uid):
            raise ValueError("Некорректный идентификатор")
        if len(self.rows)>=MAX_COUNT:
            raise Exhausted("Достигнут лимит 100 000 изображений")
        dimensions(*im.size)
        if im.mode not in ("RGBA","RGB","LA","L","P","1","I;16"):
            im = im.convert("RGBA")
        # Не переносим произвольные EXIF, ICC и текстовые блоки из архива.
        if "transparency" in im.info:
            im = im.convert("RGBA")
        im.info.clear()
        row = dict(id=uid,type=kind,name=clean(name,300) or uid,path=clean(path),
                   w=im.width,h=im.height,thumb="",**extra)
        row["file"] = self.write(FOLDERS[kind],uid,im)
        self.rows[uid] = row
        if max(im.size)>280:
            preview = im.copy()
            preview.thumbnail((224,224),Image.Resampling.LANCZOS)
            row["thumb"] = self.write("Миниатюры",uid,preview)
        return row

    def raster(self, data, uid, name, **extra):
        with Image.open(io.BytesIO(data),formats=FORMATS) as im:
            dimensions(*im.size)
            im.load()
            if getattr(im,"is_animated",False):
                extra["firstFrame"] = True
            return self.save(im,uid,"Image",ntpath.basename(name),name,format=im.format,**extra)

    def archive(self,z,prefix="",depth=0):
        for info in z.infolist():
            if info.is_dir():
                continue
            self.entries += 1
            if self.entries>120_000 or self.input>=MAX_INPUT:
                self.issue("Архив",prefix,"Превышен лимит записей или чтения")
                return
            uid = f"img_{self.entries}"
            name, size = prefix + info.filename, info.file_size
            suffix = Path(info.filename).suffix.lower()
            if SENSITIVE.search(info.filename):
                continue
            if info.flag_bits&1:
                if suffix in EXTS|ARCHIVES:
                    self.issue("Архив",name,"Зашифрованная запись")
                continue
            try:
                sidecar = suffix==".ress"
                if not size:
                    if suffix in EXTS:
                        self.issue("Файл",name,"Пустое изображение")
                    continue
                if suffix not in EXTS|ARCHIVES and not sidecar and size>MAX_FILE:
                    continue
                with z.open(info) as inp:
                    head = inp.read(16)
                    nested = suffix in ARCHIVES and head.startswith(b"PK\x03\x04")
                    if nested and depth>=2:
                        self.issue("Архив",name,"Максимум два вложенных архива")
                        continue
                    if not (sidecar or nested or suffix in EXTS or is_image(head)):
                        continue
                    limit = 512*MiB if nested else MAX_SIDECAR-self.sidecar_size if sidecar else MAX_FILE
                    if size>limit or size+self.input>MAX_INPUT:
                        self.issue("Архив",name,"Превышен лимит чтения")
                        continue
                    self.input += size
                    data = head + inp.read(size-len(head)+1)
                if len(data)!=size:
                    raise ValueError("Размер записи не совпал")
                if nested:
                    with zipfile.ZipFile(io.BytesIO(data)) as inner:
                        self.archive(inner,name+"!/",depth+1)
                elif sidecar:
                    key=ntpath.basename(info.filename).lower()
                    self.sidecar_size += size
                    self.sidecars[key] = data if key not in self.sidecars else None
                else:
                    self.raster(data, uid, name)
            except Exhausted:
                raise
            except Exception as exc:
                self.issue("Файл",name,exc)

    def source(self,source):
        if source.is_dir():
            from folder_input import list_files
            class Entry:
                flag_bits=0
                def __init__(self,path,name):
                    self.path=path
                    self.filename=name
                    self.file_size=path.stat().st_size
                def is_dir(self):return False
            class Directory:
                def infolist(self):return (Entry(p,n) for p,n in list_files(source))
                def open(self,entry):
                    if not entry.path.resolve().is_relative_to(source.resolve()):
                        raise ValueError("Недопустимый путь")
                    return entry.path.open("rb")
            self.archive(Directory())
            return
        if zipfile.is_zipfile(source):
            with zipfile.ZipFile(source) as z:
                self.archive(z)
            return
        with source.open("rb") as f:
            head = f.read(16)
            if source.suffix.lower() in EXTS or is_image(head):
                if source.stat().st_size>MAX_FILE:
                    raise ValueError("Отдельное изображение больше 96 МиБ")
                self.raster(head+f.read(MAX_FILE),"img_1",source.name)
            elif source.suffix.lower() in ARCHIVES:
                self.issue("Архив",source.name,"Отсутствует доступная структура ZIP")

    def fallback(self):
        # Маленькие картинки из предыдущего отчёта не выдаём за исходники.
        previews = inside(self.out,"preview")
        if previews.is_dir():
            for p in previews.glob("*.png"):
                if not re.fullmatch(r"file_\d+",p.stem):
                    continue
                uid = f"img_{int(p.stem[5:])}"
                if uid in self.rows or p.is_symlink() or p.stat().st_size>MiB:
                    continue
                try:
                    self.raster(p.read_bytes(),uid,p.name,previewOnly=True)
                except Exhausted:
                    raise
                except Exception as exc:
                    self.issue("Миниатюры",p.name,exc)
        index, package = inside(self.out,"sprites.json"),inside(self.out,"sprites.zip")
        if not (index.is_file() and package.is_file()) or index.stat().st_size>48*MiB:
            return
        rows = json.loads(index.read_text(encoding="utf-8"))
        with zipfile.ZipFile(package) as z:
            for name,atlas,i,j,fn,w,h in rows[:MAX_COUNT]:
                uid=f"{i}_{j}"
                if uid in self.rows:
                    continue
                try:
                    if fn!=uid+".png" or z.getinfo(fn).file_size>MiB:
                        raise ValueError("Некорректное превью")
                    with Image.open(io.BytesIO(z.read(fn)),formats=("PNG",)) as im:
                        dimensions(*im.size)
                        self.save(im,uid,"Sprite",name,atlas=clean(atlas,300),previewOnly=True,sourceW=int(w),sourceH=int(h))
                except Exhausted:
                    raise
                except Exception as exc:
                    self.issue("Миниатюры",uid,exc)


def is_image(head):
    return (head.startswith((b"\x89PNG\r\n",b"\xff\xd8\xff",b"GIF87a",b"GIF89a",b"DDS ",b"II*\0",b"MM\0*"))
            or head[:4]==b"RIFF" and head[8:12]==b"WEBP"
            or head[4:12] in (b"ftypavif",b"ftypavis"))


def build(out: Path, context: dict):
    catalog = Catalog(out, context)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=Warning, module="UnityPy")
        warnings.simplefilter("error",Image.DecompressionBombWarning)
        for step in ("Файлы","Unity","Миниатюры"):
            try:
                if step=="Файлы":
                    catalog.source(Path(context["source"]))
                elif step=="Unity":
                    containers = inside(catalog.out,"containers.json")
                    if containers.is_file() and containers.stat().st_size<96*MiB:
                        meta = json.loads(containers.read_text(encoding="utf-8"))
                        if meta:
                            import artwork_unity
                            artwork_unity.extract(catalog,meta)
                else:
                    catalog.fallback()
            except Exhausted as exc:
                catalog.issue("Лимит",step,exc)
                break
            except Exception as exc:
                catalog.issue(step,"Обработка",exc)
    rows = list(catalog.rows.values())
    dump(catalog.root / "images.json",rows)
    dump(catalog.root / "images_issues.json",catalog.log)
    issues = context.setdefault("issues",[])
    if catalog.omitted:
        issues.append(f"Графика. Замечаний {sum(catalog.omitted.values())}. Подробности в Ресурсы/images_issues.json.")
    fallback = sum(bool(r.get("previewOnly")) for r in rows)
    if fallback:
        issues.append(f"Для {fallback} изображений доступны только миниатюры. Пометка previewOnly в images.json.")
    return rows
