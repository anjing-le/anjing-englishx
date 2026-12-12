#!/usr/bin/env python3
"""Per-import prepare / publish / explicit cleanup. No automatic source deletion."""
import argparse,base64,collections,copy,gzip,datetime,fcntl,json,os,pathlib,shutil,signal,subprocess,sys,tarfile,tempfile,time
import archive_store as store
from archive_config import repository,require_private
from archive_metadata import extract_metadata

def emit(stage,message,**fields):print(json.dumps(dict(stage=stage,message=message,**fields),ensure_ascii=False),flush=True)
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def read(path):return json.loads(path.read_text())
def check(job=None,library=None):
    repo=repository(library.parent/'Archive' if library else None)
    if job:
        task=read(job/'task.json')
        if task.get('archiveRepository')!=repo:
            raise RuntimeError('当前仓库与创建任务时不一致，已停止。')
    require_private(repo,store.api)
    store.REPO=repo
def require_destination(obj):
    if not store.REPO or obj.get('repository')!=store.REPO:
        raise RuntimeError('备份记录的仓库与当前配置不一致。')
def package(job,library):
    path=pathlib.Path(read(job/'task.json')['package']).resolve()
    if path.name!='clip.json' or path.parent.parent!=library:raise RuntimeError('片段路径无效。')
    data=read(path)
    if data.get('id')!=path.parent.name or data.get('processingRecipeVersion')!='complete-import-v1':raise RuntimeError('片段解析尚未完整，不能备份。')
    return path,data
def remote_object(obj):
    require_destination(obj)
    assets={a['name']:a for a in store.api('repos/'+store.REPO+'/releases/tags/'+obj['tag'])['assets']}
    for part in obj['parts']:
        a=assets[part['asset']]
        if a['state']!='uploaded' or a['size']!=part['bytes'] or a.get('digest')!='sha256:'+part['sha256']:raise RuntimeError('远端附件已变化，已保留本地文件。')
def file_row(path,sha=None):
    st=path.stat()
    return dict(path=str(path),sha256=sha or store.digest(path),bytes=st.st_size,allocatedBytes=st.st_blocks*512,device=st.st_dev,inode=st.st_ino,mtimeNS=st.st_mtime_ns,links=st.st_nlink)
