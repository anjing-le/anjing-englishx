#!/usr/bin/env python3
"""Restore verified archived originals on explicit review/reprocessing, never overwrite."""
import hashlib,json,os,pathlib,shutil,tempfile

import archive_store as store
from archive_config import repository,require_private
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(8*1024*1024),b''):h.update(b)
    return h.hexdigest()
def download(obj,target,repo):
    if obj['repository']!=repo:raise RuntimeError('备份仓库不匹配。')
    offset=0
    with tempfile.TemporaryDirectory(dir=target.parent) as td, target.open('wb') as out:
        for part in obj['parts']:
            if part['offset']!=offset or '/' in part['asset']:raise RuntimeError('备份分片索引无效。')
            p=pathlib.Path(td)/'part.bin'
            store.gh('release','download',obj['tag'],'--repo',repo,'--pattern',part['asset'],'--output',str(p))
            if p.stat().st_size!=part['bytes'] or digest(p)!=part['sha256']:raise RuntimeError('备份分片校验失败。')
            with p.open('rb') as f:shutil.copyfileobj(f,out,8*1024*1024)
            p.unlink();offset+=part['bytes']
    if offset!=obj['bytes'] or digest(target)!=obj['sha256']:raise RuntimeError('备份文件校验失败。')
def restore(package):
    package=pathlib.Path(package).resolve();folder=package.parent;root=folder.parent
    repo=repository(root.parent/'Archive',reading=True)
    require_private(repo,store.api)
    catalog=json.loads((root.parent/'Archive/catalog.json').read_text())
    bundle=next((r for r in reversed(catalog.get('increments',[])) if r['packageID']==folder.name or folder.name in r.get('packageIDs',[])),catalog)
    with tempfile.TemporaryDirectory(dir=root.parent) as td:
        tmp=pathlib.Path(td);index=tmp/'index.json';download(bundle['recovery'],index,repo);full=json.loads(index.read_text())
        st=folder.stat()
        for row in full['files']:
            rel=pathlib.PurePosixPath(row['path'])
            if rel.is_absolute() or '..' in rel.parts:raise RuntimeError('恢复路径无效。')
            if len(rel.parts)!=2 or rel.parts[0]!=folder.name:continue
            dest=root/str(rel)
            if dest.exists():continue
            obj=next(v for v in catalog['videos'] if v['sha256']==row['sha256']) if rel.name=='media.mp4' else None
            # Non-player objects use the same deterministic content-addressed release.
            if obj is None:
                release=store.api('repos/'+repo+'/releases/tags/object-'+row['sha256'])
                parts=[];offset=0
                for a in sorted(release['assets'],key=lambda a:a['name']):
                    sha=a.get('digest','').removeprefix('sha256:')
                    if len(sha)!=64 or not a['name'].startswith('part-'):raise RuntimeError('恢复附件索引无效。')
                    parts.append(dict(asset=a['name'],bytes=a['size'],offset=offset,sha256=sha));offset+=a['size']
                obj=dict(repository=repo,tag='object-'+row['sha256'],bytes=row['bytes'],sha256=row['sha256'],parts=parts)
            recovered=tmp/'recovered';download(obj,recovered,repo)
            # No overwrite even if a concurrent operation restored the same path.
            try:os.link(recovered,dest)
            except FileExistsError:pass
            recovered.unlink()
        os.utime(folder,ns=(st.st_atime_ns,st.st_mtime_ns))
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('package');restore(p.parse_args().package)
