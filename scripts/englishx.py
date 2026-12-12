#!/usr/bin/env python3
"""The shared, local-only entry point for a user or an agent. JSON lines on stdout."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PROCESSING = ROOT / 'Sources/EnglishX/Resources/Processing'
sys.dont_write_bytecode = True
sys.path.insert(0, str(PROCESSING))
import agent_provider
import ingest


def emit(**data):
    print(json.dumps(data, ensure_ascii=False), flush=True)


def home():
    path = Path(os.environ.get('ENGLISHX_HOME', Path.home() / 'Library/Application Support/EnglishX'))
    if not path.is_absolute():
        raise RuntimeError('ENGLISHX_HOME must be an absolute directory.')
    return path


def doctor(base, kind):
    missing = []
    for name in ('ffmpeg', 'ffprobe', 'whisper-cli', 'swift'):
        try:
            ingest.tool(name)
        except RuntimeError:
            missing.append(name)
    if missing:
        raise RuntimeError('Missing tools: ' + ', '.join(missing))
    agent = agent_provider.load(base / 'Library')
    result = agent_provider.check(agent, [])
    if kind == 'fiction' and 'image' not in result['capabilities']:
        raise RuntimeError('Fiction requires image input. Use speech or commentary only for non-fiction.')
    emit(ok=True, stage='checked', provider=agent.provider, model=agent.model,
         capabilities=result['capabilities'], efforts=result['efforts'],
         localWeightsPresent=(base / 'Models/ggml-small.en.bin').is_file())


def native_verifier():
    swift = ingest.tool('swift')
    build = [swift, 'build', '--disable-keychain']
    subprocess.run(build + ['--product', 'EnglishX'], cwd=ROOT, stdout=sys.stderr, check=True)
    folder = subprocess.check_output(build + ['--show-bin-path'], cwd=ROOT, text=True).strip()
    return Path(folder) / 'EnglishX'


def verify(binary, library, path):
    path = path.resolve(strict=True)
    if path.parent.parent != library.resolve() or path.name != 'clip.json':
        raise RuntimeError('Expected a published clip.json in this library.')
    result = subprocess.run([str(binary), '--verify-import', str(path)], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError('Native verification failed. Inspect this package before using it.')
    receipt = json.loads(result.stdout)
    if receipt.get('ok') is not True or receipt.get('id') != path.parent.name:
        raise RuntimeError('Invalid verification receipt.')
    media = path.with_name('media.mp4')
    if not media.is_file():
        raise RuntimeError('No local media. Check archived copies in the app before reporting success.')
    probe = subprocess.check_output([ingest.tool('ffprobe'), '-v', 'error', '-show_entries',
                                     'format=duration:stream=codec_type', '-of', 'json', str(media)])
    info = json.loads(probe)
    if not {'video', 'audio'} <= {s['codec_type'] for s in info['streams']} or not (
            abs(float(info['format']['duration']) - receipt['duration']) < 0.1):
        raise RuntimeError('The local audio, video or duration does not match the package.')
    emit(**receipt, package=str(path), localMedia=True)


def import_video(base, args):
    source = args.source.expanduser().resolve()
    if not source.is_file():
        raise RuntimeError('Provide a local video file, not a URL or directory.')
    if args.attribution and not args.attribution.expanduser().is_file():
        raise RuntimeError('Attribution file not found.')
    library = base / 'Library'
    binary = native_verifier()
    command = [sys.executable, '-B', '-u', str(PROCESSING / 'ingest.py'),
               '--library', str(library), '--source', str(source),
               '--model', str(base / 'Models/ggml-small.en.bin'), '--kind', args.kind,
               '--effort', args.effort, '--work', args.work, '--title', args.title or source.stem]
    if args.attribution:
        command.extend(['--attribution', str(args.attribution.expanduser().resolve())])
    completed = None
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True, stdin=subprocess.DEVNULL) as proc:
        try:
            for line in proc.stdout:
                event = json.loads(line)
                if event.get('stage') == 'completed':
                    completed = event.get('package')
                else:
                    emit(**event)
        except BaseException:
            proc.terminate()
            raise
        if proc.wait() or not completed:
            raise RuntimeError('Import did not finish. No verified receipt.')
    verify(binary, library, Path(completed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    check = commands.add_parser('doctor', help='Check tools and agent capabilities without generation')
    add = commands.add_parser('import', help='Process a permitted local file and verify the result')
    for p in (check, add):
        p.add_argument('--kind', choices=('fiction', 'speech', 'commentary'), required=p is add)
    add.add_argument('source', type=Path)
    add.add_argument('--title')
    add.add_argument('--work', default='', help='Optional work or event name for recognition')
    add.add_argument('--effort', default='low')
    add.add_argument('--attribution', type=Path)
    read = commands.add_parser('verify', help='Recheck an existing local import without generation')
    read.add_argument('package', type=Path)
    args = parser.parse_args()
    base = home()
    if args.action == 'doctor':
        doctor(base, args.kind)
    elif args.action == 'verify':
        verify(native_verifier(), base / 'Library', args.package.expanduser())
    else:
        import_video(base, args)


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError, KeyError) as exc:
        emit(ok=False, stage='failed', error=str(exc) if isinstance(exc, RuntimeError) else
             'Check the local tools, input file and package format.')
        sys.exit(1)