def bulk(path):return path.name in ('media.mp4','audio.wav') or (path.stem=='original' and path.is_file())
def prepare(job,library):
    check(job,library);path,data=package(job,library);folder=path.parent
    if not (folder/'media.mp4').exists():
        emit('backup','取回已归档素材，复核备份…')
        import restore_media
        restore_media.restore(path)
    mtime=folder.stat();thumb=folder/'thumbnail.jpg'
    if not thumb.exists():
        first=next((s['start'] for s in data['segments'] if not s['text'].startswith(('[','('))),0)
        store.run(['ffmpeg','-v','error','-ss',str(first),'-i',str(folder/'media.mp4'),'-frames:v','1','-vf','scale=320:-2','-q:v','3','-y',str(thumb)])
        os.utime(folder,ns=(mtime.st_atime_ns,mtime.st_mtime_ns))
    manifest_sha=store.digest(path);files=sorted(p for p in folder.rglob('*') if p.is_file() and not p.is_symlink());media=[p for p in files if bulk(p)]
    statepath=job/'archive-state.json';state=read(statepath) if statepath.exists() else dict(objects={})
    for obj in state['objects'].values():require_destination(obj)
    rows=[];videos=[]
    for index,p in enumerate(media):
        sha=store.digest(p);scratch=job/sha;scratch.mkdir(exist_ok=True)
        obj=state['objects'].get(sha)
        emit('backup',f'备份素材 {index+1}/{len(media)}',done=index,total=len(media))
        if obj is None:obj=store.upload(p,sha,scratch);state['objects'][sha]=obj;store.atomic(statepath,state)
        emit('verify',f'回下载校验 {index+1}/{len(media)}',done=index,total=len(media))
        if not obj.get('verified'):
            store.verify(obj,scratch,video=p.name!='audio.wav').unlink();obj['verified']=True;store.atomic(statepath,state)
        rows.append(dict(path=str(p.relative_to(library)),bytes=p.stat().st_size,sha256=sha))
        if p.name=='media.mp4':videos.append(dict(videoID=data['id'],**obj))
    metadata=[dict(path=str(p.relative_to(library)),sha256=store.digest(p)) for p in files if p not in media]
    archive=job/'metadata.tar.gz'
    # A resumed job may reuse media objects, but always captures current metadata afresh.
    with archive.open('wb') as raw, gzip.GzipFile(filename='',fileobj=raw,mode='wb',mtime=0) as compressed, tarfile.open(fileobj=compressed,mode='w') as tar:
        for p in files:
            if p not in media:tar.add(p,arcname=str(p.relative_to(library)),recursive=False)
    sha=store.digest(archive);obj=store.upload(archive,sha,job)
    emit('verify','恢复并核对台词、讲解和缩略图…')
    recovered=store.verify(obj,job)
    with tempfile.TemporaryDirectory(dir=job) as td:
        with tarfile.open(recovered) as tar:extract_metadata(tar,td)
        for row in metadata:
            if store.digest(pathlib.Path(td)/row['path'])!=row['sha256']:raise RuntimeError('学习资料恢复校验失败。')
    recovered.unlink();obj['verified']=True
    full=dict(schemaVersion=1,repository=store.REPO,packageID=data['id'],packageSHA256=manifest_sha,metadata=obj,files=rows,metadataFiles=metadata,videos=videos,packageModifiedNS={data['id']:mtime.st_mtime_ns})
    store.atomic(job/'recovery-index.json',full);index=store.upload(job/'recovery-index.json',store.digest(job/'recovery-index.json'),job);store.verify(index,job).unlink();index['verified']=True
    receipt={k:v for k,v in full.items() if k not in ('files','metadataFiles')};receipt.update(recovery=index,verifiedAt=now(),objects=list(state['objects'].values()))
    if store.digest(path)!=manifest_sha:raise RuntimeError('片段资料在备份时发生变化，请重试；原资料已保留。')
    store.atomic(job/'receipt.json',receipt);store.atomic(job/'preview-videos.json',videos)
    emit('prepared','素材与学习资料已恢复校验，正在验证播放。',package=str(path))
def get_catalog(allow_create=False):
    import hashlib
    endpoint='repos/'+store.REPO+'/contents/catalog.json'
    for _ in range(3):
        try:response=store.api(endpoint)
        except subprocess.CalledProcessError as error:
            # A fresh, initialized private repository has no catalog yet. Never
            # treat an auth error, timeout or malformed catalog as empty.
            if allow_create and b'HTTP 404' in (error.stderr or b''):
                return dict(schemaVersion=1,repository=store.REPO,videos=[],increments=[]),None
            raise
        if response.get('encoding')=='base64':
            raw=base64.b64decode(response['content'])
        else:
            raw=store.run(['gh','api',endpoint,'-H','Accept: application/vnd.github.raw+json'])
        if hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()!=response['sha']:continue
        catalog=json.loads(raw);require_destination(catalog)
        if catalog.get('schemaVersion')!=1 or not isinstance(catalog.get('videos'),list):
            raise RuntimeError('云端备份索引无效。')
        for video in catalog['videos']:require_destination(video)
        return catalog,response['sha']
    raise RuntimeError('云端索引正在更新，请稍后继续。')
def merge(catalog,receipt):
    # Preserve every existing package and increment, including concurrent uploads.
    result=copy.deepcopy(catalog);byid={v['videoID']:v for v in result['videos']}
    for video in receipt['videos']:
        old=byid.get(video['videoID'])
        if old and old['sha256']!=video['sha256']:raise RuntimeError('同一片段的云端素材发生冲突。')
        byid[video['videoID']]=copy.deepcopy(video)
    result['videos']=list(byid.values());increments=list(result.get('increments',[]))
    key=(receipt['packageID'],receipt['packageSHA256'])
    increments=[r for r in increments if (r['packageID'],r['packageSHA256'])!=key]
    increments.append(copy.deepcopy({k:v for k,v in receipt.items() if k!='objects'}))
    result.update(increments=increments,revision='import-'+receipt['packageID'],createdAt=now())
    return result
