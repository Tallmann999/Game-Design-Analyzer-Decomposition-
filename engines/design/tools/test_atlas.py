"""Автопроверки атласа. Запуск из корня проекта через python -B tools/test_atlas.py -v."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import atlas


def archive(entries: dict[str, str | bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for path, data in entries.items():
            z.writestr(path, data)
    return buf.getvalue()


class TestAtlas(unittest.TestCase):
    def setUp(self):
        testdir = HERE.parent / "tmp" / "tests"
        testdir.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=testdir, prefix="atlas-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "результат"

    def read(self, name):
        return json.loads((self.out / name).read_text(encoding="utf-8"))

    def test_workspace_layout(self):
        source = self.root / "Моя игра.apk"
        digest = "f"*64
        dest = atlas.default_output(source, digest, workspace=self.root)
        self.assertEqual(dest, self.root / "Моя_игра_ffffffffff" / "Разборы")
        old = self.root / "Старый разбор" / "Разборы" / "Пример"
        old.mkdir(parents=True)
        (old / "index.html").touch()
        (old / "summary.json").write_text(json.dumps({"sha256": digest}), encoding="utf8")
        self.assertEqual(atlas.default_output(source, digest, workspace=self.root), dest)  # v1 не подменяет новый результат
        self.assertNotEqual(atlas.default_output(source, "a"*64, workspace=self.root), old)
        self.assertNotEqual(atlas.default_output(source, digest, True, self.root), old)

    def run_scan(self, filename, data):
        source = self.root / filename
        source.write_bytes(data)
        with contextlib.redirect_stdout(io.StringIO()):
            atlas.scan(source, self.out, preview=False)
        self.assertEqual(source.read_bytes(), data)
        self.summary = self.read("summary.json")
        self.assertEqual(self.summary["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(self.summary["bytes"], len(data))
        self.files = self.read("files.json")
        self.numbers = self.read("parameters.json")
        self.issues = self.read("issues.json")
        self.assertEqual(self.summary["files"], len(self.files))
        self.assertEqual(self.summary["parameters"], len(self.numbers))
        self.assertEqual(self.summary["issues"], len(self.issues))
        self.page = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("%%DATA%%", self.page)
        # Только JSON, встроенный в собственный шаблон. Никаких данных внешних игр.
        payload = self.page.split("const [s,g]=", 1)[1]
        (meta, self.groups), _ = json.JSONDecoder().raw_decode(payload)
        self.assertEqual(meta, self.summary)
        self.assertEqual(self.groups["Числа из таблиц"], [r[1:] for r in self.numbers])
        self.assertEqual(self.groups["Пропуски"], self.issues)

    def test_zip_tables_and_safe_names(self):
        marker = "Склад </script> & <ячейка>"
        entries = {
            "../за-пределами.csv": "\ufeffid;level;price;label\nA;2;3.50;ящик",
            r"..\рядом.txt": "не используется",
            "данные/items.json": json.dumps({"items": [
                {"name": marker, "stack": 20, "chance": "12.5%", "color": "olive"},
                {"name": "Пусто", "price": None, "count": True},
            ]}, ensure_ascii=False),
            "зоны/таймер.tsv": "имя\tуровень\tцена\nЛес\t3\t17",
            "broken.json": '{"unexpected":',
            "private/secret.json": '{"price":9999}',
            "unrelated.js": "не запускать",
        }
        self.run_scan("Малый пример.zip", archive(entries))
        self.assertEqual(len(self.files), len(entries))
        self.assertEqual(set(self.root.iterdir()), {self.out, self.root / "Малый пример.zip"})
        # Маршруты архива — только метаданные. Записанные имена генерирует атлас.
        original = {key.replace("\\", "/"): value for key, value in entries.items()}
        for entry in self.files:
            if entry[0] in ("private/secret.json", "unrelated.js"):
                self.assertEqual(len(entry), 2)
            if len(entry) == 3:
                target = (self.out / entry[2]).resolve()
                self.assertTrue(target.is_relative_to(self.out.resolve()))
                self.assertRegex(entry[2], r"^text/file_[0-9]+[.]txt$")
                self.assertEqual(target.read_bytes(), original[entry[0].replace("\\", "/")].encode("utf-8"))
        self.assertFalse(any(f.name in ("за-пределами.csv", "рядом.txt")
                             for f in self.root.rglob("*")))
        self.assertEqual(len(self.numbers), 6)
        self.assertCountEqual([row[-1] for row in self.numbers],
                              ["2", "3.50", 20, "12.5%", "3", "17"])
        self.assertIn(["данные/items.json", "/items/0/stack", marker, 20],
                      self.groups["Числа из таблиц"])
        self.assertNotIn(marker, self.page)
        self.assertEqual(self.page.count("</script>"), 1)

    def test_xapk_apk(self):
        inner = archive({
            "assets/build_info.txt": "DEMO-BUILD",
            "assets/quests.json": '[{"id":"tutorial","xp":45}]',
            "AndroidManifest.xml": "release 1.2.3 ".encode("utf-16le"),
        })
        self.run_scan("пример.xapk", archive({"base.apk": inner, "manifest.json": "{}"}))
        self.assertEqual(self.summary.get("build"), "DEMO-BUILD")
        self.assertIn("1.2.3", self.summary["versionMarkers"])
        self.assertEqual(self.numbers, [
            ["Прогрессия", "base.apk!/assets/quests.json", "/0/xp", "tutorial", 45]
        ])
        self.assertEqual(self.summary["containers"], 0)
        self.assertEqual(self.issues, [])
        self.assertEqual(len(self.files), 5)

    def test_unrecognized_container(self):
        self.run_scan("пример.pak", b"UNSUPPORTED demonstrator")
        self.assertEqual(self.summary["read"], 0)
        self.assertEqual(self.numbers, [])
        self.assertTrue(any("пример.pak" in row[0] for row in self.issues))
        self.assertEqual(self.read("containers.json"), [])

    def test_depth_and_missing_parts(self):
        inner = archive({"numbers.csv": "id,level\nB,45"})
        self.run_scan("сборка.zip", archive({
            "wrap.zip": archive({"base.apk": archive({"data.zip": inner})}),
            "partial.assets.split1": "only part one",
            "shop.csv": "id,price\nApple,1",
        }))
        self.assertTrue(any("вложенности" in str(row) for row in self.issues))
        self.assertTrue(any("Неполные части" in str(row) for row in self.issues))
        self.assertEqual([row[-1] for row in self.numbers], ["1"])

    def test_nonempty_folder_unchanged(self):
        self.out.mkdir()
        marker = self.out / "уже есть.txt"
        marker.write_bytes(b"keep")
        source = self.root / "новый.zip"
        source.write_bytes(archive({"a.json": '{"cost":2}'}))
        with self.assertRaises(ValueError):
            atlas.scan(source, self.out, preview=False)
        self.assertEqual(list(self.out.iterdir()), [marker])
        self.assertEqual(marker.read_bytes(), b"keep")

    @unittest.skipUnless(shutil.which("node"), "Для проверки скрипта отчёта нужен Node.js")
    def test_report_script(self):
        # Подменяем только необходимые элементы DOM. Это тест поведения, не снимок вёрстки.
        rows = [f"Индекс{i:03d},{i}" for i in range(52)]
        self.run_scan("отчёт.zip", archive({"shop.csv": "id,price\n" + "\n".join(rows)}))
        script = self.page.split("<script>", 1)[1].split("</script>", 1)[0]
        dom = r"""
