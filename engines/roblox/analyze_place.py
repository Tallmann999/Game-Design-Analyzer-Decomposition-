"""Read a saved Roblox XML place and report its editable scene metadata."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import hashlib
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET


PARTS = {
    "Part", "MeshPart", "PartOperation", "UnionOperation", "NegateOperation",
    "WedgePart", "CornerWedgePart", "TrussPart", "SpawnLocation", "Seat",
    "VehicleSeat", "SkateboardPlatform", "FlagStand",
}
SCRIPTS = {"Script", "LocalScript", "ModuleScript"}
EVENTS = {"RemoteEvent", "UnreliableRemoteEvent", "RemoteFunction", "BindableEvent", "BindableFunction"}
EFFECTS = {"ParticleEmitter", "Beam", "Trail", "Smoke", "Fire", "Sparkles", "Explosion", "Highlight"}
LIGHTS = {"PointLight", "SpotLight", "SurfaceLight"}
POST = {"Sky", "Atmosphere", "BloomEffect", "BlurEffect", "ColorCorrectionEffect",
        "ColorGradingEffect", "DepthOfFieldEffect", "SunRaysEffect"}
TEXTURES = {"Decal", "Texture", "SurfaceAppearance", "MaterialVariant", "SpecialMesh"}
IMAGE_FIELDS = {
    "Image", "ImageContent", "Texture", "TextureContent", "TextureID", "TextureId",
    "ColorMap", "ColorMapContent", "NormalMap", "NormalMapContent",
    "RoughnessMap", "RoughnessMapContent", "MetalnessMap", "MetalnessMapContent",
    "EmissiveMask", "EmissiveMaskContent", "ShirtTemplate", "PantsTemplate",
    "Graphic", "CursorIcon", "MoonTextureId", "SunTextureId",
    *("Skybox" + face for face in ("Bk", "Dn", "Ft", "Lf", "Rt", "Up")),
}
GEOMETRY = PARTS | {"Model", "Terrain", "Bone", "Motor6D", "Attachment", "WrapLayer", "WrapTarget"}
LIGHT_PROPS = {
    "Ambient", "OutdoorAmbient", "Brightness", "ClockTime", "TimeOfDay", "ExposureCompensation",
    "FogColor", "FogStart", "FogEnd", "GlobalShadows", "ShadowSoftness", "GeographicLatitude",
    "LightingStyle", "PrioritizeLightingQuality", "Technology", "EnvironmentDiffuseScale",
    "EnvironmentSpecularScale", "ColorShift_Top", "ColorShift_Bottom",
}
POST_PROPS = {"Enabled", "Intensity", "Size", "Threshold", "TintColor", "Contrast", "Brightness",
              "Saturation", "Spread", "Color", "Decay", "Density", "Offset", "Glare", "Haze",
              "FocusDistance", "InFocusRadius", "NearIntensity", "FarIntensity", "TonemapperPreset",
              "StarCount", "SunAngularSize", "MoonAngularSize", "CelestialBodiesShown", "SkyboxOrientation"}
PALETTE = ("Color", "Color3uint8", "Color3")


@dataclass
class Item:
    kind: str
    name: str
    props: dict = field(default_factory=dict)
    image_fields: Counter = field(default_factory=Counter)
    image_slots: dict = field(default_factory=dict)
    branch: dict | None = None


def value(element):
    """Decode only scalar and numeric composite values used by the report."""
    if element.tag == "bool":
        return (element.text or "").lower() == "true"
    if element.tag == "Color3uint8":
        packed = int(element.text or "0")
        return [(packed >> shift) & 255 for shift in (16, 8, 0)]
    if element.tag in {"int", "int64", "token"}:
        return int(element.text or "0")
    if element.tag in {"float", "double"}:
        scalar = float(element.text or "0")
        return scalar if math.isfinite(scalar) else None
    if element.tag in {"Color3", "Vector3", "CoordinateFrame"}:
        return {part.tag: number for part in element
                if math.isfinite(number := float(part.text or "0"))}
    return element.text or ""


def y_bounds(item):
    dims = xyz_bounds(item)
    return [dims[0][1],dims[1][1]] if dims else None


def xyz_bounds(item):
    frame = item.props.get("CFrame", {})
    size = item.props.get("size", item.props.get("Size", {}))
    if not isinstance(frame,dict) or not isinstance(size,dict) or not all(axis in frame and axis in size for axis in "XYZ"):
        return None
    reach = [
        sum(abs(frame.get(f"R{i}{j}",int(i==j))) * size[b] for j,b in enumerate("XYZ"))/2
        for i in range(3)
    ]
    return [[frame[a]-p for a,p in zip("XYZ",reach)], [frame[a]+p for a,p in zip("XYZ",reach)]]


def color(item):
    for key in PALETTE:
        rgb = item.props.get(key)
        if isinstance(rgb, list):
            return tuple(rgb)
        if isinstance(rgb, dict) and all(ch in rgb for ch in "RGB"):
            return tuple(round(255 * rgb[ch]) for ch in "RGB")
    return None


def scope_stats():
    return {
        "classes": Counter(), "materials": Counter(), "palette": Counter(),
        "effects_enabled": Counter(), "attachment_refs": Counter(), "image_fields": Counter(),
        "image_slots": Counter(),
    }


def image_kind(prop):
    child = next(iter(prop), None)
    if child is not None and child.tag == "null":
        return "empty"
    payload = ((child if child is not None else prop).text or "").strip().lower()
    if not payload:
        return "empty"
    if payload.startswith("rbxasset://"):
        return "local_uri"
    if payload.startswith(("rbxassetid://", "rbxthumb://", "https://", "http://")):
        return "remote_uri"
    return "other"


def inspect(source):
    with source.open("rb") as stream:
        return inspect_xml(stream, source)


def inspect_xml(stream, source, digest=None):
    report = {
        "schema_version": 1, "input": source.name, "bytes": source.stat().st_size,
        "services": defaultdict(scope_stats), "workspace_groups": defaultdict(Counter),
        "lighting": {}, "post": [], "workspace_y": None, "field_volume_y": [],
        "details": {"map": [], "points": []}, "settings": {},
        "unresolved": ["Динамические объекты и симуляция", "Формулы и серверные настройки",
                       "Каталог продаж, цены и телеметрия", "Содержимое облачных ассетов"],
    }
    ref_ids = set()
    link_targets = []
    stack = []
    branch_occurrences = Counter()
    point_occurrences = Counter()
    xml = []
    root_checked = False
    if digest is None:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
    report["sha256"] = digest
    with stream:
        for event, node in ET.iterparse(stream, events=("start", "end")):
            if event == "start":
                if not root_checked:
                    if node.tag != "roblox":
                        raise ValueError("Ожидается XML Roblox с корневым элементом roblox")
                    root_checked = True
                xml.append(node)
                if node.tag == "Item":
                    kind = node.attrib.get("class", "Unknown")
                    item = Item(kind, kind)
                    if len(stack)==1 and stack[0].kind=="Workspace":
                        item.branch = {"total":0, "parts":0, "anchored":0, "collide":0, "invisible":0}
                    stack.append(item)
                    if kind in {"Attachment", "Bone"} and "referent" in node.attrib:
                        ref_ids.add(node.attrib["referent"])
                continue

            if node.tag == "Properties" and stack and xml[-2].tag == "Item":
                item = stack[-1]
                names = {"Name"}
                if item.kind in PARTS:
                    names |= {"CFrame", "Size", "size", "Material", "Transparency", *PALETTE}
                    names |= {"Anchored","CanCollide","Enabled"}
                if item.kind=="ProximityPrompt":
                    names |= {"ActionText","Enabled","MaxActivationDistance","HoldDuration"}
                if item.kind=="Workspace":
                    names |= {"StreamingEnabled","StreamingMinRadius","StreamingTargetRadius",
                              "Gravity","FallenPartsDestroyHeight"}
                if item.kind in EFFECTS | LIGHTS:
                    names |= {"Enabled", "Attachment0", "Attachment1"}
                if item.kind == "Lighting":
                    names |= LIGHT_PROPS
                if item.kind in POST:
                    names |= POST_PROPS
                for prop in node:
                    name = prop.attrib.get("name")
                    if name in IMAGE_FIELDS and prop.tag in {"Content", "ContentId", "string"}:
                        category = image_kind(prop)
                        item.image_fields[f"{item.kind}.{name}.{category}"] += 1
                        slot = "Texture" if name in {"TextureId", "TextureID"} else name.removesuffix("Content")
                        if category != "empty" and (slot not in item.image_slots or name.endswith("Content")):
                            item.image_slots[slot] = category
                    if name in names:
                        try:
                            item.props[name] = value(prop)
                        except (TypeError, ValueError, OverflowError):
                            continue
                item.name = item.props.pop("Name", item.kind)
                xml[-2].remove(node)
                node.clear()

            if node.tag == "Item":
                item, service = stack[-1], stack[0].kind
                stats = report["services"][service]
                stats["classes"][item.kind] += 1
                stats["image_fields"].update(item.image_fields)
                stats["image_slots"].update(f"{item.kind}.{name}.{category}"
                                            for name, category in item.image_slots.items())
                if service == "Workspace" and len(stack) > 1:
                    item_group=stack[1]
                    group = item_group.name
                    branch=item_group.branch
                    branch["total"]+=1
                    report["workspace_groups"][group][item.kind] += 1
                    if item.kind in PARTS:
                        branch["parts"]+=1
                        branch["anchored"]+=item.props.get("Anchored") is True
                        branch["collide"]+=item.props.get("CanCollide") is True
                        branch["invisible"]+=(item.props.get("Transparency") or 0)>=.99
                        dims=xyz_bounds(item)
                        if dims:
                            bb=branch.get("bounds") or dims
                            branch["bounds"]=[[min(a,b) for a,b in zip(bb[0],dims[0])],
                                              [max(a,b) for a,b in zip(bb[1],dims[1])]]
                        bounds = y_bounds(item)
                        if bounds and group == "FlowerZones":
                            report["field_volume_y"].append([item.name, *map(lambda y: round(y, 3), bounds)])
                        elif bounds and item.props.get("Transparency", 0) < .99:
                            current = report["workspace_y"] or bounds
                            report["workspace_y"] = [min(current[0], bounds[0]), max(current[1], bounds[1])]
                    if item.kind in {"ProximityPrompt","SpawnLocation"}:
                        path=".".join(obj.name for obj in stack)
                        point_occurrences[path]+=1
                        uid=path if point_occurrences[path]==1 else path+f" [{point_occurrences[path]}]"
                        pos=item.props.get("CFrame", {})
                        report["details"]["points"].append({"name":item.name,"id":uid,"class":item.kind,
                            "enabled":item.props.get("Enabled"),"action":item.props.get("ActionText"),
                            "distance":item.props.get("MaxActivationDistance"),"hold":item.props.get("HoldDuration"),
                            "position":[pos[k] for k in "XYZ"] if isinstance(pos,dict) and all(k in pos for k in "XYZ") else None})
                    if len(stack)==2:
                        branch_occurrences[group]+=1
                        path="Workspace."+group
                        if branch_occurrences[group]>1: path+=f" [{branch_occurrences[group]}]"
                        branch.update(id=path,name=group,**{"class":item.kind})
                        report["details"]["map"].append(branch)
                if item.kind in PARTS and item.props.get("Transparency", 0) < .99:
                    if "Material" in item.props:
                        stats["materials"][str(item.props["Material"])] += 1
                    rgb = color(item)
                    if rgb is not None:
                        stats["palette"]["#%02X%02X%02X" % rgb] += 1
                if item.kind in EFFECTS and item.props.get("Enabled") is True:
                    stats["effects_enabled"][item.kind] += 1
                if item.kind in {"Beam", "Trail"}:
                    for attr in ("Attachment0", "Attachment1"):
                        target = item.props.get(attr)
                        if target is not None:
                            link_targets.append((service, item.kind, target))
                if item.kind == "Lighting":
                    report["lighting"] = item.props
                if item.kind == "Workspace":
                    report["settings"]["Workspace"]=item.props
                if service == "Lighting" and item.kind in POST:
                    report["post"].append({"class": item.kind, "name": item.name, "values": item.props})
                stack.pop()
                xml[-2].remove(node)
                node.clear()
            xml.pop()
    for service, kind, target in link_targets:
        status = "resolved" if target in ref_ids else "null" if target in {"", "null"} else "unresolved"
        report["services"][service]["attachment_refs"][f"{kind}.{status}"] += 1
    report["field_volume_y"].sort()
    return report


def txt(value):
    return str(value).replace("\n", " ").replace("\r", " ").replace("|", "&#124;").replace("<", "&lt;")


def table(head, entries):
    def line(row):
        return "| " + " | ".join(map(txt, row)) + " |"
    return "\n".join([line(head), line(["---"] * len(head)), *(line(row) for row in entries)])


def typed_rows(services, kinds):
    for service, stats in sorted(services.items()):
        selected = [(kind, stats["classes"].get(kind, 0)) for kind in sorted(kinds)]
        for kind, count in selected:
            if count:
                yield service, kind, count


def markdown(report):
    services = report["services"]
    ws = services.get("Workspace", scope_stats())
    groups = sorted(report["workspace_groups"].items(), key=lambda row: -row[1].total())[:20]
    light = report["lighting"]
    live = report.get("source_context") == "studio_edit"
    file_info = (f"Открытая сцена **{txt(report['input'])}**. Снимок Studio Edit, "
                 f"{txt(report.get('captured_at', 'дата не указана'))}."
                 if live else f"Файл **{txt(report['input'])}**, {report['bytes']:,} байт. Снимок сохранённого XML.")
    lines = [
        "# Отчёт по плейсу Roblox", "",
        file_info, "",
        "## Продюсер", "",
        table(["Сервис", "Объектов с корнем"], ((name, stats["classes"].total())
              for name, stats in sorted(services.items()) if stats["classes"].total() > 1)),
        "", "Для оценки релиза отдельно нужны данные Play, бюджет устройств и аналитика покупок.", "",
        "## Программисты", "",
        table(["Сервис", "Класс", "Количество"], typed_rows(services, SCRIPTS | EVENTS)),
        "", "Счётчики относятся к статическим экземплярам редактора. Исходный код и payload отсутствуют в отчёте.", "",
        "## 3D-моделлеры", "",
        table(["Ветка Workspace", "Model", "BasePart", "MeshPart", "Все объекты"],
              ((name, classes["Model"], sum(classes[c] for c in PARTS), classes["MeshPart"], classes.total())
               for name, classes in groups)),
        "", table(["Сервис", "Класс", "Количество"], typed_rows(services, GEOMETRY)), "",
        "## Арт-директор", "",
        table(["Настройка Lighting", "Сохранённое значение"], sorted(light.items())),
        "", table(["Постэффект", "Имя", "Сохранённые свойства"],
                   ((row["class"], row["name"], json.dumps(row["values"], ensure_ascii=False)) for row in report["post"])),
        "", "Цвета из свойств деталей отличаются от пикселей рендера после света и постобработки.", "",
        "## Художники материалов", "",
        table(["Цвет Workspace", "Деталей"], ws["palette"].most_common(15)), "",
        table(["Material" if live else "Material, сохранённый код Enum", "Деталей"], ws["materials"].most_common()), "",
        table(["Сервис", "Класс", "Количество"], typed_rows(services, TEXTURES)), "",
        table(["Сервис", "Ссылок на встроенные ресурсы Roblox", "Сетевых ссылок", "Другого формата"],
              ((service, *(sum(n for key, n in stats["image_slots"].items() if key.endswith("." + suffix))
                           for suffix in ("local_uri", "remote_uri", "other")))
               for service, stats in sorted(services.items()) if stats["image_slots"])),
        "", "Пары старого и нового свойства посчитаны как один слот в каждом объекте. "
        "Одна картинка может использоваться во многих слотах. Разбивка по свойствам находится в JSON.", "",
        "## VFX-художники", "",
        table(["Сервис", "Класс", "Экземпляров", "Явно Enabled"],
              ((name, kind, count, stats["effects_enabled"][kind]) for name, stats in sorted(services.items())
               for kind, count in sorted(stats["classes"].items()) if kind in EFFECTS | LIGHTS)),
        "", table(["Сервис", "Статус явной ссылки Beam или Trail", "Количество"],
                  ((name, ref, count) for name, stats in sorted(services.items())
                   for ref, count in sorted(stats["attachment_refs"].items()))), "",
        "## Левел-дизайн", "",
        "Диапазон Y видимых деталей Workspace (studs): "
        + (str([round(v, 3) for v in report["workspace_y"]]) if report["workspace_y"] else "нет данных"),
        "", "Высоты границ в ветке FlowerZones приведены для плейсов с такой структурой.", "",
        table(["Объём", "Нижняя Y", "Верхняя Y"], report["field_volume_y"]), "",
        "## Данные из других источников", "",
        *("- " + item for item in report["unresolved"]), "",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("place", type=Path, help="Сохранённый файл .rbxlx")
    parser.add_argument("output", type=Path, help="Новая папка для Markdown и JSON")
    args = parser.parse_args()
    if args.place.suffix.lower() != ".rbxlx":
        parser.error("Нужен .rbxlx. Бинарный .rbxl можно сохранить в XML через Studio.")
    if args.output.exists():
        parser.error("Выберите новую папку результата.")
    try:
        report = inspect(args.place)
        overview = markdown(report)
        structured = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / "Отчёт.md").write_text(overview, encoding="utf-8")
        (args.output / "report.json").write_text(structured + "\n", encoding="utf-8")
    except (OSError, ValueError, ET.ParseError) as error:
        parser.exit(1, f"{error}\n")
    print(args.output.resolve())


if __name__ == "__main__":
    main()
