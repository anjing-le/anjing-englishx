#!/usr/bin/env python3
"""Restore learning metadata without replacing existing edits. Videos stay remote."""
import argparse
import json
import os
import pathlib
import shutil
import sys
import tarfile
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'Sources/EnglishX/Resources/Processing'))
import archive_store as store
import pipeline_archive as pipeline
from archive_metadata import extract_metadata
from restore_media import download


def restore_bundle(bundle, root, work, repo):
    index = work / 'index.json'
    download(bundle['recovery'], index, repo)
    full = json.loads(index.read_text())
    if full['repository'] != repo or full['metadata'] != bundle['metadata']:
        raise RuntimeError('Metadata index does not match the selected archive')
    archive = work / 'metadata.tar.gz'
    download(bundle['metadata'], archive, repo)
    extracted = work / 'metadata'
    extracted.mkdir()
    with tarfile.open(archive) as tar:
        extract_metadata(tar, extracted)
    for row in full['metadataFiles']:
        rel = pathlib.PurePosixPath(row['path'])
        if rel.is_absolute() or '..' in rel.parts or store.digest(extracted / str(rel)) != row['sha256']:
            raise RuntimeError('Metadata checksum mismatch')
    root.mkdir(parents=True, exist_ok=True)
    created = set()
    for row in full['metadataFiles']:
        dest = root / row['path']
        if dest.resolve() != dest:
            raise RuntimeError('Unexpected symlink in destination')
        if not dest.parent.exists():
            dest.parent.mkdir(parents=True)
            created.add(dest.parent)
        if dest.exists():
            continue
        # Copy to a private temporary file then link without overwrite.
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as f:
            temporary = pathlib.Path(f.name)
        try:
            shutil.copy2(extracted / row['path'], temporary)
            try:
                os.link(temporary, dest)
            except FileExistsError:
                pass
        finally:
            temporary.unlink()
    for name, mtime in full.get('packageModifiedNS', {}).items():
        folder = root / name
        if folder in created:
            os.utime(folder, ns=(mtime, mtime))
    return len(full['metadataFiles'])


def restore(catalog, root, work):
    root = root.resolve()
    target = root.parent / 'Archive'
    repo = catalog['repository']
    index = target / 'catalog.json'
    if index.exists() and json.loads(index.read_text()).get('repository') != repo:
        raise RuntimeError('Destination already belongs to another archive')
    # Original snapshots have a base recovery object. New archives begin
    # directly with the first verified per-video increment.
    bundles = ([catalog] if 'recovery' in catalog else []) + catalog.get('increments', [])
    if not bundles:
        raise RuntimeError('No recovery records in catalog')
    count = 0
    for number, bundle in enumerate(bundles):
        folder = work / str(number)
        folder.mkdir()
        count += restore_bundle(bundle, root, folder, repo)
    target.mkdir(exist_ok=True)
    store.atomic(index, catalog)
    store.atomic(target / 'remote-videos.json', catalog['videos'])
    return count


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--destination', required=True)
    args = parser.parse_args()
    pipeline.check()
    catalog, _ = pipeline.get_catalog()
    with tempfile.TemporaryDirectory() as td:
        count = restore(catalog, pathlib.Path(args.destination).expanduser(), pathlib.Path(td))
        print(json.dumps(dict(verifiedMetadataFiles=count)))
