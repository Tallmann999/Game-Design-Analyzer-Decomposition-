"""Собирает аудит сцены Roblox, концепт, игровой баланс и монетизацию."""

import argparse
from collections import Counter
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
from urllib.parse import quote, urlsplit
from uuid import uuid4
import xml.etree.ElementTree as ET

import audit_inputs
import audit_output
from audit_tables import main_tables, GROUPS
import analyze_place
import concept_document


TOOL_DIR = Path(__file__).resolve().parent
VERSION = "2.0.0"
CONCEPT_FIELDS = ("topic", "description")
BALANCE_FIELDS = ("category", "item", "unit", "detail")
PAYMENT_FIELDS = ("type", "offer", "what_you_get", "player_value", "status")
SOURCE_KINDS = {
    "author": "Данные проекта",
    "public": "Открытый источник",
    "observation": "Наблюдение",
    "inference": "Вывод на основе источников",
}


def roblox_id(url):
    scheme, host, path, _, _ = urlsplit(url)
    match = re.fullmatch(r"/(?:[a-z]{2}(?:-[a-z]{2})?/)?games/([1-9][0-9]*)(?:/[^/]*)?/?", path, re.I)
    if scheme != "https" or host.lower() not in {"roblox.com", "www.roblox.com"} or not match:
        raise ValueError("Укажите ссылку Roblox вида https://www.roblox.com/games/123456/Game")
    return match[1]


def read_scene(path, lune):
    if path.suffix.lower() == ".rbxlx":
        return analyze_place.inspect(path)
    if path.suffix.lower() != ".rbxl":
        raise ValueError("Сцена должна быть сохранена как .rbxl или .rbxlx")
    bundled = TOOL_DIR / "runtime" / "windows-x64" / "lune.exe"
    exe = lune or (bundled if os.name == "nt" and bundled.is_file() else shutil.which("lune"))
    if not exe:
        raise ValueError("Для .rbxl укажите --lune путь к lune.exe или используйте .rbxlx")
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    result = subprocess.run(
        [str(exe), "run", str(TOOL_DIR / "read_binary_place.luau"), str(path.resolve())],
        capture_output=True, timeout=120, check=False,
    )
    if result.returncode:
        raise ValueError(f"Lune не прочитал '{path.name}' (код {result.returncode}). Проверьте файл в Studio.")
    return analyze_place.inspect_xml(io.BytesIO(result.stdout), path, digest)


def as_dict(value, field):
    if not isinstance(value, dict):
        raise ValueError(f"{field} должен быть объектом JSON")
    return value


def as_list(value, field):
    if not isinstance(value, list):
        raise ValueError(f"{field} должен быть массивом JSON")
    return value


def read_studio_snapshot(path):
    scene = audit_inputs.json_file(path)
    if scene.get("source_context") != "studio_edit" or scene.get("schema_version") not in (1, 2):
        raise ValueError("Для --snapshot нужен JSON из collect_studio_audit.luau в Studio Edit")
    require_text(scene, "input")

    def counts(value, field):
        mapping = {} if value == [] else as_dict(value, field)
        if any(type(n) is not int or n < 0 for n in mapping.values()):
            raise ValueError(f"{field} должен содержать неотрицательные целые счётчики")
        return Counter(mapping)

    sections = as_dict(scene.get("services"), "services")
    if "Workspace" not in sections:
        raise ValueError("Снимок Studio должен содержать Workspace")
    for stats in sections.values():
        stats = as_dict(stats, "Сервис Studio")
        for field in analyze_place.scope_stats():
            stats[field] = counts(stats.get(field, {}), field)

    groups = scene.get("workspace_groups", {})
    groups = {} if groups == [] else as_dict(groups, "workspace_groups")
    scene["workspace_groups"] = {name: counts(values, name) for name, values in groups.items()}
    if scene.get("lighting") == []:
        scene["lighting"] = {}
    as_dict(scene.get("lighting"), "lighting")
    return scene


def require_text(row, key):
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"В данных источника нужно непустое текстовое поле '{key}'")
    return value


