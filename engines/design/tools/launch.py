"""Выбор и локальный анализ одного игрового архива через atlas.py."""
from __future__ import annotations

import argparse
from collections import deque
import json
import os
from pathlib import Path
import subprocess
import sys

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0,str(TOOLS))
import options


def windows_file_picker() -> str:
    # Стандартный диалог Windows. Локальная поставка Python не содержит init.tcl.
    import ctypes as c
    from ctypes import wintypes as w

    class OpenFileName(c.Structure):
        _fields_ = [
            ("lStructSize", w.DWORD), ("hwndOwner", w.HWND), ("hInstance", w.HINSTANCE),
            ("lpstrFilter", w.LPCWSTR), ("lpstrCustomFilter", w.LPWSTR),
            ("nMaxCustFilter", w.DWORD), ("nFilterIndex", w.DWORD),
            ("lpstrFile", w.LPWSTR), ("nMaxFile", w.DWORD),
            ("lpstrFileTitle", w.LPWSTR), ("nMaxFileTitle", w.DWORD),
            ("lpstrInitialDir", w.LPCWSTR), ("lpstrTitle", w.LPCWSTR),
            ("Flags", w.DWORD), ("nFileOffset", w.WORD), ("nFileExtension", w.WORD),
            ("lpstrDefExt", w.LPCWSTR), ("lCustData", w.LPARAM), ("lpfnHook", c.c_void_p),
            ("lpTemplateName", w.LPCWSTR), ("pvReserved", c.c_void_p),
            ("dwReserved", w.DWORD), ("FlagsEx", w.DWORD),
        ]

    dialog = c.WinDLL("comdlg32")
    dialog.GetOpenFileNameW.argtypes = [c.POINTER(OpenFileName)]
    dialog.GetOpenFileNameW.restype = w.BOOL
    dialog.CommDlgExtendedError.restype = w.DWORD
    owner = c.WinDLL("kernel32").GetConsoleWindow
    owner.restype = w.HWND
    filename = c.create_unicode_buffer(32768)
    options = OpenFileName()
    options.lStructSize = c.sizeof(options)
    options.hwndOwner = owner()
    options.lpstrTitle = "Выберите архив или файл игры"
    options.lpstrFilter = (
        "Архивы игр\0*.apk;*.xapk;*.apks;*.aab;*.obb;*.ipa;*.zip\0"
        "Ресурсы Unity\0*.assets;*.bundle;*.unity3d;*.assetbundle\0"
        "Таблицы\0*.csv;*.tsv;*.json;*.txt\0Все файлы\0*.*\0\0"
    )
    options.nFilterIndex = 1
    options.lpstrFile = c.cast(filename, w.LPWSTR)
    options.nMaxFile = len(filename)
    # Проводник, существующий файл и каталог, сохранение рабочего каталога.
    options.Flags = 0x80000 | 0x1000 | 0x800 | 0x08 | 0x04
    if dialog.GetOpenFileNameW(c.byref(options)):
        return filename.value
    error = dialog.CommDlgExtendedError()
    if error:
        raise OSError(f"код диалога Windows {error:#x}")
    return ""


def choose_file() -> str:
    try:
        return windows_file_picker()
    except (OSError, AttributeError) as exc:
        print(f"Окно выбора файла открыть не удалось ({exc}).")
        return input("Вставьте путь к файлу и нажмите Enter. ").strip().strip('"')


