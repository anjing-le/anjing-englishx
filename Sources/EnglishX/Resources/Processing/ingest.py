#!/usr/bin/env python3
"""Local EnglishX job: normalized video -> ASR/DTW -> Agent notes -> atomic library package."""
import concurrent.futures
import fcntl
import argparse, hashlib, json, math, os, pathlib, re, shutil, signal, subprocess, sys, time, types, urllib.request, uuid
sys.dont_write_bytecode = True
import agent_provider
MODEL_URL = 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.en.bin'
MODEL_SHA = 'a03779c86df3323075f5e796cb2ce5029f00ec8869eee3fdfb897afe36c6d002'
ASR_VERSION='asr-v2.1'
MODEL_RECIPES={
    'ggml-base.en.bin':dict(name='base.en',sha=MODEL_SHA,url=MODEL_URL,size='148 MB'),
    'ggml-small.en.bin':dict(name='small.en',sha='c6138d6d58ecc8322097e0f987c32f1be8bb0a18532a3f88f734d1bbf9c41e5d',url='https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.en.bin',size='488 MB')}
WORK_VOCABULARY={
 'whiplash':'Andrew Neiman, Terence Fletcher, Nicole, Jim Neiman, Uncle Frank, Aunt Emma, Travis, Dustin, Ryan Connelly, Charlie Parker, Jo Jones, Lennon and McCartney, cymbal, Model UN, Carleton, Lincoln Center',
 'breaking bad':'Heisenberg, Walter White, Skyler White, Jesse Pinkman, Hank Schrader, Mike Ehrmantraut, Saul Goodman, Declan, methylamine, methamphetamine, P2P',
 'better call saul':'Saul Goodman, Jimmy McGill, Kim Wexler, Chuck McGill, Mike Ehrmantraut, Kristy Esposito, Howard Hamlin, Stacey Ehrmantraut',
 'game of thrones':'Tyrion Lannister, Jon Snow, Ygritte, Daenerys Targaryen, Petyr Baelish, Varys, Winterfell',
 'harry potter':'Harry Potter, Hermione Granger, Ron Weasley, Wingardium Leviosa, Hogwarts, Dumbledore',
 'sherlock':'Sherlock Holmes, John Watson, Moriarty, sociopath',
 'shawshank':'Andy Dufresne, Red, Zihuatanejo, Shawshank',
 'forrest gump':'Forrest Gump, Jenny, Lieutenant Dan, Bubba',
 'godfather':'Vito Corleone, Michael Corleone, Don Corleone',
 'friends':'Ross, Rachel, Monica, Chandler, Joey, Phoebe, Unagi',
 'big bang theory':'Sheldon, Leonard, Penny, Howard, Raj, Cooper',
 'star wars':'Darth Vader, Luke Skywalker, Obi-Wan Kenobi, Jedi',
 'pirates of the caribbean':'Jack Sparrow, Elizabeth Swann, Will Turner',
 'interstellar':'Cooper, Murph, Murphy, NASA, Apollo, Brand',
 'the social network':'Mark Zuckerberg, Eduardo Saverin, Sean Parker, Harvard, Facebook',
 'the kings speech':'Bertie, King George VI, Lionel Logue, Elizabeth',
 'the devil wears prada':'Miranda Priestly, Andy Sachs, Nigel, cerulean',
 'braveheart':'William Wallace, Robert the Bruce, Scotland',
 'the help':'Aibileen Clark, Minny Jackson, Mae Mobley',
 'rocky balboa':'Rocky Balboa, Robert Balboa',
 'the avengers':'Tony Stark, Steve Rogers, Natasha Romanoff, Thor, Bruce Banner, Jarvis, S.H.I.E.L.D.',
 'lincoln (2012':'Abraham Lincoln, William Seward, Thaddeus Stevens, Thirteenth Amendment',
 'counter-strike':'ropz, NiKo, sh1ro, donk, jL, s1mple, Stewie2K, FaZe, Spirit, NAVI, G2, Inferno, Vertigo, Mirage, Happy, dupreeh, cajunb, device, kennyS, Snax, GuardiaN, coldzera, EnVyUs, TSM',
}
WORK_ALIASES={'绝命毒师':'breaking bad','风骚律师':'better call saul','权力的游戏':'game of thrones','哈利波特':'harry potter','神探夏洛克':'sherlock','肖申克':'shawshank','阿甘':'forrest gump','教父':'godfather','老友记':'friends','生活大爆炸':'big bang theory','星球大战':'star wars','加勒比海盗':'pirates of the caribbean','星际穿越':'interstellar','社交网络':'the social network','穿普拉达':'the devil wears prada','勇敢的心':'braveheart','cs2':'counter-strike','cs:go':'counter-strike','反恐精英':'counter-strike'}
def recognition_vocabulary(work_hint):
    folded=work_hint.casefold()
    keys={canonical for alias,canonical in WORK_ALIASES.items() if alias in folded}
    return ', '.join(v for key,v in WORK_VOCABULARY.items() if key in folded or key in keys)[:900]