def read_evidence(path):
    with path.open(encoding="utf-8-sig") as file:
        evidence = as_dict(json.load(file), "Файл фактов")
    if evidence.get("schema_version") not in (1, 2):
        raise ValueError(f"{path.name}: ожидается schema_version 1 или 2")
    require_text(evidence, "title")
    if "roblox_url" in evidence:
        roblox_id(require_text(evidence, "roblox_url"))
    if "place_sha256" in evidence and not re.fullmatch(r"[a-fA-F0-9]{64}", require_text(evidence, "place_sha256")):
        raise ValueError("place_sha256 должен содержать 64 шестнадцатеричные цифры")

    sources = as_dict(evidence.get("sources", {}), "sources")
    for key, source in sources.items():
        if not re.fullmatch(r"[A-Za-z0-9_-]+", key):
            raise ValueError(f"Недопустимый ключ источника: {key}")
        source = as_dict(source, "Источник")
        require_text(source, "label")
        if not isinstance(source.get("kind"), str) or source["kind"] not in SOURCE_KINDS:
            raise ValueError(f"Источник {key}: kind должен быть author, public, observation или inference")
        if "url" in source:
            url = urlsplit(require_text(source, "url"))
            if url.scheme != "https" or not url.netloc:
                raise ValueError(f"Источник {key}: URL должен начинаться с https://")
        elif "note" not in source:
            raise ValueError(f"Источник {key}: добавьте url или note с названием локального файла или наблюдения")
        if "note" in source:
            require_text(source, "note")

    for section, fields in (
        ("concept", CONCEPT_FIELDS), ("balance", BALANCE_FIELDS), ("monetization", PAYMENT_FIELDS),
    ):
        rows = as_list(evidence.get(section, []), section)
        for row in rows:
            row = as_dict(row, f"Строка {section}")
            for key in fields:
                require_text(row, key)
            references = as_list(row.get("sources", []), "Строка sources")
            if not references or any(not isinstance(key, str) or key not in sources for key in references):
                raise ValueError(f"{section}: каждая строка должна ссылаться на известный источник")
            if section == "balance":
                value = row.get("value")
                if value is not None and (type(value) not in {int, float} or not math.isfinite(value)):
                    raise ValueError("balance.value должен быть конечным числом или null")
            if section == "monetization":
                price = row.get("robux")
                if price is not None and (type(price) is not int or price < 0):
                    raise ValueError("monetization.robux должен быть целым числом от нуля или null")

    for attachment in as_list(evidence.get("attachments", []), "attachments"):
        require_text(as_dict(attachment, "Приложение"), "label")
        require_text(attachment, "path")
    for section, gap in as_dict(evidence.get("gaps", {}), "gaps").items():
        if section not in {"scene", "concept", "balance", "monetization"} or not isinstance(gap, str):
            raise ValueError("gaps принимает текстовые поля scene, concept, balance и monetization")
    if "as_of" in evidence:
        require_text(evidence, "as_of")
    for register in as_list(evidence.get("registers", []), "Реестры"):
        audit_inputs.require_words(register, ("title", "group"), "Реестр")
        if register["group"] not in GROUPS:
            raise ValueError(f"Неизвестный раздел реестра {register['group']}")
        extra_columns = as_list(register.get("columns", []), "Колонки реестра")
        keys, labels = set(), {"название", "id", "тип", "что это", "источник"}
        for column in extra_columns:
            audit_inputs.require_words(column, ("key", "label"), "Колонка")
            if column["key"] in keys or column["label"].casefold() in labels:
                raise ValueError("Ключи и названия колонок реестра должны быть уникальны")
            keys.add(column["key"])
            labels.add(column["label"].casefold())
        ids = set()
        for r in as_list(register.get("rows", []), "Строки реестра"):
            audit_inputs.require_words(r, ("name", "id", "type", "description"), "Запись реестра")
            if r["id"] in ids:
                raise ValueError(f"Реестр {register['title']}: повторяется ID {r['id']}")
            ids.add(r["id"])
            references = as_list(r.get("sources"), "Источники записи")
            if not references or any(not isinstance(k, str) or k not in sources for k in references):
                raise ValueError(f"Запись {r['id']} должна ссылаться на известный источник")
            values = as_dict(r.get("values", {}), "Значения записи")
            if set(values)-keys or any(v is not None and type(v) not in {str,int,float,bool} for v in values.values()):
                raise ValueError(f"Запись {r['id']}: допустимы только объявленные скалярные поля")
    concept_document.validate_concept(evidence)
    return evidence


