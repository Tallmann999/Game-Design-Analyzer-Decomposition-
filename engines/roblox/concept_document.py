"""Writes the same structured game concept as editable Word and Markdown."""

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import re
from urllib.parse import quote
import xml.etree.ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parent
METADATA = {
    "genre": "Жанр",
    "platform": "Площадка",
    "visual_style": "Визуальный стиль",
    "art_direction": "Художественный стиль",
    "business_model": "Модель",
}
SECTIONS = (
    ("pillars", "CORE PILLARS (ОПОРЫ ДИЗАЙНА)", "h1", "subsection"),
    ("loop", "А. Основная игра", "h2", "number"),
    ("meta_game", "Б. Мета-игра", "h2", "subsection"),
    ("mechanics", "ПОДРОБНЫЙ РАЗБОР МЕХАНИК", "h1", "subsection"),
    ("progression", "ПРОГРЕССИЯ И ПОВТОРНЫЕ СЕССИИ", "h1", "subsection"),
    ("economy", "ЭКОНОМИКА И БАЛАНС", "h1", "subsection"),
    ("monetization", "МОНЕТИЗАЦИЯ", "h1", "subsection"),
)
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
RELS = "http://schemas.openxmlformats.org/package/2006/relationships"

ET.register_namespace("w", W)
ET.register_namespace("r", R)
ET.register_namespace("", RELS)


@dataclass(frozen=True)
class Paragraph:
    role: str
    content: str
    references: tuple = ()
    lead: str = ""


def validate_concept(evidence):
    concept = evidence.get("concept_document")
    if concept is None:
        return
    if not isinstance(concept, dict):
        raise ValueError("concept_document должен быть объектом JSON")
    sources = evidence.get("sources", {})

    def claim(value, field, heading=False):
        if not isinstance(value, dict):
            raise ValueError(f"{field} должен содержать объект с text и sources")
        for key in ("text", "title") if heading else ("text",):
            if not isinstance(value.get(key), str) or not value[key].strip():
                raise ValueError(f"{field}.{key} должен быть непустым текстом")
        refs = value.get("sources", [])
        if not isinstance(refs, list) or not refs or any(not isinstance(key, str) or key not in sources for key in refs):
            raise ValueError(f"{field}.sources должен ссылаться на известный источник")

    meta = concept.get("metadata", {})
    if not isinstance(meta, dict) or meta.keys() - METADATA.keys():
        raise ValueError("concept_document.metadata содержит неизвестное поле")
    for key, value in meta.items():
        claim(value, f"concept_document.metadata.{key}")

    blocks = {"high_concept": False, "why_interesting": False,
              **{key: layout == "subsection" for key, _, _, layout in SECTIONS}}
    for key, named in blocks.items():
        entries = concept.get(key, [])
        if not isinstance(entries, list):
            raise ValueError(f"concept_document.{key} должен быть массивом")
        for index, value in enumerate(entries, 1):
            claim(value, f"concept_document.{key}[{index}]", named)


def paragraphs(report):
    evidence = report["game"]
    spec = evidence.get("concept_document") or {}
    unknown = "Данные по этому пункту не подтверждены."
    used = set()

    def claim(role, entry, lead=""):
        references = tuple(dict.fromkeys(key for key in entry.get("sources", []) if key not in used))
        used.update(references)
        return Paragraph(role, entry["text"], references, lead)

    def fallback_concept():
        for row in evidence.get("concept", []):
            yield claim("body", {"text": row["description"], "sources": row["sources"]}, row["topic"])

    def append_entries(key, layout):
        entries = spec.get(key, [])
        if not entries:
            result.append(Paragraph("body", unknown))
        for entry in entries:
            if layout == "subsection":
                result.append(Paragraph("h2", entry["title"]))
            result.append(claim("number" if layout == "number" else "body", entry))

    result = [Paragraph("title", "КОНЦЕПТ-ДОКУМЕНТ"), Paragraph("meta", report["title"], lead="Название")]
    for key, label in METADATA.items():
        entry = spec.get("metadata", {}).get(key)
        if entry:
            result.append(claim("meta", entry, label))
        else:
            platform = key == "platform" and (report.get("scene") or report.get("roblox_url"))
            result.append(Paragraph("meta", "Roblox" if platform else "Не установлено", lead=label))
    if date := evidence.get("as_of"):
        result.append(Paragraph("note", f"Срез данных на {date}"))

    result.append(Paragraph("h1", "HIGH CONCEPT (СУТЬ ИГРЫ)"))
    if not spec and evidence.get("concept"):
        result.extend(fallback_concept())
    else:
        append_entries("high_concept", "body")
    result.append(Paragraph("h2", "Почему игра интересна"))
    append_entries("why_interesting", "body")
    for key, label, role, layout in SECTIONS:
        if key == "loop":
            result.append(Paragraph("h1", "ИГРОВОЙ ЦИКЛ (THE LOOP)"))
        result.append(Paragraph(role, label))
        append_entries(key, layout)

    gaps = evidence.get("gaps", {})
    if any(gaps.get(key) for key in ("concept", "balance", "monetization")):
        result.append(Paragraph("h1", "ГРАНИЦЫ РАЗБОРА"))
        for key, label in (("concept", "Концепт"), ("balance", "Баланс"), ("monetization", "Монетизация")):
            if gaps.get(key):
                result.append(Paragraph("body", gaps[key], lead=label))
    return result