def model_recipe(path):
    if path.name not in MODEL_RECIPES:raise RuntimeError('不支持的本地听写模型文件名。')
    return MODEL_RECIPES[path.name]
PROMPT_PATH = pathlib.Path(__file__).with_name('teaching-prompt.md')
PROMPT_TEXT = PROMPT_PATH.read_text(encoding='utf-8')
PROMPT_SHA = hashlib.sha256(PROMPT_TEXT.encode()).hexdigest()
PROMPT_VERSION = 'teaching-v3'
ROLE_PROMPT_PATH = pathlib.Path(__file__).with_name('character-prompt.md')
ROLE_PROMPT_TEXT = ROLE_PROMPT_PATH.read_text(encoding='utf-8')
ROLE_PROMPT_SHA = hashlib.sha256(ROLE_PROMPT_TEXT.encode()).hexdigest()
ROLE_PROMPT_VERSION = 'characters-v2'
IMPORT_VERSION = 'complete-import-v1'
from sentence_translations import PROMPT_SHA as SENTENCE_PROMPT_SHA
from translation_alignment import PROMPT_SHA as TRANSLATION_ALIGNMENT_PROMPT_SHA
LEARNING_PROMPT_SHA = hashlib.sha256(pathlib.Path(__file__).with_name('library-learning-prompt.md').read_bytes()).hexdigest()
children = []
def emit(stage, **fields):
    print(json.dumps(dict(stage=stage, **fields), ensure_ascii=False), flush=True)
def digest(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1024*1024), b''): h.update(b)
    return h.hexdigest()
def tool(name):
    p = shutil.which(name)
    if not p:
        p = next((str(pathlib.Path(d)/name) for d in ['/opt/homebrew/bin','/usr/local/bin'] if os.access(str(pathlib.Path(d)/name),os.X_OK)),None)
    if not p: raise RuntimeError('缺少本地工具：'+name)
    return p
def run(args, log, timeout=300):
    with open(log, 'wb') as f:
        p = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=f, stderr=f)
        children.append(p)
        try:
            code=p.wait(timeout)
            if code: raise RuntimeError('音视频处理失败，详情保留在本地任务记录。')
        except subprocess.TimeoutExpired:
            p.kill();p.wait();raise RuntimeError('音视频处理超时。')
        finally:
            if p.poll() is None: p.terminate()
            children.remove(p)