def select_evidence(explicit, place, scene, game):
    if explicit:
        return explicit, read_evidence(explicit)
    if place:
        nearby = place.with_suffix(".audit.json")
        if nearby.is_file():
            return nearby, read_evidence(nearby)
    # Only an explicit file or the current place's own sidecar may supply facts.
    return None, {}


def check_identity(evidence, scene, game):
    if scene and scene.get("sha256") and evidence.get("place_sha256") and evidence["place_sha256"].lower() != scene["sha256"]:
        raise ValueError("SHA-256 файла сцены отличается от версии, указанной в источнике. "
                         "Укажите данные для нужной версии или запустите аудит сцены отдельно.")
    if game and evidence.get("roblox_url") and roblox_id(game) != roblox_id(evidence["roblox_url"]):
        raise ValueError("Ссылка указывает на другую игру, чем файл фактов")
    url = game or evidence.get("roblox_url")
    if scene and scene.get("place_id") and url and roblox_id(url) != str(scene["place_id"]):
        raise ValueError("Place ID в открытой сцене отличается от Place ID источника")


def relative_link(path, start):
    try:
        return quote(Path(os.path.relpath(path, start)).as_posix(), safe="/")
    except ValueError:
        return quote(path.as_uri(), safe=":/%")


def text(value):
    return analyze_place.txt(value).replace("[", "\\[").replace("]", "\\]").replace("!", "\\!")


def format_value(value):
    if value is None:
        return "—"
    return f"{value:,}".replace(",", " ").replace(".", ",")


def source_link(row, evidence):
    result = []
    for key in row["sources"]:
        label = text(evidence["sources"][key]["label"])
        url = evidence["sources"][key].get("url")
        if url:
            result.append(f'[{label}](<{web_url(url)}>)')
        else:
            result.append(label)
    return " · ".join(result)


def web_url(url):
    return quote(url, safe=":/?#[]@!$&'()*+,;=%")