const assert = require('node:assert/strict');
class Element {
  constructor() {this.children=[]; this.value=''; this.dataset={}; this.textContent='';}
  append(x) {this.children.push(x);}
  replaceChildren(...items) {this.children=items;}
}
const elements = new Map();
const document = {
  createElement:()=>new Element(),
  querySelector:key=>{
    if (!elements.has(key)) elements.set(key,new Element());
    return elements.get(key);
  }
};
"""
        actions = r"""
assert.equal($('h1').textContent,'отчёт.zip');
assert.equal($('#note').textContent,'');
const select = section => $('nav').children.find(b=>b.dataset.k===section).onclick();
select('Числа из таблиц');
assert.equal($('table').children.length,51);
assert.equal($('#prev').disabled,true);
assert.equal($('#next').disabled,false);
$('#next').onclick();
assert.equal($('#number').textContent,'51–52 из 52');
assert.equal($('table').children.length,3);
assert.equal($('#next').disabled,true);
$('#prev').onclick();
assert.equal($('#number').textContent,'1–50 из 52');
$('input').value='иНДЕКС051';
$('input').oninput();
assert.equal($('table').children.length,2);
assert.equal($('table').children[1].children[3].textContent,'51');
$('input').value='нет-совпадений';
$('input').oninput();
assert.equal($('#number').textContent,'0–0 из 0');
select('Экономика');
assert.equal($('input').value,'');
const link = $('table').children[1].children[3].children[0];
assert.match(link.href,/^text\/file_\d+\.txt$/);
"""
        result = subprocess.run(
            [shutil.which("node"), "-"], input=dom + script + "\n" + actions,
            cwd=self.root, encoding="utf-8", capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-1500:])


if __name__ == "__main__":
    unittest.main()
