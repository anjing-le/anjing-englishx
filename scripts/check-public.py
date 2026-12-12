#!/usr/bin/env python3
"""Review the Git index, including staged files. Does not inspect a private library."""
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PRIVATE_DIRS = {'.local', '.codex', '.build', 'dist', 'library', 'models', 'archive',
                'jobs', 'character-frames', '.staging', '__pycache__', 'cursorpreview'}
LOCAL_NAMES = {'agent.json', 'repository.txt', 'auth.json', 'clip.json', 'catalog.json',
               'remote-videos.json', 'thumbnail.jpg', 'receipt.json', 'asr.json'}
PRIVATE_TYPES = {'.mp4', '.m4v', '.avi', '.mkv', '.mov', '.webm', '.mp3', '.flac', '.aiff',
                 '.m4a', '.wav', '.srt', '.vtt', '.icns', '.key', '.pem', '.bin', '.gguf',
                 '.safetensors', '.ttf', '.zip', '.gz', '.dmg', '.sqlite', '.log', '.pyc'}
SENSITIVE = re.compile(rb'/Users/[A-Za-z0-9_.-]+/|/private/var/folders/[A-Za-z0-9]{2}/|-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----'
                       rb'|(?:gh[pousr]_|github_pat_|sk-(?:proj-)?)[a-zA-Z0-9_-]{25,}'
                       rb'|\b[0-9a-f]{32}\b')


def reason(name, data):
    path = PurePosixPath(name.lower())
    if (PRIVATE_DIRS.intersection(path.parts) or path.name in LOCAL_NAMES or path.name.startswith('.env')
            or path.name.endswith('.attribution.json') or path.suffix in PRIVATE_TYPES):
        return 'private or generated file'
    if name.startswith('Resources/AppIcon') or '/Resources/Cursors/' in name:
        return 'local artwork'
    if b'\x00' in data or path.suffix in ('.jpg', '.png', '.jpeg', '.webp'):
        if name == 'Sources/EnglishX/Resources/PaperTexture.png' or (
                name.startswith('assets/') and path.suffix == '.png' and data.startswith(b'\x89PNG')):
            return None
        return 'unreviewed binary'
    if SENSITIVE.search(data):
        return 'possible credential, local path or private package ID'
    return None


def main():
    entries = subprocess.check_output(['git', 'ls-files', '--stage', '-z'], cwd=ROOT)
    failures = []
    total = 0
    with subprocess.Popen(['git', 'cat-file', '--batch'], cwd=ROOT,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as objects:
        for entry in entries.split(b'\0'):
            if not entry:
                continue
            total += 1
            info, filename = entry.split(b'\t', 1)
            mode, sha, stage = info.split()
            name = filename.decode()
            if mode not in (b'100644', b'100755') or stage != b'0':
                failures.append((name, 'non-regular or unmerged'))
                continue
            objects.stdin.write(sha + b'\n')
            objects.stdin.flush()
            size = int(objects.stdout.readline().split()[2])
            data = objects.stdout.read(size)
            if len(data) != size or objects.stdout.read(1) != b'\n':
                raise RuntimeError('Unable to read staged file')
            problem = reason(name, data)
            if problem:
                failures.append((name, problem))
        objects.stdin.close()
    for name, problem in failures:
        print(f'{name} ({problem})', file=sys.stderr)
    print(f'Checked {total} indexed files, {len(failures)} require review.')
    return int(bool(failures) or objects.returncode != 0 or total == 0)


if __name__ == '__main__':
    sys.exit(main())