def render(report, output):
    evidence = report["game"]
    lines = [f"# Аудит игры {text(report['title'])}", ""]
    if evidence.get("as_of"):
        lines += [f"Дата игрового среза — {text(evidence['as_of'])}.", ""]
    if report["roblox_url"]:
        lines += [f"[Публичная страница игры](<{web_url(report['roblox_url'])}>)", ""]
    lines += ["## Где что лежит", "",
        "[Книга Excel «Таблицы аудита»](<Таблицы аудита.xlsx>) открывается на листе «Навигатор». "
        "Фильтры позволяют найти запись по названию, типу, ID или исходному пути.", ""]
    for file,title,_,_ in audit_output.GUIDES:
        lines += [f"- [{title}](<{quote(audit_output.DOCS+'/'+file, safe='/')}>)"]
    lines += ["", "Исходные JSON хранятся в папке «Данные». CSV с запятой доступны в папке «Таблицы CSV».", ""]
    if report["attachments"]:
        lines += ["## Документы проекта", ""]
        for attachment in report["attachments"]:
            label = text(attachment["label"])
            path = Path(attachment["path"])
            if attachment["available"]:
                lines.append(f"- [{label}](<{relative_link(path, output)}>)")
            else:
                lines.append(f"- {label} — файл отсутствует по указанному пути.")
        lines.append("")

    sections = [
        ("concept", "Концепт игры", ["Тема", "Описание", "Источник"], CONCEPT_FIELDS),
        ("balance", "Баланс игры", ["Категория", "Показатель", "Значение", "Единица", "Условия", "Источник"],
         ("category", "item", "value", "unit", "detail")),
        ("monetization", "Монетизация",
         ["Тип", "Предложение", "Robux", "Что получает игрок", "Польза", "Статус", "Источник"],
         ("type", "offer", "robux", "what_you_get", "player_value", "status")),
    ]
    for key, label, headers, fields in sections:
        lines += [f"## {label}", ""]
        if key == "concept":
            lines += ["[Полный концепт Word](<Концепт игры.docx>) · [Концепт Markdown](<Концепт игры.md>)", ""]
        rows = evidence.get(key, [])
        if rows:
            values = (
                [format_value(row.get(field)) if field in {"robux", "value"} else text(row[field]) for field in fields]
                + [source_link(row, evidence)] for row in rows
            )
            # Source links are already escaped and need their angle brackets intact.
            lines += [markdown_table(headers, values), ""]
        else:
            lines += ["Данных по этому разделу пока нет.", ""]
        if gap := evidence.get("gaps", {}).get(key):
            lines += [text(gap), ""]

    lines += ["## Технический аудит сцены", ""]
    if report["scene"]:
        details = analyze_place.markdown(report["scene"]).splitlines()[2:]
        lines.extend("#" + line if line.startswith("## ") else line for line in details)
    else:
        lines += ["Снимок сцены Studio не предоставлен. По публичной странице свойства редактора не измеряются.", ""]
    if gap := evidence.get("gaps", {}).get("scene"):
        lines += ["", text(gap), ""]
    if details := (report.get("scene") or {}).get("detail_sections"):
        lines += ["", "### Проверенные разделы Studio", ""]
        labels={"map":"Ветки карты","objects":"Объекты по группам","points":"Точки взаимодействия","parameters":"Узлы параметров"}
        lines += [f"- {labels[k]} — {part['rows']} записей, {part['pages']} стр." for k,part in details.items()]
    if public := report.get("public"):
        lines += ["", "## Публичный снимок Roblox", "",
            f"Снято {text(public.get('captured_at','дата не указана'))}. Записей каталога получено: {len(public.get('offers', []))}."]
        lines += ["- "+text(gap) for gap in public.get("gaps",[])]
    if play := report.get("playtest"):
        lines += ["", "## Плейтест", "", text(play.get("mode") or "Приложен файл наблюдений."),
                  "", "[Файл проверки](<Данные/playtest.json>)"]
    if sources := evidence.get("sources"):
        lines += ["", "## Источники игровых данных", ""]
        for key, source in sources.items():
            name = text(source["label"])
            kind = SOURCE_KINDS[source["kind"]]
            note = f". {text(source['note'])}" if source.get("note") else ""
            link = f" [{name}](<{web_url(source['url'])}>)" if source.get("url") else ""
            title = kind if link else f"{name} — {kind.lower()}"
            lines.append(f"- {title}{note}.{link}")
    return "\n".join(lines).rstrip() + "\n"


