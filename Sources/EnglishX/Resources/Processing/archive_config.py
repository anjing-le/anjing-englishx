"""Local-only unless the user names a GitHub repository outside the source tree."""
import json
import os
import pathlib
import re


def valid_repository(value):
    return isinstance(value, str) and bool(re.fullmatch(
        r'[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}', value))


def repository(directory=None, *, reading=False):
    """A legacy verified catalog can restore originals, never authorize a new upload."""
    if directory is None:
        home = os.getenv('ENGLISHX_HOME')
        directory = (pathlib.Path(home) if home and pathlib.Path(home).is_absolute() else
                     pathlib.Path.home() / 'Library/Application Support/EnglishX') / 'Archive'
    configured = os.getenv('ENGLISHX_ARCHIVE_REPOSITORY')
    settings = directory / 'repository.txt'
    if configured is None and settings.exists():
        configured = settings.read_text()
    if configured is not None:
        configured = configured.strip()
        if not valid_repository(configured):
            raise RuntimeError('请先配置自己的私有备份仓库，格式为 owner/repo。')
    catalog = directory / 'catalog.json'
    if catalog.exists():
        data = json.loads(catalog.read_text())
        previous = data.get('repository')
        if data.get('schemaVersion') != 1 or not valid_repository(previous):
            raise RuntimeError('本地备份索引无效，已停止。')
        if configured and previous != configured:
            raise RuntimeError('备份仓库与已有索引不一致，已停止。')
        if reading:
            return previous
    if not configured:
        raise RuntimeError('未启用私有备份。本地解析无需配置 GitHub。')
    return configured


def require_private(name, api):
    if not valid_repository(name):
        raise RuntimeError('请先配置私有仓库。')
    info = api('repos/' + name)
    if (info.get('private') is not True or info.get('visibility') != 'private' or
            info.get('full_name', '').lower() != name.lower()):
        raise RuntimeError('目标必须是指定的私有仓库，已停止。')
