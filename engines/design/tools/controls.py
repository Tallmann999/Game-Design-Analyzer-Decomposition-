"""Read Unity UI authoring data and build a local preview catalogue.

Only serialized object trees are inspected. No Unity assemblies, scripts or
prefab logic are executed. This module does not need a browser or a GPU.
"""
from __future__ import annotations

import collections
import gc
import json
import re
import sys
import warnings
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
for _p in (TOOLS, TOOLS / "deps"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

MB = 1024 * 1024
MAX_BUNDLES = 3000
MAX_INPUT = 3 * 1024 * MB
MAX_PANELS = 2000
MAX_NODES = 8000
MAX_OBJECTS = 160000
MAX_REFS = 400
SAFE_ID = re.compile(r"\d{1,9}_-?\d{1,20}\Z")
UI_FILE = re.compile(r"(?:^|[/._ -])(ui|gui|hud|ugui|interface|menus?|canvas|windows?|screens?|controls?|popups?|dialogs?)(?:[/._ -]|$)", re.I)
UI_NAME = re.compile(r"hud|(?:^ui[A-Z_])|(?:canvas|panel|menu|screen|window|dialog|popup|button|joystick|toggle|view|inventory|interface|widget)", re.I)
HUD_NAME = re.compile(r"^(?:ui)?(?:main|game|player|mobile|battle|combat|ingame|gameplay)?(?:hud|controls?|interface|joystick|actionbar|touchcontrols?)(?:root|view|panel|canvas|screen)?$", re.I)
SCREEN_NAME = re.compile(r"^(?:ui)?(?:mainmenu|ingame|gameplay|home|inventory|shop|settings|lobby|battle|crafting|worldmap|equipment|pause|login|loading|character|store|start|game|main)(?:screen|window|view|dialog|canvas|hud|menu)?$|(?:screen|dialog|canvas|menu|window)$", re.I)
IGNORE_DECOR = re.compile(r"(?:icon|label|text|caption|highlight|shadow|glow|background|graphic|image|sprite|bg|border|fx|mask|pressed|inactive|disabled|hint|overlay|arrow|handle|frame|tooltip|container|holder|template|group|layout)\d*$", re.I)
CONTROL_WORD = re.compile(r"(?:^|\b)(?:button|btn|toggle|joystick|stick|slider|scrollbar|dropdown|inputfield|dpad|touchpad|switch|прицел|кнопка|джойстик|ползунок)(?:\b|\d)|^(?:btn|button|joystick|toggle|slider)\w+|(?:button|btn|toggle|joystick|slider)\d*$", re.I)
ACTION_WORD = re.compile(r"^(?:close|back|cancel|accept|confirm|continue|interact|fire|attack|jump|action|dodge|sprint|roll|reload|pickup|move|submit|закрыть|назад|отмена|прыжок|атака)$", re.I)


def short(value):
    return str(value or "")[:180].strip()


def compact(value):
    return re.sub(r"[\W_]", "", value).lower()


def priority(name, path=""):
    key = compact(name)
    if HUD_NAME.search(key):
        return 0
    if SCREEN_NAME.search(key):
        return 1
    if "hud" in key or "joystick" in key or "controls" in key:
        return 2
    if UI_FILE.search(path) or UI_NAME.search(name):
        return 3
    return 4


def infer(name):
    key = compact(name)
    if IGNORE_DECOR.search(key):
        return None
    words = re.sub(r"(?<=[a-zа-я])(?=[A-ZА-Я])|[_./\s-]+", " ", name).lower()
    if CONTROL_WORD.search(words) or ACTION_WORD.fullmatch(key):
        return {"method": "По имени объекта • предположение", "confidence": "name"}


def component(t, script):
    """Use explicit component signatures first. A raycast target alone is not a button."""
    key = compact(script)
    field = ""
    if "m_OnClick" in t:
        field = "m_OnClick"
    elif "m_Interactable" in t and ("m_Navigation" in t or "m_TargetGraphic" in t):
        field = "Selectable"
    elif "m_OnValueChanged" in t and any(k in t for k in ("m_HandleRect", "m_FillRect", "m_IsOn", "m_Options", "m_TextComponent")):
        field = "m_OnValueChanged"
    elif any(k in t for k in ("m_OnEndEdit", "m_OnSubmit", "m_OnPointerClick")):
        field = next(k for k in ("m_OnEndEdit", "m_OnSubmit", "m_OnPointerClick") if k in t)
    elif re.fullmatch(r"(?:button|toggle|slider|scrollbar|dropdown|inputfield|tmpinputfield|tmpdropdown|joystick)", key):
        field = script
    if field:
        return {"method": "Компонент Unity • " + field, "confidence": "component"}


def pointer(t):
    return int(t.get("m_PathID", 0) or 0) if isinstance(t, dict) else 0


def local(t):
    return pointer(t) if isinstance(t, dict) and not t.get("m_FileID", 0) else 0


def paths(out, issues):
    """Rank containers using only the already written object index."""
    ranks = {}
    prefabs = collections.defaultdict(dict)
    skipped = 0
    with (out / "objects.jsonl").open(encoding="utf-8-sig", errors="replace") as stream:
        for i, line in enumerate(stream):
            if i >= 2500000:
                issues.append("UI • достигнут предел в 2 500 000 записей индекса.")
                break
            if len(line) > 65536 or '"GameObject"' not in line[:40]:
                continue
            try:
                entry = json.loads(line)
                if entry[0] != "GameObject":
                    continue
                name, path = short(entry[1]), str(entry[2] or "")[:2048].replace("\\", "/")
                index, pid = int(entry[3]), int(entry[4])
                if index < 0 or not pid or not SAFE_ID.fullmatch(f"{index}_{pid}"):
                    continue
                prefab = path.lower().endswith(".prefab")
                if not prefab and index in ranks and ranks[index] <= 1:
                    continue
                if not prefab and not UI_NAME.search(name):
                    continue
                score = priority(name, path)
                ranks[index] = min(ranks.get(index, 9), score)
                if prefab and len(prefabs[index]) < 10000:
                    prefabs[index][pid] = name, path
            except (ValueError, KeyError, TypeError, IndexError):
                skipped += 1
    if skipped:
        issues.append(f"UI • повреждённые записи индекса — {skipped}.")
    return ranks, prefabs


class Artwork:
    def __init__(self, images, containers):
        self.by_id = {}
        self.by_path_id = {}
        self.by_file = {}
        for i, entry in enumerate(containers):
            if isinstance(entry, list) and entry:
                key = str(entry[0]).replace("\\", "/").rsplit("/", 1)[-1].lower()
                self.by_file[key] = i if key not in self.by_file else None
        for row in images:
            if not isinstance(row, dict) or row.get("type") not in {"Sprite", "Texture2D"}:
                continue
            sid = str(row.get("id", ""))
            if not SAFE_ID.fullmatch(sid) or not row.get("file"):
                continue
            self.by_id[sid] = row
            pid = int(sid.split("_", 1)[1])
            self.by_path_id[pid] = sid if pid not in self.by_path_id else None

    def resolver(self, index, af):
        destinations = [index]
        for ext in getattr(af, "externals", ()):
            key = str(ext.path).replace("\\", "/").rsplit("/", 1)[-1].lower()
            destinations.append(self.by_file.get(key))

        def resolve(pt):
            pid = pointer(pt)
            if not pid:
                return None
            fid = int(pt.get("m_FileID", 0))
            if not 0 <= fid < len(destinations):
                return None
            if destinations[fid] is not None:
                sid = f"{destinations[fid]}_{pid}"
                return sid if sid in self.by_id else None
            # A large, globally unique Unity path ID can bridge a CAB stored under
            # an opaque bundle filename. Never guess a short or ambiguous ID.
            if abs(pid) > 2**31:
                return self.by_path_id.get(pid)
        return resolve


def references(value, resolve):
    stack = [value]
    for _ in range(512):
        if not stack:
            break
        v = stack.pop()
        if isinstance(v, dict):
            if "m_PathID" in v:
                ref = resolve(v)
                if ref:
                    yield ref
            else:
                stack.extend(list(v.values())[:48])
        elif isinstance(v, (list, tuple)):
            stack.extend(v[:128])


def new_node():
    return dict(name="", active=True, graphics=[], links={}, control=None, blocked=False,
                alpha=1, canvas=False, clip=False, scaler=None, rect=False, transform={})

def scan_file(index, af, prefabs, artwork, counters):
    if len(af.objects) > MAX_OBJECTS:
        counters["слишком много объектов в файле"] += 1
        return
    if not any(o.type.name == "RectTransform" for o in af.objects.values()):
        return
    resolve = artwork.resolver(index, af)
    nodes = collections.defaultdict(new_node)
    transforms, scripts = {}, {}
    classes = ("RectTransform", "Transform", "GameObject", "MonoBehaviour", "Canvas",
               "CanvasGroup", "SpriteRenderer", "MonoScript")
    for obj in af.objects.values():
        if obj.type.name == "MonoScript":
            try:
                scripts[obj.path_id] = short(obj.read_typetree().get("m_ClassName"))
            except Exception:
                pass
    for obj in af.objects.values():
        kind = obj.type.name
        if kind not in classes or kind == "MonoScript":
            continue
        if getattr(obj, "byte_size", 0) > 4 * MB:
            counters["крупные компоненты"] += 1
            continue
        try:
            t = obj.read_typetree()
            if kind == "GameObject":
                n = nodes[obj.path_id]
                n.update(name=short(t.get("m_Name")), active=bool(t.get("m_IsActive", 1)))
                continue
            gid = local(t.get("m_GameObject"))
            if not gid:
                continue
            n = nodes[gid]
            if kind in ("RectTransform", "Transform"):
                n.update(transform=t, rect=(kind == "RectTransform"))
                transforms[obj.path_id] = gid
                continue
            if kind == "Canvas":
                n["canvas"] = True
                continue
            if kind == "CanvasGroup":
                n["alpha"] = t.get("m_Alpha", 1)
                n["blocked"] |= not t.get("m_Interactable", True) or not t.get("m_BlocksRaycasts", True)
                continue
            script = scripts.get(local(t.get("m_Script")), "")
            enabled = bool(t.get("m_Enabled", 1))
            control = component(t, script)
            if control:
                if enabled and t.get("m_Interactable", True):
                    n["control"] = control
                else:
                    n["blocked"] = True
            if enabled and "m_ReferenceResolution" in t:
                n["scaler"] = {k: t[k] for k in ("m_ReferenceResolution", "m_MatchWidthOrHeight",
                                      "m_UiScaleMode", "m_ScreenMatchMode") if k in t}
            if enabled and (script in ("Mask", "RectMask2D") or "m_ShowMaskGraphic" in t or
                            ("m_Softness" in t and "m_Padding" in t)):
                n["clip"] = True
            if kind == "SpriteRenderer" and not n["rect"]:
                continue
            for field, value in t.items():
                if field in {"m_GameObject","m_Script","m_Material"} or not isinstance(value, (dict, list, tuple)):
                    continue
                if len(n["links"]) >= MAX_REFS:
                    break
                for ref in references(value, resolve):
                    n["links"][ref] = field
                    if enabled and field in ("m_Sprite", "m_Texture", "_sprite", "_texture") and len(n["graphics"]) < 8:
                        tint = t.get("m_Color")
                        color = [tint.get(ch, 1) for ch in "rgba"] if isinstance(tint, dict) else [1]*4
                        n["graphics"].append((ref, color, bool(t.get("m_PreserveAspect"))))
        except Exception:
            counters["непрочитанные компоненты"] += 1
    roots = []
    for gid, node in nodes.items():
        t = node["transform"]
        if not t:
            continue
        parent = transforms.get(local(t.get("m_Father")))
        if parent is not None and not (node["canvas"] and not nodes[parent]["rect"]):
            continue
        name, path = prefabs.get(gid, (node["name"], ""))
        if node["rect"] or node["canvas"] or (gid in prefabs and priority(name, path) <= 3):
            roots.append((priority(name, path), name, path, gid))
    for rank, name, path, gid in sorted(roots):
        queue, seen, queued, tree = [(gid, -1)], set(), {gid}, []
        while queue and len(tree) < MAX_NODES:
            key, parent = queue.pop()
            if key is None or key in seen or key not in nodes:
                continue
            seen.add(key)
            obj = nodes[key]
            if not obj["control"]:
                obj["control"] = infer(obj["name"])
            offset = len(tree)
            tree.append((parent, obj))
            children = obj["transform"].get("m_Children") or []
            pending = []
            for child in children[:MAX_NODES]:
                key = transforms.get(local(child))
                if key is not None and key not in queued:
                    queued.add(key)
                    pending.append((key, offset))
                if len(queued)>MAX_NODES:
                    break
            queue.extend(reversed(pending))
        if queue:
            counters["обрезанные иерархии"] += 1
        if not tree or not any(n["rect"] for _, n in tree):
            continue
        if not path and rank > 3 and not any(n["canvas"] or n["graphics"] or n["control"] for _,n in tree):
            continue
        yield f"{index}_{gid}", name or f"UI {index}_{gid}", path, tree


def load_json(path, default, limit):
    if not path.is_file():
        return default
    if path.stat().st_size > limit * MB:
        raise ValueError(f"{path.name} превышает лимит {limit} МиБ")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_result(root, rows):
    destination = root / "ui.json"
    if destination.resolve() != destination:
        raise ValueError("Недопустимый путь к ui.json")
    destination.write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return rows


def build(out: Path, context: dict) -> list:
    """Return UI entries, including local coordinates in the actual preview PNG."""
    out = Path(out).resolve()
    root = (out / "Ресурсы").resolve()
    if root.parent != out:
        raise ValueError("Недопустимая папка ресурсов")
    root.mkdir(exist_ok=True)
    issues = context.setdefault("issues", [])
    results, counters = [], collections.Counter()
    try:
        containers = load_json(out / "containers.json", [], 64)
        if not containers or not (out / "objects.jsonl").is_file() or not (out / "raw").is_dir():
            return write_result(root, [])
        summary = load_json(out / "summary.json", {}, 4)
        counts = summary.get("types", {})
        if counts and not counts.get("RectTransform") and not counts.get("Canvas"):
            return write_result(root, [])
        targets, prefabs = paths(out, issues)
        for i, row in enumerate(containers):
            if isinstance(row, list) and row and str(row[0]).lower().endswith((".assets", ".unity")):
                targets.setdefault(i, 5)
        if not targets:
            return write_result(root, [])
        import UnityPy
        from controls_layout import Renderer
        artwork = Artwork(load_json(root / "images.json", [], 128), containers)
        renderer = Renderer(root, artwork.by_id, context, counters)
        raw = (out / "raw").resolve()
        if raw.parent != out:
            raise ValueError("Недопустимая папка raw")
        old_version = UnityPy.config.FALLBACK_UNITY_VERSION
        version = summary.get("engine")
        if isinstance(version, str) and re.fullmatch(r"[0-9.]{3,18}[abfpc]\d{1,4}", version):
            UnityPy.config.FALLBACK_UNITY_VERSION = version
        try:
            used, existing = 0, set()
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", category=UserWarning, module="UnityPy")
                for step, i in enumerate(sorted(targets, key=lambda x: (targets[x], x))):
                    if step >= MAX_BUNDLES or len(results) >= MAX_PANELS or renderer.full():
                        counters["контейнеры сверх лимита"] += len(targets) - step
                        break
                    if step % 32 == 0:
                        gc.collect()
                    try:
                        filename = containers[i][1]
                        if not isinstance(filename,str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,140}", filename):
                            raise ValueError("raw")
                        src = (raw / filename).resolve()
                        if src.parent != raw or not src.is_file():
                            raise ValueError("raw")
                        size = src.stat().st_size
                        if size > 256 * MB or used + size > MAX_INPUT:
                            counters["лимит объёма Unity"] += 1
                            continue
                        used += size
                        env = UnityPy.load(src.read_bytes(), path=str(out / "empty"))
                        env.find_file = lambda *a, **kw: None
                        for af in env.assets:
                            for sid, name, path, nodes in scan_file(i, af, prefabs[i], artwork, counters):
                                if len(results) >= MAX_PANELS or renderer.full():
                                    counters["лимит макетов"] += 1
                                    break
                                if sid in existing or not SAFE_ID.fullmatch(sid):
                                    counters["неоднозначные ID макетов"] += 1
                                    continue
                                try:
                                    row = renderer.make(sid, name, path, nodes, priority(name, path))
                                    if row:
                                        results.append(row)
                                        existing.add(sid)
                                except Exception as exc:
                                    counters["макеты " + type(exc).__name__] += 1
                        del env
                    except Exception as exc:
                        counters["контейнеры " + type(exc).__name__] += 1
        finally:
            UnityPy.config.FALLBACK_UNITY_VERSION = old_version
    except Exception as exc:
        issues.append(f"UI • неполный разбор ({type(exc).__name__}).")
    if counters:
        issues.append("UI • " + ", ".join(f"{key} — {n}" for key,n in counters.most_common(8)))
    def order(row):
        mode = {"Макет": 0, "Детали": 1, "Схема": 2}.get(row["mode"], 3)
        rank = priority(row["name"], row["path"])
        return (0 if row["scope"] == "screen" else 1, mode, rank, -min(len(row["controls"]),30), -row["layers"], row["name"].lower())
    return write_result(root, sorted(results, key=order))