def markdown_table(headers, rows):
    def line(cells):
        return "| " + " | ".join(cells) + " |"
    return "\n".join([line(headers), line(["---"] * len(headers)), *(line(row) for row in rows)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"Roblox Game Audit {VERSION}")
    scene_input = parser.add_mutually_exclusive_group()
    scene_input.add_argument("--place", type=Path, help="Сохранённая сцена Studio .rbxlx или .rbxl")
    scene_input.add_argument("--snapshot", type=Path, help="JSON-снимок открытой сцены Studio Edit")
    parser.add_argument("--details", action="append", default=[], type=Path,
                        help="Страница Studio Detail или папка со страницами JSON. Можно указать несколько раз")
    parser.add_argument("--game", help="Публичная ссылка Roblox /games/...")
    public = parser.add_mutually_exclusive_group()
    public.add_argument("--public-data", type=Path, help="Сохранённый публичный снимок Roblox")
    public.add_argument("--fetch-public", action="store_true", help="Получить публичный паспорт игры, пропуски и продукты Roblox")
    parser.add_argument("--playtest", type=Path, help="Сохранённые наблюдения плейтеста JSON")
    parser.add_argument("--evidence", type=Path, help="Факты и источники из проекта, наблюдений или открытых данных")
    parser.add_argument("--lune", type=Path, help="Путь к lune.exe для бинарной сцены, если Lune отсутствует в PATH")
    parser.add_argument("--out", type=Path, required=True, help="Новая папка для Word, Excel, Markdown, CSV и JSON")
    args = parser.parse_args()
    if not (args.place or args.snapshot or args.game or args.evidence or args.public_data):
        parser.error("Укажите --place, --snapshot, --game, --evidence или --public-data")
    if args.out.exists():
        parser.error("Укажите новую папку результата")
    try:
        if args.game:
            roblox_id(args.game)
        scene = None
        if args.place:
            scene = read_scene(args.place, args.lune)
        if args.snapshot:
            scene = read_studio_snapshot(args.snapshot)
        details = []
        for path in args.details:
            if path.is_dir():
                found = sorted(path.glob("*.json"))
                if not found:
                    raise ValueError(f"В папке {path.name} нет страниц JSON")
                details.extend(found)
            else:
                details.append(path)
        audit_inputs.merge_details(scene,details)
        evidence_path, evidence = select_evidence(args.evidence, args.place, scene, args.game)
        page = args.game or evidence.get("roblox_url")
        check_identity(evidence, scene, page)
        p = audit_inputs.read_public(args.public_data) if args.public_data else None
        id_hint = roblox_id(page) if page else str((scene or {}).get("place_id") or "")
        if args.fetch_public:
            p = audit_inputs.fetch_public(id_hint)
        if p:
            if id_hint and id_hint != str(p["place_id"]):
                raise ValueError("Публичный снимок относится к другому Place ID")
            if not page:
                page = f"https://www.roblox.com/games/{p['place_id']}"
        play = audit_inputs.json_file(args.playtest) if args.playtest else None
        attachments = []
        for row in evidence.get("attachments", []):
            path = (evidence_path.parent / row["path"]).resolve()
            attachments.append({"label": row["label"], "path": str(path), "available": path.is_file()})
        report = {
            "schema_version": 2, "tool_version": VERSION,
            "title": evidence.get("title") or (p or {}).get("game",{}).get("name") or
                     (scene["input"] if scene else f"Roblox {roblox_id(page)}"),
            "roblox_url": page,
            "scene": scene,
            "game": evidence,
            "public": p,
            "playtest": play,
            "attachments": attachments,
        }
        rendered = render(report, args.out.resolve())
        structured = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
        concept = concept_document.paragraphs(report)
        concept_md = concept_document.markdown(report, concept)
        concept_word = concept_document.word_bytes(report, concept)
        publish(args.out.resolve(), report, rendered, structured, concept_md, concept_word)
    except (OSError, ValueError, OverflowError, ET.ParseError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"{error}\n")
    print(args.out.resolve())


def publish(output, report, rendered, structured, concept_md, concept_word):
    output.parent.mkdir(parents=True, exist_ok=True)
    stage=output.parent/(".audit-"+uuid4().hex)
    stage.mkdir(exist_ok=False)
    try:
        (stage/"Отчёт об игре.md").write_text(rendered,encoding="utf-8")
        (stage/"report.json").write_text(structured+"\n",encoding="utf-8")
        (stage/"Концепт игры.md").write_text(concept_md,encoding="utf-8")
        (stage/"Концепт игры.docx").write_bytes(concept_word)
        source=stage/"Данные"
        source.mkdir()
        for key,new_name in (("scene","scene"),("game","facts"),("public","roblox"),("playtest","playtest")):
            if report.get(key):
                (source/(new_name+".json")).write_text(json.dumps(report[key],ensure_ascii=False,indent=2,allow_nan=False)+"\n",
                    encoding="utf-8")
        audit_output.presentation(stage,report,main_tables(report))
        if stage.resolve().parent!=output.parent or output.exists():
            raise FileExistsError("Папка результата уже существует или изменилась")
        stage.rename(output)
    finally:
        if stage.is_dir() and stage.resolve().parent==output.parent:
            shutil.rmtree(stage)


if __name__ == "__main__":
    main()
