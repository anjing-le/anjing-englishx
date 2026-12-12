#!/usr/bin/env python3
"""Private, resumable content-addressed archive. Never deletes library files."""
import hashlib, json, os, pathlib, shutil, subprocess, time

from archive_config import require_private

# A CLI worker handles just one private destination, selected in pipeline_archive.check.
REPO=None
LIMIT=1_900_000_000
def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(8*1024*1024),b''):h.update(b)
    return h.hexdigest()
children=[]
def run(argv,**kw):
    argv=list(argv)
    if argv[0]=='gh':
        kw['env']={**os.environ,'GH_HOST':'github.com','GH_PROMPT_DISABLED':'1'}
    if argv[0] in ('gh','ffmpeg','ffprobe'):
        resolved=shutil.which(argv[0]) or next((str(pathlib.Path(d)/argv[0]) for d in ('/opt/homebrew/bin','/usr/local/bin') if os.access(str(pathlib.Path(d)/argv[0]),os.X_OK)),None)
        if not resolved:raise RuntimeError('缺少本机工具：'+argv[0])
        argv[0]=resolved
    timeout=kw.pop('timeout',60 if len(argv)>1 and argv[1]=='api' else 1800);data=kw.pop('input',None)
    p=subprocess.Popen(argv,stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,**kw);children.append(p)
    try:
        out,error=p.communicate(input=data,timeout=timeout)
        if p.returncode:raise subprocess.CalledProcessError(p.returncode,argv,output=out,stderr=error)
        return out
    except BaseException:
        if p.poll() is None:p.terminate()
        try:p.wait(timeout=3)
        except subprocess.TimeoutExpired:p.kill();p.wait()
        raise
    finally:children.remove(p)
def gh(*args):return run(['gh',*args])
def api(path):return json.loads(gh('api',path))
def atomic(path,data):
    p=path.with_suffix('.tmp');p.write_text(json.dumps(data,ensure_ascii=False,indent=2));os.replace(p,path)
def release(tag):
    try:return api('repos/'+REPO+'/releases/tags/'+tag)
    except subprocess.CalledProcessError as error:
        if b'HTTP 404' not in (error.stderr or b''):raise
        gh('release','create',tag,'--repo',REPO,'--title',tag,'--notes','Private EnglishX immutable recovery archive.')
        return api('repos/'+REPO+'/releases/tags/'+tag)
def upload(path,sha,work):
    require_private(REPO,api)
    tag='object-'+sha;size=path.stat().st_size;parts=[];offset=0
    metadata=release(tag)
    with path.open('rb') as src:
        for index in range((size+LIMIT-1)//LIMIT):
            target=work/('part-%04d.bin'%index)
            with target.open('wb') as out:
                remaining=min(LIMIT,size-offset)
                while remaining:
                    data=src.read(min(8*1024*1024,remaining))
                    if not data:raise RuntimeError('Source truncated during upload')
                    out.write(data);remaining-=len(data)
            psha=digest(target);name='part-%04d-%s.bin'%(index,psha);remote=next((a for a in metadata['assets'] if a['name']==name),None)
            if remote is None:
                named=work/name;target.rename(named)
                try:gh('release','upload',tag,str(named),'--repo',REPO)
                finally:named.unlink(missing_ok=True)
                metadata=release(tag);remote=next(a for a in metadata['assets'] if a['name']==name)
            else:target.unlink()
            if remote['size']!=min(LIMIT,size-offset) or remote.get('digest')!='sha256:'+psha:raise RuntimeError('Remote digest mismatch')
            parts.append(dict(asset=name,offset=offset,bytes=remote['size'],sha256=psha));offset+=remote['size']
    return dict(repository=REPO,tag=tag,asset=parts[0]['asset'],bytes=size,sha256=sha,parts=parts)
def verify(obj,work,video=False):
    if not REPO or obj.get('repository')!=REPO:raise RuntimeError('备份仓库不匹配。')
    target=work/'recovered.bin'
    if not video and target.exists() and target.stat().st_size==obj['bytes'] and digest(target)==obj['sha256']:return target
    with target.open('wb') as out:
        for p in obj['parts']:
            part=work/'download.bin'
            for attempt in range(3):
                part.unlink(missing_ok=True)
                try:
                    run(['gh','release','download',obj['tag'],'--repo',REPO,'--pattern',p['asset'],'--output',str(part)])
                    break
                except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
                    if attempt==2:raise
                    time.sleep(2*(attempt+1))
            if part.stat().st_size!=p['bytes'] or digest(part)!=p['sha256']:raise RuntimeError('备份分片校验失败。')
            with part.open('rb') as f:
                for b in iter(lambda:f.read(8*1024*1024),b''):out.write(b)
            part.unlink()
    if target.stat().st_size!=obj['bytes'] or digest(target)!=obj['sha256']:raise RuntimeError('备份文件校验失败。')
    if video:
        info=json.loads(run(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(target)]))
        if not any(x['codec_type']=='video' for x in info['streams']):raise RuntimeError('备份视频校验失败。')
        duration=float(info['format']['duration'])
        for t in (0,duration/2,max(0,duration-2)):
            run(['ffmpeg','-v','error','-ss',str(t),'-i',str(target),'-frames:v','1','-f','null','-'])
    return target