def publish(job,library):
    check(job,library);path,data=package(job,library);receipt=read(job/'receipt.json');proof=read(job/'native-proof.json')
    require_destination(receipt)
    for obj in receipt['videos']+[receipt['metadata'],receipt['recovery']]:require_destination(obj)
    if proof.get('packageID')!=data['id'] or proof.get('sha256')!=receipt['videos'][0]['sha256'] or not proof.get('nativeAVPlayerVerified'):raise RuntimeError('尚未完成原生播放验收。')
    if store.digest(path)!=receipt['packageSHA256']:raise RuntimeError('片段已修改，请重新备份。')
    target=library.parent/'Archive'
    for attempt in range(3):
        catalog,revision=get_catalog(allow_create=not (target/'catalog.json').exists())
        new=merge(catalog,receipt)
        body=dict(message='Add verified learning package '+data['id'],content=base64.b64encode(json.dumps(new,ensure_ascii=False).encode()).decode())
        if revision:body['sha']=revision
        try:
            store.run(['gh','api','--method','PUT','repos/'+store.REPO+'/contents/catalog.json','--input','-'],input=json.dumps(body).encode());break
        except subprocess.CalledProcessError as e:
            if b'HTTP 409' not in (e.stderr or b'') or attempt==2:raise
    new,_=get_catalog()
    require_published(new,receipt)
    target.mkdir(exist_ok=True)
    store.atomic(target/'catalog.json',new);store.atomic(target/'remote-videos.json',new['videos'])
    # Build only this package's list; external source is a separate explicit option.
    owned=[file_row(p) for p in path.parent.iterdir() if p.is_file() and not p.is_symlink() and bulk(p)]
    source=pathlib.Path(read(job/'task.json')['source'])
    external=None
    if source.exists() and not source.is_symlink() and source.resolve()==source and library not in source.parents and source.parent!=path.parent and store.digest(source)==data['sourceSHA256']:external=file_row(source)
    plan=dict(packageID=data['id'],packageSHA256=receipt['packageSHA256'],owned=owned,external=external,createdAt=now())
    store.atomic(job/'cleanup-plan.json',plan)
    emit('archived','解析、备份与验收完成。',package=str(path),plan=str(job/'cleanup-plan.json'))
def require_published(catalog,receipt):
    require_destination(receipt)
    expected={k:v for k,v in receipt.items() if k!='objects'}
    if expected not in catalog.get('increments',[]) or any(v not in catalog['videos'] for v in receipt['videos']):
        raise RuntimeError('云端验收记录不匹配，已保留本地文件。')
def estimated(rows):
    groups=collections.defaultdict(list)
    for row in rows:groups[(row['device'],row['inode'])].append(row)
    return sum(r[0]['allocatedBytes'] for r in groups.values() if len(r)==r[0]['links'])