def ensure_model(path):
    recipe=model_recipe(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists() and digest(path)==recipe['sha']:return
    emit('model',message='准备本地听写模型 '+recipe['name']+'（约 '+recipe['size']+'）…')
    part=path.with_suffix('.'+uuid.uuid4().hex+'.download')
    try:
        with urllib.request.urlopen(recipe['url'],timeout=90) as response,open(part,'wb') as f:shutil.copyfileobj(response,f)
        if digest(part)!=recipe['sha']:raise RuntimeError('语音模型校验失败，没有启用。')
        os.replace(part,path)
    finally:
        if part.exists():part.unlink()
def read_asr(path):
    # whisper.cpp may write UTF-8 split across individual BPE token strings.
    # Preserve their original bytes until word assembly; never replace spoken text.
    return json.loads(path.read_bytes().decode('utf-8','surrogateescape'))

def is_non_speech(text):
    text=text.strip()
    if text and all(c in '♪♫♬♩ ' for c in text):return True
    if not ((text.startswith('[') and text.endswith(']')) or (text.startswith('(') and text.endswith(')'))):return False
    return bool(re.search(r'blank_audio|music|applause|silence|laugh|scream|sob|crying|knock|thunder|rumbl|phone|ringing|rings|chuckl|sigh|gasp|breath|groan|cheer|cough|bark|gunshot|explosion|footstep|squeak|sobbing',text,re.I))

def aligned_segments(raw,duration,_token_times=False):
    """Whisper attention-DTW token anchors -> whitespace words; never ask the LLM for time."""
    segments=[]
    for original in raw.get('transcription',[]):
        if is_non_speech(original.get('text','')):continue
        tokens=[t for t in original.get('tokens',[]) if not t['text'].startswith('[_')]
        groups=[]
        for t in tokens:
            text=t['text']
            if not text: continue
            if not groups or text[0].isspace(): groups.append({'text':text.lstrip(),'anchors':[],'probabilities':[],'tokenIntervals':[]})
            else: groups[-1]['text']+=text
            if re.search(r'[A-Za-z0-9]',text):
                if t.get('t_dtw',-1)<0: raise RuntimeError('DTW 没有返回有效时间，不能用估算字数替代。')
                groups[-1]['anchors'].append(t['t_dtw']/100.0)
                groups[-1]['probabilities'].append(t.get('p',0))
                groups[-1]['tokenIntervals'].append(t.get('offsets',{}))
        groups=[g for g in groups if g['text'].strip() and g['anchors']]
        if not groups: continue
        words=[]
        for i,g in enumerate(groups):
            try:g['text']=g['text'].encode('utf-8','surrogateescape').decode('utf-8')
            except UnicodeError:raise RuntimeError('听写词的编码不完整，原始结果已保留，需重新核对。')
            first,last=g['anchors'][0],g['anchors'][-1]
            prev=groups[i-1]['anchors'][-1] if i else first-.12
            nxt=groups[i+1]['anchors'][0] if i+1<len(groups) else last+.20
            start=max(0,(prev+first)/2)
            end=min(duration,(last+nxt)/2)
            if _token_times:
                intervals=g['tokenIntervals']
                if any(not isinstance(t.get('from'),(int,float)) or not isinstance(t.get('to'),(int,float)) or not (math.isfinite(t['from']) and math.isfinite(t['to']) and 0<=t['from']<t['to']) for t in intervals):
                    raise RuntimeError('ASR 自带词时也无效，不能用字数猜测时间。')
                start=max(0,intervals[0]['from']/1000);end=min(duration,intervals[-1]['to']/1000)
            if words: start=max(start,words[-1]['end'])
            if not (math.isfinite(start) and math.isfinite(end) and end>start):
                if not _token_times:return aligned_segments(raw,duration,_token_times=True)
                raise RuntimeError('发现无法形成有效词边界的对齐结果，需核对后重试。')
            words.append(dict(id='s%d-w%d'%(len(segments),i),text=g['text'],start=round(start,4),end=round(end,4),
                              asrProbability=min(g['probabilities']),alignmentStatus='asr-token-estimate-needs-review' if _token_times else 'automatic-needs-review'))
        segments.append(dict(id=len(segments),speaker='未标注',text=' '.join(w['text'] for w in words),
                             start=words[0]['start'],end=words[-1]['end'],words=words))
    if not segments: raise RuntimeError('没有识别到可用对白。')
    return segments

def structured_reply(messages):
    # Completed items are authoritative. Never concatenate commentary or streaming deltas into JSON.
    candidates=[m for m in messages if m.get('phase')=='final_answer']
    if not candidates:candidates=[m for m in messages if m.get('phase') is None]
    if not candidates:raise RuntimeError('Codex 未返回最终分析结果，没有入库。')
    try:result=agent_provider.strict_json(candidates[-1].get('text',''))
    except (ValueError,TypeError):raise RuntimeError('Codex 最终分析不是完整 JSON，结果已保留，没有入库。')
    if not isinstance(result,dict):raise RuntimeError('Codex 最终分析格式不正确，没有入库。')
    return result

def codex_json(codex,effort,folder,instructions,inputs,schema,response_name):
    # Preserve the old call shape for offline maintenance and cached-response readers.
    if isinstance(codex,agent_provider.Agent) and codex.provider=='command':
        return agent_provider.generate(codex,effort,folder,instructions,inputs,schema,response_name,children)
    # Retry only an initialization failure before a generation turn exists.
    for attempt in range(5):
        try:return _codex_json(codex,effort,folder,instructions,inputs,schema,response_name)
        except RuntimeError as error:
            if 'account/read' not in str(error) or attempt==4:raise
            time.sleep(min(60,5*(2**attempt)))

def _codex_json(codex,effort,folder,instructions,inputs,schema,response_name):
    agent=codex if isinstance(codex,agent_provider.Agent) else agent_provider.Agent(executable=codex)
    with agent_provider.codex_connection(agent,folder,children) as (request,receive):
        thread=request('thread/start',{'model':agent.model,'cwd':str(folder),'approvalPolicy':'never','sandbox':'read-only','ephemeral':True,
            'baseInstructions':agent_provider.BASE_INSTRUCTIONS,
            'developerInstructions':instructions})
        if thread.get('model')!=agent.model:raise RuntimeError('Codex 返回的模型与指定模型不一致。')
        turn=request('turn/start',{'threadId':thread['thread']['id'],'model':agent.model,'effort':effort,
            'input':inputs,'outputSchema':schema,'approvalPolicy':'never','sandboxPolicy':{'type':'readOnly','networkAccess':False}})
        turnid=turn['turn']['id'];messages={};deadline=time.monotonic()+360
        while True:
            message=receive(deadline)
            method=message.get('method');params=message.get('params',{})
            if method=='item/completed':
                item=params.get('item',{})
                if item.get('type')=='agentMessage':messages[item['id']]={k:item.get(k) for k in ['id','text','phase']}
            if method=='turn/completed' and params.get('turn',{}).get('id')==turnid:
                if params['turn'].get('status')!='completed':raise RuntimeError('Codex 分析未完成，没有入库。')
                break
            if 'id' in message and 'method' in message:
                raise RuntimeError('模型请求了不允许的工具操作，已停止。')
        (folder/(response_name+'.json')).write_text(json.dumps(list(messages.values()),ensure_ascii=False,indent=2))
        result=structured_reply(list(messages.values()))
        agent_provider.validate_output(result,schema)
        return result

def teaching_batches(segments,limit=80):
    if limit<1:raise ValueError('Batch size must be positive')
    batch=[]
    for segment in segments:
        for word in segment['words']:
            batch.append((segment,word))
            if len(batch)==limit:yield batch;batch=[]
    if batch:yield batch

def explain(codex,segments,effort,folder,concurrency=3):
    fields=['id','lemma','partOfSpeech','meaningZh','explanationZh','phrase']
    word_schema=object_schema({k:{'type':'string'} for k in fields})
    schema=object_schema({'words':{'type':'array','items':word_schema}})
    batches=list(teaching_batches(segments));notes={}
    positions={s['id']:i for i,s in enumerate(segments)}
    def explain_batch(index_batch):
        index,batch=index_batch
        emit('explain',message='生成逐词讲解 %d/%d…'%(index+1,len(batches)))
        source=[]
        for segment,word in batch:
            if not source or source[-1]['id']!=segment['id']:
                source.append(dict(id=segment['id'],text=segment['text'],words=[]))
            source[-1]['words'].append(dict(id=word['id'],text=word['text']))
        first=positions[batch[0][0]['id']];last=positions[batch[-1][0]['id']]
        context=[s['text'] for s in segments[max(0,first-2):min(len(segments),last+3)]]
        data=dict(task='按 EnglishX teaching-v3 合同仅解释本批 segments.words 中的词；context 只是前后文。保持词 ID 和顺序，不改原话。',context=context,segments=source)
        name='teaching-response' if len(batches)==1 else 'teaching-batch-%03d-response'%(index+1)
        result=codex_json(codex,effort,folder,PROMPT_TEXT,[dict(type='text',text=json.dumps(data,ensure_ascii=False))],schema,name)
        expected=[w['id'] for _,w in batch];rows=result.get('words',[]);ids=[w.get('id') for w in rows]
        if ids!=expected:raise RuntimeError('生成讲解与本批原词 ID 或顺序不一致，没有入库。')
        for row in rows:
            if any(not isinstance(row.get(k),str) or not row[k].strip() for k in fields[1:-1]):
                raise RuntimeError('讲解字段不完整，没有入库。')
        return rows
    pool=concurrent.futures.ThreadPoolExecutor(max_workers=min(concurrency,max(1,len(batches))))
    try:
        for rows in pool.map(explain_batch,enumerate(batches)):
            for row in rows:notes[row['id']]=row
    finally:
        pool.shutdown(wait=True,cancel_futures=True)
    if not notes:raise RuntimeError('没有可解释的对白词。')
    return notes

def object_schema(properties):
    return {'type':'object','properties':properties,'required':list(properties),'additionalProperties':False}

def frame_plan(segments,video_end=None):
    # Sample three instants per utterance where real video exists; audio-only tails have no picture evidence.
    return [dict(id='s%d-f%d'%(s['id'],i),segmentID=s['id'],time=round(s['start']+(s['end']-s['start'])*fraction,4))
            for s in segments for i,fraction in enumerate([.2,.5,.8])
            if video_end is None or round(s['start']+(s['end']-s['start'])*fraction,4)<video_end]

def character_batches(segments):
    return [segments[i:i+8] for i in range(0,len(segments),8)]

def merge_character_batch(accumulated,result):
    characters=accumulated['characters'];aliases={}
    def key(c):return (c['name'].strip().casefold(),c['work'].strip().casefold())
    previous_ids={c['id']:key(c) for c in characters}
    for c in result['characters']:
        if c['id'] in previous_ids and previous_ids[c['id']]!=key(c):raise RuntimeError('角色跨批次身份冲突，没有入库。')
        canonical=next((p for p in characters if key(p)==key(c)),None)
        if canonical is None:
            canonical=dict(c,id='c'+str(len(characters)+1));characters.append(canonical)
        aliases[c['id']]=canonical['id']
    for assignment in result['assignments']:
        accumulated['assignments'].append(dict(assignment,characterID=aliases[assignment['characterID']] if assignment['characterID'] else ''))
    return accumulated

def validate_characters(result,segments,frames):
    characters=result.get('characters',[]);assignments=result.get('assignments',[])
    ids=[c.get('id') for c in characters]
    if any(not isinstance(i,str) or not i.strip() for i in ids) or len(ids)!=len(set(ids)):
        raise RuntimeError('角色 ID 无效，没有入库。')
    for c in characters:
        if any(not isinstance(c.get(k),str) or not c[k].strip() for k in ['name','work','evidence']):
            raise RuntimeError('角色资料不完整，没有入库。')
    segment_ids=[a.get('segmentID') for a in assignments]
    if len(segment_ids)!=len(set(segment_ids)) or set(segment_ids)!={s['id'] for s in segments}:
        raise RuntimeError('角色分析与对白 ID 不一致，没有入库。')
    frame_map={f['id']:f['segmentID'] for f in frames}
    for a in assignments:
        if a.get('confidence') not in ['high','uncertain','unknown'] or not isinstance(a.get('evidence'),str) or not a['evidence'].strip():
            raise RuntimeError('角色分析缺少依据，没有入库。')
        references=a.get('frameIDs',[])
        if not isinstance(references,list) or any(not isinstance(i,str) or frame_map.get(i)!=a['segmentID'] for i in references):
            raise RuntimeError('角色分析引用了不对应的画面，没有入库。')
        if a.get('characterID') not in ['']+ids:
            raise RuntimeError('对白引用了不存在的角色，没有入库。')
        if a['confidence']=='high' and (not a['characterID'] or len(set(references))<2):
            raise RuntimeError('角色归属缺少连续画面依据，没有入库。')
    return result

def identify_characters(codex,segments,effort,folder,work_hint,source_name):
    probe=json.loads(subprocess.check_output([tool('ffprobe'),'-v','quiet','-select_streams','v:0',
        '-show_entries','stream=duration','-of','json',str(folder/'media.mp4')]))
    durations=[float(s['duration']) for s in probe.get('streams',[]) if s.get('duration') not in [None,'N/A']]
    video_end=max(0,min(durations)-0.1) if durations else None
    # Audio may outlast video. Missing pictures are no evidence of a speaker.
    frames=frame_plan(segments,video_end=video_end);directory=folder/'character-frames';directory.mkdir()
    for f in frames:
        run([tool('ffmpeg'),'-nostdin','-y','-ss',str(f['time']),'-i',str(folder/'media.mp4'),'-frames:v','1',
             '-vf','scale=640:640:force_original_aspect_ratio=decrease','-threads','1','-q:v','3',str(directory/(f['id']+'.jpg'))],directory/(f['id']+'.log'))
        if not (directory/(f['id']+'.jpg')).is_file():raise RuntimeError('无法提取角色分析画面，没有入库。')
    source=dict(workHint=work_hint,sourceFilename=source_name,
        segments=[{k:s[k] for k in ['id','text','start','end']} for s in segments],frames=frames)
    (folder/'character-input.json').write_text(json.dumps(source,ensure_ascii=False,indent=2))
    character=object_schema({k:{'type':'string'} for k in ['id','name','work','evidence']})
    assignment=object_schema(dict(segmentID={'type':'integer'},characterID={'type':'string'},
        confidence={'type':'string','enum':['high','uncertain','unknown']},evidence={'type':'string'},
        frameIDs={'type':'array','items':{'type':'string'}}))
    schema=object_schema(dict(characters={'type':'array','items':character},assignments={'type':'array','items':assignment}))
    result=dict(characters=[],assignments=[])
    batches=character_batches(segments)
    for index,batch in enumerate(batches):
        emit('characters',message='分析角色 %d/%d…'%(index+1,len(batches)))
        target_ids=[s['id'] for s in batch]
        batch_frames=[f for f in frames if f['segmentID'] in target_ids]
        batch_source=dict(source,targetSegmentIDs=target_ids,frames=batch_frames,knownCharacters=result['characters'])
        name='character-batch-%02d'%(index+1)
        (folder/(name+'-input.json')).write_text(json.dumps(batch_source,ensure_ascii=False,indent=2))
        inputs=[{'type':'text','text':json.dumps(batch_source,ensure_ascii=False)}]
        for f in batch_frames:
            inputs.extend([{'type':'text','text':'画面 '+f['id']+'，对应对白 '+str(f['segmentID'])+'，时间 '+str(f['time'])+' 秒。'},
                           {'type':'localImage','path':str(directory/(f['id']+'.jpg'))}])
        batch_result=validate_characters(codex_json(codex,effort,folder,ROLE_PROMPT_TEXT,inputs,schema,name+'-response'),batch,batch_frames)
        merge_character_batch(result,batch_result)
    validate_characters(result,segments,frames)
    (folder/'character-analysis.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    return result

def prepare_agent(agent,kind):
    # Catch missing binaries before downloading weights or transcribing the whole video.
    if agent.provider=='codex':
        agent.codex_path()
    else:
        report=agent_provider.check(agent,children)
        if kind=='fiction' and 'image' not in report['capabilities']:
            raise RuntimeError('影视角色分析需要支持图像的 Agent。演讲和解说可使用纯文本 Agent。')

def analyze_roles(agent,kind,segments,effort,folder,work_hint,source_name):
    if kind=='fiction':
        emit('characters',message='结合画面与对白分析剧中角色…')
        return identify_characters(agent,segments,effort,folder,work_hint,source_name)
    roles=dict(characters=[],assignments=[dict(segmentID=s['id'],characterID='',confidence='unknown',
        evidence='非虚构素材，不执行影视角色识别。',frameIDs=[]) for s in segments])
    (folder/'character-input.json').write_text(json.dumps(dict(workHint=work_hint,sourceFilename=source_name,frames=[]),ensure_ascii=False,indent=2))
    (folder/'character-analysis.json').write_text(json.dumps(roles,ensure_ascii=False,indent=2))
    return roles

def finish_learning(package,folder,codex,effort):
    import complete_learning
    api=types.SimpleNamespace(object_schema=object_schema,codex_json=codex_json,emit=emit,is_non_speech=is_non_speech)
    package = complete_learning.apply(package,folder,api,codex,effort)
    import sentence_translations
    package = sentence_translations.apply(package,folder,api,codex,effort)
    import translation_alignment
    return translation_alignment.apply(package,folder,api,codex,effort)

def read_attribution(source, explicit=None):
    sidecar=pathlib.Path(explicit).expanduser() if explicit is not None else source.with_suffix('.attribution.json')
    if explicit is None and not sidecar.exists():return None
    try:
        if not sidecar.is_file():raise ValueError()
        data=agent_provider.strict_json(sidecar.read_text(encoding='utf-8'))
    except (OSError,ValueError,RecursionError):
        raise RuntimeError('来源资料文件不存在或不是有效的 JSON，尚未开始加工。') from None
    required=['title','author','credit','source','license','licenseURL','modification']
    if not isinstance(data,dict) or any(not isinstance(data.get(k),str) for k in required):
        raise RuntimeError('来源资料字段不完整，尚未开始加工。')
    return data

def thumbnail(folder,segments):
    # Keep a local preview even without an archive. AVFoundation can fall back to the media itself.
    target=folder/'thumbnail.jpg'
    if target.is_file():return
    try:
        run([tool('ffmpeg'),'-nostdin','-y','-ss',str(segments[0]['start']),'-i',str(folder/'media.mp4'),
             '-frames:v','1','-vf','scale=320:320:force_original_aspect_ratio=decrease','-q:v','3',
             '-threads','1',str(target)],folder/'thumbnail.log',30)
    except (OSError,RuntimeError):
        target.unlink(missing_ok=True)

def _main(args):
    source=pathlib.Path(args.source).expanduser().resolve();root=pathlib.Path(args.library).expanduser().resolve()
    work_hint=args.work.strip()
    attribution=read_attribution(source,getattr(args,'attribution',None))
    kind=getattr(args,'kind','fiction')
    agent=agent_provider.load(args.library,getattr(args,'codex',None))
    model=pathlib.Path(args.model).expanduser();speech_recipe=model_recipe(model)
    vocabulary=recognition_vocabulary(work_hint)
    vocabulary_sha=hashlib.sha256(vocabulary.encode()).hexdigest()
    root.mkdir(parents=True,exist_ok=True)
    sha=digest(source)
    for existing in sorted(root.glob('*/clip.json'),key=lambda p:p.stat().st_mtime,reverse=True):
        try:
            cached=json.loads(existing.read_text())
            if not isinstance(cached,dict):continue
            if attribution is not None and cached.get('attribution')!=attribution:continue
            if getattr(args,'title',None) and cached.get('name')!=args.title:continue
            if (agent.matches(cached) and cached.get('sourceSHA256')==sha and cached.get('effort')==args.effort and cached.get('promptSHA256')==PROMPT_SHA
                and cached.get('characterPromptSHA256')==ROLE_PROMPT_SHA and cached.get('workHint','')==work_hint
                and cached.get('contentKind','fiction')==kind and cached.get('modelSHA256')==speech_recipe['sha']
                and cached.get('asrRecipeVersion')==ASR_VERSION and cached.get('asrVocabularySHA256')==vocabulary_sha
                and cached.get('processingRecipeVersion')==IMPORT_VERSION and cached.get('learningPromptSHA256')==LEARNING_PROMPT_SHA
                and cached.get('sentenceTranslationPromptSHA256')==SENTENCE_PROMPT_SHA
                and cached.get('translationAlignmentPromptSHA256')==TRANSLATION_ALIGNMENT_PROMPT_SHA):
                emit('completed',package=str(existing),message='已在片段库中，复用已有加工结果。');return
        except (ValueError,OSError):pass
    prepare_agent(agent,kind)
    ensure_model(model)
    reuse_path=pathlib.Path(args.reuse_package).resolve() if getattr(args,'reuse_package',None) else None
    reused=json.loads(reuse_path.read_text()) if reuse_path else None
    if reused and (reuse_path.parent.parent!=root or reused.get('sourceSHA256')!=sha):raise RuntimeError('复用素材与原视频不匹配。')
    reuse_hash=digest(reuse_path) if reuse_path else None
    job=uuid.uuid4().hex;folder=root/'.staging'/job;folder.mkdir(parents=True)
    emit('media',message='整理视频与音轨…')
    if reused:
        for old,new in [(source,folder/('original'+source.suffix.lower())),(reuse_path.parent/'media.mp4',folder/'media.mp4'),(reuse_path.parent/'audio.wav',folder/'audio.wav')]:
            os.link(old,new)
    else:
        shutil.copy2(source,folder/('original'+source.suffix.lower()))
        run([tool('ffmpeg'),'-nostdin','-y','-i',str(source),'-map','0:v:0','-map','0:a:0','-c:v','libx264','-preset','fast','-crf','20',
         '-c:a','aac','-b:a','128k','-af','aresample=async=1:first_pts=0','-movflags','+faststart',str(folder/'media.mp4')],folder/'normalize.log')
    probe=json.loads(subprocess.check_output([tool('ffprobe'),'-v','quiet','-show_format','-show_streams','-of','json',str(folder/'media.mp4')]))
    duration=float(probe['format']['duration'])
    if not reused:run([tool('ffmpeg'),'-nostdin','-y','-i',str(folder/'media.mp4'),'-vn','-ac','1','-ar','16000','-af','aresample=async=1:first_pts=0',
         '-c:a','pcm_s16le',str(folder/'audio.wav')],folder/'audio.log')
    emit('transcribe',message='识别实际对白，并计算音频 DTW 对齐…')
    run([tool('whisper-cli'),'-m',str(model),'-f',str(folder/'audio.wav'),'-l','en','-dtw',speech_recipe['name'],'-nfa','-ng','-ojf','-t','4','-of',str(folder/'asr')]+(['--prompt',vocabulary,'--carry-initial-prompt'] if vocabulary else []),folder/'asr.log',max(600,int(duration*2)))
    emit('align',message='将声学 token 时间合并为逐词时间…')
    raw=read_asr(folder/'asr.json')
    try:segments=aligned_segments(raw,duration)
    except RuntimeError:
        alignment_python=getattr(args,'aligner_python',None)
        installed_alignment=model.parent.parent/'Tools/alignment/bin/python'
        if not alignment_python and installed_alignment.is_file():alignment_python=str(installed_alignment)
        if not alignment_python:raise
        emit('align',message='DTW 词时无效，重新对齐本地音频…')
        run([alignment_python,str(pathlib.Path(__file__).with_name('align_audio.py')),'--audio',str(folder/'audio.wav'),
             '--asr',str(folder/'asr.json'),'--output',str(folder/'audio-aligned.json'),'--duration',str(duration),
             '--model-root',str(model.parent/'audio-align')],folder/'audio-alignment.log',max(600,int(duration*2)))
        segments=json.loads((folder/'audio-aligned.json').read_text())
    (folder/'aligned.json').write_text(json.dumps(segments,ensure_ascii=False,indent=2))
    thumbnail(folder,segments)
    roles=analyze_roles(agent,kind,segments,args.effort,folder,work_hint,source.name)
    character_map={c['id']:c for c in roles['characters']}
    for a in roles['assignments']:
        segment=segments[a['segmentID']]
        segment['characterAssignment']=dict(a,reviewStatus='needs-review')
        if a['confidence']=='high':
            segment['speaker']=character_map[a['characterID']]['name']
            segment['speakerID']=a['characterID']
    emit('explain',message='使用 '+agent.model+' 生成语境讲解…')
    notes=explain(agent,segments,args.effort,folder,getattr(args,'teaching_concurrency',3))
    for segment in segments:
        for word in segment['words']:word['analysis']=notes[word['id']]
    if attribution is None and reused:attribution=reused.get('attribution')
    if attribution is not None:
        (folder/'attribution.json').write_text(json.dumps(attribution,ensure_ascii=False,indent=2))
    package=dict(schemaVersion=1,id=job,name=args.title or source.stem,duration=duration,media='media.mp4',sourceSHA256=sha,
        sourceFilename=source.name,reviewStatus='needs-review',effort=args.effort,**agent.provenance(),
        alignmentMethod=('torchaudio WAV2VEC2_ASR_BASE_960H CTC audio-text alignment; automatic estimate, needs review' if any(w['alignmentStatus']=='wav2vec2-ctc-audio-alignment-needs-review' for s in segments for w in s['words']) else 'whisper.cpp '+speech_recipe['name']+' ASR token timestamps fallback after collapsed DTW anchors; automatic estimate, needs review' if any(w['alignmentStatus']=='asr-token-estimate-needs-review' for s in segments for w in s['words']) else 'whisper.cpp '+speech_recipe['name']+' attention-DTW token-anchor midpoint word boundaries; automatic estimate, needs review'),
        modelSHA256=speech_recipe['sha'],asrModel=speech_recipe['name'],asrRecipeVersion=ASR_VERSION,asrVocabulary=vocabulary,asrVocabularySHA256=vocabulary_sha,promptVersion=PROMPT_VERSION,promptSHA256=PROMPT_SHA,segments=segments,attribution=attribution,
        characterPromptVersion=ROLE_PROMPT_VERSION,characterPromptSHA256=ROLE_PROMPT_SHA,workHint=work_hint,
        characterAnalysis=roles,characterFrames=frames_manifest(folder),characterStatus='automatic-needs-review' if kind=='fiction' else 'not-applicable-nonfiction',contentKind=kind)
    provenance=folder/'audio-aligned.json.raw.json'
    if provenance.exists():package['alignmentProvenance']={k:v for k,v in json.loads(provenance.read_text()).items() if k!='segments'}
    # No playable package exists until every learning stage has succeeded.
    package=finish_learning(package,folder,agent,args.effort)
    package['processingRecipeVersion']=IMPORT_VERSION
    if reused:
        package.update(parentPackageID=reused['id'],sourceManifestSHA256=reuse_hash,sourceFilename=reused.get('sourceFilename',source.name),revisionSource='automatic-complete-reparse-v1')
        if digest(reuse_path)!=reuse_hash:raise RuntimeError('原片段已被修改，未发布重解析版本。')
    shutil.copy2(PROMPT_PATH,folder/'teaching-prompt.md')
    shutil.copy2(ROLE_PROMPT_PATH,folder/'character-prompt.md')
    (folder/'clip.json').write_text(json.dumps(package,ensure_ascii=False,indent=2))
    emit('save',message='保存片段、时间轴和讲解，标记为待核对…')
    destination=root/job;os.replace(folder,destination)
    emit('completed',package=str(destination/'clip.json'),message='已加入片段库 · 自动结果待核对')

def main(args):
    # Two batch queues may reach the same source. Serialize the cache check and
    # publication together, so the follower reuses the completed package.
    source=pathlib.Path(args.source).expanduser()
    if not source.is_file():return _main(args)
    locks=pathlib.Path(args.library).expanduser()/'.locks';locks.mkdir(parents=True,exist_ok=True)
    with (locks/(digest(source)+'.lock')).open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        return _main(args)

def frames_manifest(folder):
    return json.loads((folder/'character-input.json').read_text())['frames']

def stop(signum,frame):
    # Stop active worker calls before waiting for thread-pool shutdown.
    for child in tuple(children):
        if child.poll() is None:child.terminate()
    raise KeyboardInterrupt()
if __name__=='__main__':
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--library',required=True);p.add_argument('--model',required=True)
    p.add_argument('--attribution',help='Explicit attribution JSON instead of the adjacent .attribution.json')
    p.add_argument('--reuse-package',help='Reuse immutable media/audio from a matching local package');p.add_argument('--teaching-concurrency',type=int,choices=range(1,7),default=3);p.add_argument('--kind',choices=['fiction','commentary','speech'],default='fiction');p.add_argument('--aligner-python',help='Optional Python with torch, torchaudio and num2words for failed audio alignments');p.add_argument('--codex');p.add_argument('--effort',default='low');p.add_argument('--title');p.add_argument('--work',default='');args=p.parse_args()
    try:main(args)
    except KeyboardInterrupt:emit('cancelled',message='已停止，已有片段不受影响。');sys.exit(130)
    except Exception as e:emit('failed',message=str(e) if isinstance(e,RuntimeError) else '加工失败；任务中间文件已保留，未替换已有片段。');sys.exit(1)
    finally:
        for child in children:
            if child.poll() is None:child.terminate()
