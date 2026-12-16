"""Register this checkout as a user-level Codex skill. Keep reports out of the installation."""
from pathlib import Path
import argparse, os, shutil, subprocess, sys

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / '.agents/skills/game-decomposition'
HOME = Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex').expanduser().resolve()
DEST = HOME / 'skills/game-decomposition'
PARTS = ('SKILL.md','agents/openai.yaml','run.py')

def main():
    parser = argparse.ArgumentParser(description='Регистрация навыка $game-decomposition в Codex')
    parser.add_argument('--update', action='store_true', help='Обновить файлы ранее зарегистрированного навыка')
    parser.add_argument('--skip-setup', action='store_true', help='Не создавать .venv и не устанавливать пакеты')
    args = parser.parse_args()
    if sys.version_info < (3,11):
        parser.error('Нужен Python 3.11 или новее.')
    if DEST.exists():
        if not args.update:
            parser.error(f'Навык уже есть в {DEST}. Для обновления используйте --update.')
        if not (DEST/'run.py').is_file() or 'name: game-decomposition' not in (DEST/'SKILL.md').read_text(encoding='utf-8-sig'):
            parser.error('По этому пути находится другая установка. Изменения отменены.')
    for part in (*PARTS, 'tool-path.txt'):
        if (DEST/part).resolve() != DEST/part:
            parser.error('Путь установки содержит ссылку. Выберите обычный каталог CODEX_HOME.')
    if not args.skip_setup:
        subprocess.run([sys.executable,'-I','-X','utf8',str(SOURCE/'run.py'),'--setup'],check=True,cwd=ROOT)
    (DEST/'agents').mkdir(parents=True,exist_ok=True)
    for part in PARTS:
        shutil.copyfile(SOURCE/part,DEST/part)
    (DEST/'tool-path.txt').write_text(str(ROOT),encoding='utf-8')
    subprocess.run([sys.executable,'-I','-X','utf8',str(DEST/'run.py'),'--locate'],check=True)
    print(f'Готово. Навык $game-decomposition установлен в {DEST}. Оставьте папку инструмента на месте.')

if __name__ == '__main__':
    main()