def markdown(report, blocks):
    lines = []
    number = 0
    sources = report["game"].get("sources", {})

    def escape(value):
        return re.sub(r"([\\\[\]<>*])", r"\\\1", value)

    for block in blocks:
        if block.role != "number":
            number = 0
        prefix = {"title": "# ", "h1": "## ", "h2": "### "}.get(block.role, "")
        if block.role == "number":
            number += 1
            prefix = f"{number}. "
        line = prefix + (f"**{escape(block.lead)}** — " if block.lead else "") + escape(block.content)
        for key in block.references:
            source = sources[key]
            label = escape(source["label"])
            line += f" [{label}](<{link_url(source['url'])}>)" if source.get("url") else f" ({label})"
        lines += [line, ""]
    return "\n".join(lines).rstrip() + "\n"


def link_url(url):
    return quote(url, safe=":/?#[]@!$&'()*+,;=%")


def word_bytes(report, blocks):
    styles = {"title": "Title", "h1": "Heading1", "h2": "Heading2", "meta": "ConceptMetadata",
              "body": "Normal", "number": "ListNumber", "note": "ConceptNote"}
    sources = report["game"].get("sources", {})

    def w(name):
        return f"{{{W}}}{name}"

    def run(parent, value, bold=False, hyperlink=False):
        node = ET.SubElement(parent, w("r"))
        if bold or hyperlink:
            formatting = ET.SubElement(node, w("rPr"))
            if bold:
                ET.SubElement(formatting, w("b"))
            if hyperlink:
                ET.SubElement(formatting, w("color"), {w("val"): "23527C"})
                ET.SubElement(formatting, w("sz"), {w("val"): "22"})
                ET.SubElement(formatting, w("u"), {w("val"): "single"})
        clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", value)
        for index, line in enumerate(clean.split("\n")):
            if index:
                ET.SubElement(node, w("br"))
            element = ET.SubElement(node, w("t"), {"{http://www.w3.org/XML/1998/namespace}space": "preserve"})
            element.text = line

    template = ROOT / "templates" / "concept.docx"
    with ZipFile(template) as source:
        document = "word/document.xml"
        relations = "word/_rels/document.xml.rels"
        template_body = ET.fromstring(source.read(document)).find(w("body"))
        section = template_body.find(w("sectPr"))
        rels = ET.fromstring(source.read(relations))
        root = ET.Element(w("document"))
        body = ET.SubElement(root, w("body"))
        for block in blocks:
            para = ET.SubElement(body, w("p"))
            options = ET.SubElement(para, w("pPr"))
            ET.SubElement(options, w("pStyle"), {w("val"): styles[block.role]})
            if block.lead:
                run(para, block.lead, bold=True)
                run(para, " — ")
            run(para, block.content)
            for key in block.references:
                source_info = sources[key]
                url = source_info.get("url")
                if not url:
                    suffix = f" ({source_info['label']})"
                    run(para, suffix)
                    continue
                run(para, " ")
                rid = f"auditLink{len(rels) + 1}"
                ET.SubElement(rels, f"{{{RELS}}}Relationship", {
                    "Id": rid, "Type": f"{R}/hyperlink", "Target": link_url(url), "TargetMode": "External",
                })
                hyperlink = ET.SubElement(para, w("hyperlink"), {f"{{{R}}}id": rid})
                run(hyperlink, source_info["label"], hyperlink=True)
        body.append(section)
        new_parts = {document: root, relations: rels}
        buffer = BytesIO()
        with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as result:
            for info in source.infolist():
                data = source.read(info)
                if info.filename in new_parts:
                    data = ET.tostring(new_parts[info.filename], encoding="utf-8", xml_declaration=True)
                result.writestr(info, data)
        return buffer.getvalue()