def cleanup(job,library,confirmation,include_source):
    check(job,library);planpath=job/'cleanup-plan.json'
    if store.digest(planpath)!=confirmation:raise RuntimeError('清理清单已变化，请重新确认。')
    plan=read(planpath);path,data=package(job,library);receipt=read(job/'receipt.json')
    if (job/'cleanup-result.json').exists():
        emit('cleaned','这批本地副本已清理。',freedBytes=read(job/'cleanup-result.json')['freedBytes']);return
    if store.digest(path)!=plan['packageSHA256']:raise RuntimeError('片段已修改，请先重新备份。')
    catalog,_=get_catalog()
    if receipt['packageID']!=data['id'] or receipt['packageSHA256']!=plan['packageSHA256']:raise RuntimeError('备份记录已变化。')
    require_published(catalog,receipt)
    for obj in receipt['objects']:remote_object(obj)
    remote_object(receipt['metadata']);remote_object(receipt['recovery'])
    rows=list(plan['owned'])
    if include_source and plan['external']:rows.append(plan['external'])
    verified={obj['sha256'] for obj in receipt['objects'] if obj.get('verified')}
    if any(row['sha256'] not in verified for row in rows):
        raise RuntimeError('清理范围含未验收文件，已保留本地文件。')
    progress_path=job/'cleanup-progress.json'
    progress=read(progress_path) if progress_path.exists() else dict(planSHA256=confirmation,includeSource=include_source,intended=[],deleted=[],beforeFreeBytes=shutil.disk_usage(library).free)
    if progress['planSHA256']!=confirmation or progress.get('includeSource',False)!=include_source:raise RuntimeError('清理已经开始，请沿用上次确认的范围。')
    for row in rows:
        p=pathlib.Path(row['path'])
        if not p.exists() and str(p) in progress['intended']:continue
        if p.resolve()!=p or p.is_symlink() or (p.parent==path.parent and not bulk(p)) or (p.parent!=path.parent and (not include_source or row!=plan['external'])):raise RuntimeError('清理路径不在确认范围。')
        current=file_row(p)
        if any(current[k]!=row[k] for k in ('device','inode','bytes','mtimeNS','sha256')):raise RuntimeError('本地文件已变化，请保留文件并重新备份。')
    selected={r['path'] for r in rows}
    retained=job/'retained-before-cleanup.json'
    if retained.exists():protected=read(retained)
    else:
        protected={str(p):store.digest(p) for p in path.parent.rglob('*') if p.is_file() and str(p) not in selected};store.atomic(retained,protected)
    parents={pathlib.Path(r['path']).parent for r in rows};times={p:(p.stat().st_atime_ns,p.stat().st_mtime_ns) for p in parents}
    before=progress['beforeFreeBytes'];deleted=list(progress['deleted'])
    store.atomic(job/'cleanup-authorized.json',dict(planSHA256=confirmation,includeSource=include_source,confirmedAt=now()))
    try:
        for row in rows:
            p=pathlib.Path(row['path'])
            if not p.exists() and str(p) in progress['intended']:
                if str(p) not in deleted:deleted.append(str(p))
                continue
            st=p.stat()
            if (st.st_ino,st.st_dev,st.st_size,st.st_mtime_ns)!=(row['inode'],row['device'],row['bytes'],row['mtimeNS']):raise RuntimeError('文件在清理时发生变化，已停止。')
            if str(p) not in progress['intended']:progress['intended'].append(str(p))
            store.atomic(progress_path,progress)
            p.unlink();deleted.append(str(p));progress['deleted']=deleted;store.atomic(progress_path,progress)
    finally:
        for p,ts in times.items():os.utime(p,ns=ts)
    if any(not pathlib.Path(p).exists() or store.digest(pathlib.Path(p))!=sha for p,sha in protected.items()):raise RuntimeError('保留资料检查失败，请检查任务记录。')
    store.run(['/bin/sync']);time.sleep(1);after=shutil.disk_usage(library).free
    result=dict(deleted=deleted,protectedFilesUnchanged=True,freedBytes=after-before,beforeFreeBytes=before,afterFreeBytes=after,completedAt=now())
    store.atomic(job/'cleanup-result.json',result);emit('cleaned','本地媒体已清理，解析资料和缩略图已保留。',freedBytes=result['freedBytes'])
def stop(*_):raise KeyboardInterrupt()
if __name__=='__main__':
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    p=argparse.ArgumentParser();p.add_argument('action',choices=['check','prepare','publish','cleanup']);p.add_argument('--job',required=True);p.add_argument('--library',required=True);p.add_argument('--confirm');p.add_argument('--include-source',action='store_true');args=p.parse_args()
    job=pathlib.Path(args.job).resolve();library=pathlib.Path(args.library).resolve();job.mkdir(parents=True,exist_ok=True)
    try:
        with (job/'worker.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            if args.action=='check':check(job,library);emit('checked','私有备份连接正常。')
            elif args.action=='prepare':prepare(job,library)
            elif args.action=='publish':publish(job,library)
            else:cleanup(job,library,args.confirm,args.include_source)
    except KeyboardInterrupt:emit('cancelled','已停止；已完成的步骤保留，可继续。');sys.exit(130)
    except Exception as e:
        import traceback
        trace=traceback.extract_tb(e.__traceback__)
        try:store.atomic(job/'last-error.json',dict(action=args.action,type=type(e).__name__,file=pathlib.Path(trace[-1].filename).name if trace else '',line=trace[-1].lineno if trace else 0,at=now()))
        except Exception:pass
        message=str(e) if isinstance(e,RuntimeError) else '私有备份连接失败，请检查 GitHub 登录和网络后继续。' if args.action=='check' else '此步骤未完成，资料已保留，请重试。'
        emit('failed',message);sys.exit(1)