def analyze(source: Path, output: Path | None, args) -> Path:
    if not (source.is_file() or source.is_dir()):
        raise ValueError(f"Файл или папка недоступны — {source}")
    if source.is_file() and not source.stat().st_size:
        raise ValueError("Выбран пустой файл. Проверьте, завершена ли загрузка.")
    print(f"\nИсточник — {source.name}")
    print("Идёт локальный разбор. Для большого архива это может занять несколько минут.",
          flush=True)
    from atlas import default_output, filehash
    opts=options.values(args)
    output,_=options.target(source,filehash(source),output,args,opts,default_output)
    command = [sys.executable, "-I", "-B", "-X", "utf8", "-u",
               str(TOOLS / "atlas.py"), str(source), "--out", str(output),
               "--screen-size", f"{opts['width']}x{opts['height']}", "--max-levels", str(args.max_levels)]
    if args.no_preview:command.append("--no-preview")
    for key in ("layout","screenshot"):
        if key in opts:command.extend(["--"+key,str(opts[key])])
    last_lines = deque(maxlen=3)
    report = None
    with subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                          errors="replace") as proc:
        for line in proc.stdout:
            line = line.rstrip()
            last_lines.append(line[:500])
            if line.startswith(("Готовый разбор ", "Откройте ")):
                report = Path(line.removeprefix("Готовый разбор ").removeprefix("Откройте "))
                if line.startswith("Готовый"):
                    print("Этот файл уже разбирали. Использован сохранённый результат.")
            elif line.startswith("Файлов "):
                print("Файлы проиндексированы. Формируется отчёт.", flush=True)
            elif line.startswith("Этап ") or (line[:1].isdigit() and " / " in line):
                print(line, flush=True)
        code = proc.wait()
    if code:
        reason = next((s for s in reversed(last_lines) if s), f"код возврата {code}")
        raise RuntimeError(reason)
    if (report is None or report.name != "index.html" or not report.is_file()
            or report.resolve() != output.resolve() / "index.html"):
        raise RuntimeError("Анализатор завершился без доступного отчёта index.html.")
    summary = json.loads(report.with_name("summary.json").read_text(encoding="utf-8"))
    print(f"\nФайлов в индексе — {summary['files']}. "
          f"Числовых полей — {summary['parameters']}. "
          f"Контейнеров Unity прочитано — {summary['read']} из {summary['containers']}.")
    m=summary["mechanics"]
    print(f"Концепт — {report.with_name('Концепт.html')}")
    print(f"Механики. Записей проекта — {m['declared']}, гипотез — {m['count']-m['declared']}.")
    print(f"Каталог — {report.with_name('Механики.html')}")
    if v:=summary.get("visual"):
        print(f"Картинок — {v['images']}. Экранов и панелей — {v['screens']}. "
              f"Координат — {v['buttons']}. Планов и карт — {v['plans']}.")
        print(f"Экран и зоны — {report.with_name('Экран и зоны.html')}")
        if v['incomplete']:print('Часть модулей не завершила работу. Подробности в журнале.')
    if summary["issues"]:
        print(f"Пропуски и ошибки — {summary['issues']}. Откройте раздел «Пропуски».")
    if not summary["parameters"] and not summary["read"] and not summary.get("previews") and not m['count']:
        print("Числовых полей и объектов Unity не найдено. Проверьте формат и состав файлов.")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", help="Путь к архиву, проекту или таблице")
    parser.add_argument("-o", "--out", type=Path, help="Свой каталог для отчёта")
    parser.add_argument("--no-open", action="store_true", help="Без окон и вопросов")
    parser.add_argument("extras",nargs="*",help="Можно перетащить вместе с игрой скриншот и файл координат")
    options.add(parser)
    args = parser.parse_args()
    interactive = not args.no_open and sys.stdin.isatty()
    print("АТЛАС ИГРОВЫХ РЕСУРСОВ  /  "+options.VERSION)
    try:
        if not args.source and not interactive:
            raise ValueError("Передайте путь к файлу игры.")
        name = args.source or choose_file()
        if not name:
            print("Выбор отменён.")
            return 0
        if args.extras:
            paths=list(map(Path,[name,*args.extras]))
            games=[p for p in paths if p.suffix.lower() not in ('.jpg','.jpeg','.png','.webp','.json','.csv')]
            if len(games)>1:raise ValueError("Выберите одну игру за запуск.")
            game=games[0] if games else next((p for p in paths if p.suffix.lower() in ('.png','.jpg','.jpeg','.webp')),paths[0])
            paths.remove(game)
            name=str(game)
            for path in paths:
                key='layout' if path.suffix.lower() in ('.json','.csv') else 'screenshot'
                if getattr(args,key):raise ValueError("Можно добавить один кадр и один файл координат.")
                setattr(args,key,path)
        report = analyze(Path(name).absolute(), args.out.resolve() if args.out else None,args)
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(f"\nНе удалось завершить разбор. {exc}")
        print("Проверьте путь к файлу, доступ к папке отчёта и свободное место на диске.")
        print("Если разбор прервался, повторите его с новой пустой папкой через --out.")
        if interactive:
            input("Нажмите Enter, чтобы закрыть окно. ")
        return 1
    print(f"\nГлавный документ\n{report.with_name('Концепт.html')}\nИндекс\n{report}")
    if interactive:
        choice = input("Открыть концепт в браузере? [Д/н] ").strip().lower()
        if choice in ("", "д", "да", "y", "yes", "l"):
            try:
                os.startfile(str(report.with_name('Концепт.html')))
            except (OSError, AttributeError) as exc:
                print(f"Не удалось открыть браузер ({exc}). Откройте файл по пути выше.")
                input("Нажмите Enter, чтобы закрыть окно. ")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyboardInterrupt, EOFError):
        print("\nРазбор отменён.")
        raise SystemExit(130)
