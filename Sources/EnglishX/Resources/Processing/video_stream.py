#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""Loopback-only Range proxy. Credentials and expiring CDN URLs remain in memory."""
import argparse, hashlib, http.server, json, os, pathlib, re, secrets, subprocess, threading, time, urllib.request, urllib.error, urllib.parse

CHUNK = 2 * 1024 * 1024
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl): return None

class Store:
    def __init__(self, manifest, root, gh):
        self.m = manifest; self.gh = gh
        self.root = pathlib.Path(root); self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.lock = threading.Lock(); self.auth_lock=threading.RLock(); self.locks = {}; self.urls = {}
        self.parts = manifest.get('parts') or [dict(asset=manifest['asset'],offset=0,bytes=manifest['bytes'],sha256=manifest['sha256'])]
        offset=0
        for part in self.parts:
            if part['offset']!=offset or part['bytes']<=0:raise ValueError('视频分片索引不连续')
            offset+=part['bytes']
        if offset!=manifest['bytes']:raise ValueError('视频分片总长度错误')
        self.received = 0; self.requests = 0; self.hits = 0
        self.refresh(); self.stats()
        self.prune()
    def prune(self, keep=None, limit=2_000_000_000, ttl=86400):
        # Only app-owned streaming chunks, never originals or learning data.
        with self.lock:
            files=list(self.root.parent.glob('*/*.chunk'))
            rows=sorted(((p,p.stat()) for p in files if p.exists()),key=lambda x:x[1].st_mtime)
            total=sum(st.st_size for _,st in rows)
            for p,st in rows:
                if p==keep:continue
                if total>limit or time.time()-st.st_mtime>ttl:
                    try:p.unlink();p.with_suffix('.sha256').unlink(missing_ok=True);total-=st.st_size
                    except FileNotFoundError:pass
    def prefetch(self):
        # At most 8 MiB: MP4 header and tail (moov may be at the end).
        for index in dict.fromkeys([0,1,2,(self.m['bytes']-1)//CHUNK]):
            if index*CHUNK>=self.m['bytes']:continue
            try:self.chunk(index)
            except Exception:return
    def refresh(self):
        with self.auth_lock:
            metadata = json.loads(subprocess.check_output([self.gh, 'api', '--hostname', 'github.com', 'repos/'+self.m['repository']+'/releases/tags/'+self.m['tag']], stderr=subprocess.DEVNULL, timeout=30))
            self.assets={x['name']:x for x in metadata['assets']}
            for part in self.parts:
                asset=self.assets[part['asset']]
                if asset['size']!=part['bytes'] or asset.get('digest')!='sha256:'+part['sha256'] or asset['state']!='uploaded':raise ValueError('远端视频分片与索引不一致')
            self.urls={}
    def signed(self, name):
        with self.auth_lock:
            if name in self.urls:return self.urls[name]
            asset=self.assets[name]
            url=urllib.parse.urlsplit(asset['url'])
            if url.scheme!='https' or url.netloc!='api.github.com':raise ValueError('下载接口不是 GitHub。')
            token = subprocess.check_output([self.gh, 'auth', 'token', '--hostname', 'github.com'], stderr=subprocess.DEVNULL, timeout=15).decode().strip()
            request = urllib.request.Request(asset['url']+'?stream='+str(time.time_ns()), headers={'Accept':'application/octet-stream', 'Authorization':'Bearer '+token, 'User-Agent':'EnglishX-video-pilot'})
            try:
                response = urllib.request.build_opener(NoRedirect()).open(request, timeout=30)
                response.close(); raise ValueError('视频接口未返回下载跳转')
            except urllib.error.HTTPError as error:
                if error.code not in (301,302,303,307,308): raise
                url = error.headers['Location']
                if not url.startswith('https://'): raise ValueError('下载跳转不是 HTTPS')
                self.urls[name]=url;return url
            finally: token = None
    def download_range(self,start,end):
        output=[]
        for part in self.parts:
            first=max(start,part['offset']);last=min(end,part['offset']+part['bytes']-1)
            if first>last:continue
            a=first-part['offset'];b=last-part['offset']
            request=urllib.request.Request(self.signed(part['asset']),headers={'Range':'bytes=%d-%d'%(a,b),'User-Agent':'EnglishX-video-pilot'})
            with urllib.request.urlopen(request,timeout=40) as response:
                if response.status!=206 or response.headers.get('Content-Range')!='bytes %d-%d/%d'%(a,b,part['bytes']):raise ValueError('远端不支持准确的分段读取')
                data=response.read(b-a+2)
            if len(data)!=b-a+1:raise ValueError('视频分片下载不完整')
            output.append(data)
        data=b''.join(output)
        if len(data)!=end-start+1:raise ValueError('视频分片映射不完整')
        return data
    def chunk(self, index):
        with self.lock: lock = self.locks.setdefault(index, threading.Lock())
        with lock:
            start = index*CHUNK; end = min(start+CHUNK,self.m['bytes'])-1
            file = self.root / ('%06d.chunk'%index)
            # A matching chunk is accepted only with its separately recorded local digest.
            digest = file.with_suffix('.sha256')
            if file.exists() and digest.exists():
                data = file.read_bytes()
                if len(data)==end-start+1 and hashlib.sha256(data).hexdigest()==digest.read_text():
                    with self.lock: self.hits += 1
                    os.utime(file,None); self.stats(); return data
            for attempt in range(3):
                try:
                    data=self.download_range(start,end)
                    part=file.with_suffix('.part'); part.write_bytes(data); os.chmod(part,0o600); part.replace(file)
                    dpart=digest.with_suffix('.tmp'); dpart.write_text(hashlib.sha256(data).hexdigest()); os.chmod(dpart,0o600);dpart.replace(digest)
                    with self.lock: self.received+=len(data);self.requests+=1
                    os.utime(self.root,None); self.prune(keep=file); self.stats();return data
                except Exception:
                    if attempt==2: raise
                    with self.lock: self.refresh()
            raise RuntimeError('分段读取失败')
    def stats(self):
        # Only counters; never signed URLs, headers, cookies or credentials.
        with self.lock:
            stats={'networkBytes':self.received,'rangeRequests':self.requests,'cacheHits':self.hits,'updatedAt':time.time()}
            tmp=self.root/'stats.tmp';tmp.write_text(json.dumps(stats));tmp.replace(self.root/'stats.json')

def parse_range(value, size):
    if not value: return 0,size-1,False
    if not value.startswith('bytes=') or ',' in value: raise ValueError('unsupported range')
    first,last=value[6:].split('-',1)
    if not first:
        length=int(last)
        if length<=0: raise ValueError('invalid suffix')
        return max(0,size-length),size-1,True
    start=int(first);end=min(int(last) if last else size-1,size-1)
    if start<0 or start>=size or end<start: raise ValueError('invalid range')
    return start,end,True

def serve(manifest, root, gh):
    store=Store(manifest,root,gh);secret=secrets.token_urlsafe(32)
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version='HTTP/1.1'
        def log_message(self,*args): pass
        def do_HEAD(self): self.reply(False)
        def do_GET(self): self.reply(True)
        def reply(self,body):
            if self.path!='/'+secret+'/video.mp4': self.send_error(404);return
            try: start,end,partial=parse_range(self.headers.get('Range'),manifest['bytes'])
            except ValueError:
                self.send_response(416);self.send_header('Content-Range','bytes */%d'%manifest['bytes']);self.send_header('Content-Length','0');self.end_headers();return
            try:
                first=store.chunk(start//CHUNK) if body else None
                self.send_response(206 if partial else 200)
                self.send_header('Content-Type','video/mp4');self.send_header('Accept-Ranges','bytes')
                self.send_header('Content-Length',str(end-start+1));self.send_header('Cache-Control','no-store')
                if partial:self.send_header('Content-Range','bytes %d-%d/%d'%(start,end,manifest['bytes']))
                self.end_headers()
                if not body:return
                position=start
                while position<=end:
                    data=first if first is not None else store.chunk(position//CHUNK);first=None
                    offset=position%CHUNK;length=min(len(data)-offset,end-position+1)
                    self.wfile.write(data[offset:offset+length]);self.wfile.flush();position+=length
                store.stats()
            except (BrokenPipeError,ConnectionResetError): pass
            except Exception:
                # Headers may already have been sent: close instead of pretending an incomplete body succeeded.
                self.close_connection=True
                try:self.connection.shutdown(2)
                except OSError:pass
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
    print(json.dumps({'url':'http://127.0.0.1:%d/%s/video.mp4'%(server.server_port,secret)}),flush=True)
    threading.Thread(target=store.prefetch,daemon=True).start()
    server.serve_forever()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--manifest',required=True);p.add_argument('--video',required=True);p.add_argument('--cache',required=True);p.add_argument('--gh',required=True);p.add_argument('--repository');a=p.parse_args()
    try:
        manifest=next(x for x in json.loads(pathlib.Path(a.manifest).read_text()) if x['videoID']==a.video)
        from archive_config import repository,valid_repository,require_private
        repo=a.repository or repository(pathlib.Path(a.manifest).parent,reading=True)
        if not valid_repository(repo) or manifest['repository']!=repo or not re.fullmatch(r'object-[a-f0-9]{64}',manifest['tag']):
            raise ValueError('视频索引不属于指定仓库。')
        def api(endpoint):
            return json.loads(subprocess.check_output([a.gh,'api','--hostname','github.com',endpoint],stderr=subprocess.DEVNULL,timeout=15))
        require_private(repo,api)
        serve(manifest,a.cache,a.gh)
    except Exception:
        print(json.dumps({'error':'私有视频连接失败，请检查网络和 GitHub 登录后重试。'}),flush=True)
        raise SystemExit(1)
