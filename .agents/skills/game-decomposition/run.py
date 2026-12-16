"""Codex runner. Resolve the engine from this skill, never from an input project."""
from pathlib import Path
import os, subprocess, sys

HERE = Path(__file__).resolve().parent

def engine():
    marker = HERE / 'tool-path.txt'
    if marker.is_file():
        candidate = Path(marker.read_text(encoding='utf-8-sig').strip())
    elif HERE.parent.parent.name == '.agents':
        candidate = HERE.parents[2]
    else:
        candidate = HERE.parents[1] / 'Game-Decomposition-Studio'
    if not candidate.is_absolute() or not all((candidate / file).is_file()
            for file in ('decompose.py', 'requirements.txt', 'studio/publish.py', 'docs/REVIEW.md')):
        raise SystemExit('Движок не найден. Запустите python install_codex.py в распакованном Game Decomposition Studio.')
    return candidate.resolve()

def setup(root):
    env = root / '.venv'
    py = env / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    if not py.is_file():
        subprocess.run([sys.executable, '-I', '-m', 'venv', str(env)], check=True)
    subprocess.run([str(py), '-I', '-m', 'pip', 'install', '--only-binary=:all:',
                    '-r', str(root / 'requirements.txt')], check=True, cwd=root)
    (env / 'installed.txt').write_bytes((root / 'requirements.txt').read_bytes())
    return py

def main(args):
    root = engine()
    if args == ['--locate']:
        print(root)
        return 0
    if args == ['--setup']:
        print(setup(root))
        return 0
    py = root / '.venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    if not py.exists():
        py = Path(sys.executable)
    # Keep relative arguments in the user's working directory, outside the installation.
    exe = [str(py), '-E', '-s', '-B', '-X', 'utf8', str(root / 'decompose.py')]
    return subprocess.call([*exe, *args])

if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
