#!/usr/bin/env python3
"""Semantic phrases over overlapping word windows, independent of ASR cuts."""
import argparse, concurrent.futures, datetime, hashlib, json, os, pathlib, shutil, signal, uuid
import ingest

VERSION='semantic-phrases-v2'
PROMPT_PATH=pathlib.Path(__file__).with_name('semantic-phrases-prompt.md')
PROMPT=PROMPT_PATH.read_text()

def flatten(segments):
    result=[]
    for segment in segments:
        speaker=segment.get('speakerID') or segment.get('speaker','')
        if speaker in ['未标注','待确认']: speaker=''
        for word in segment['words']:
            result.append(dict(id=word['id'],text=word['text'],start=word['start'],end=word['end'],
                               segmentID=segment['id'],speaker=speaker,nonSpeech=ingest.is_non_speech(segment['text'])))
    return result

def windows(words,core_size=120,overlap=32):
    for start in range(0,len(words),core_size):
        yield words[start:start+core_size],words[max(0,start-overlap):start+core_size+overlap]

def validate(phrases,words,core=None):
    positions={w['id']:i for i,w in enumerate(words)};used=set()
    core_ids=None if core is None else {w['id'] for w in core}
    for phrase in phrases:
        ids=phrase.get('wordIDs',[])
        if not isinstance(ids,list) or len(ids)<2 or any(x not in positions or x in used for x in ids): raise RuntimeError('短语范围无效、重复或重叠。')
        indices=[positions[x] for x in ids]
        if indices!=list(range(indices[0],indices[0]+len(ids))): raise RuntimeError('短语跳过或倒置了原词。')
        if core_ids is not None and ids[0] not in core_ids: raise RuntimeError('短语起点不属于本批负责范围。')
        selected=[words[i] for i in indices]
        if any(w['nonSpeech'] for w in selected) or len({w['speaker'] for w in selected if w['speaker']})>1: raise RuntimeError('短语跨越音乐标注或明确换人。')
        if any(b['start']-a['end']>3 for a,b in zip(selected,selected[1:])): raise RuntimeError('短语跨越超过三秒的停顿。')
        if any(not isinstance(phrase.get(k),str) or not phrase[k].strip() for k in ['meaningZh','explanationZh']): raise RuntimeError('短语讲解缺失。')
        for key in ['ipaUK','ipaUS']:
            value=phrase.get(key)
            if not isinstance(value,str) or len(value)>200 or any('\u4e00'<=c<='\u9fff' or c in '\n\r<>/' for c in value): raise RuntimeError('参考 IPA 无效。')
        used.update(ids)
    return phrases

def reconcile(phrases,words):
    positions={w['id']:i for i,w in enumerate(words)};chosen=[]
    for phrase in sorted(phrases,key=lambda p:(positions[p['wordIDs'][0]],-len(p['wordIDs']))):
        ids=set(phrase['wordIDs']);overlaps=[u for u in chosen if ids.intersection(u['wordIDs'])]
        if any(ids.issubset(set(u['wordIDs'])) for u in overlaps):continue
        if overlaps:
            if not all(set(u['wordIDs']).issubset(ids) for u in overlaps):raise RuntimeError('窗口边界部分重叠，未发布。')
            chosen=[u for u in chosen if u not in overlaps]
        chosen.append(phrase)
    validate(chosen,words)
    for p in chosen:p['text']=' '.join(words[positions[x]]['text'] for x in p['wordIDs']).strip(' .,!?;:\"')
    return chosen


def main(args):
    agent=ingest.agent_provider.load(args.library,args.codex)
    ingest.prepare_agent(agent,'speech')
    source=pathlib.Path(args.package).resolve();parent=json.loads(source.read_text());base_sha=ingest.digest(source)
    words=flatten(parent['segments']);groups=list(windows(words))
    work=pathlib.Path(args.work).resolve();work.mkdir(parents=True,exist_ok=True)
    signature=hashlib.sha256((base_sha+PROMPT+agent.fingerprint).encode()).hexdigest();state=work/'input-signature.txt'
    if state.exists() and state.read_text()!=signature: raise RuntimeError('工作目录对应其他输入或规则。')
    state.write_text(signature)
    old=[u for s in parent['segments'] for u in s.get('learningUnits',[])]+parent.get('learningUnits',[])
    item=ingest.object_schema({'wordIDs':{'type':'array','items':{'type':'string'}},**{k:{'type':'string'} for k in ['meaningZh','explanationZh','ipaUK','ipaUS']}})
    schema=ingest.object_schema({'phrases':{'type':'array','items':item}})
    def process(pair):
        index,(core,window)=pair;path=work/('window-%03d.json'%index)
        if path.exists():return validate(json.loads(path.read_text())['phrases'],window,core)
        ids={w['id'] for w in window}
        data=dict(coreWordIDs=[w['id'] for w in core],window=[dict(id=w['id'],text=w['text'],segmentID=w['segmentID'],speaker=w['speaker'],nonSpeech=w['nonSpeech'],gapBefore=round(max(0,w['start']-window[i-1]['end']),3) if i else 0) for i,w in enumerate(window)],existingCandidates=[u for u in old if all(x in ids for x in u['wordIDs'])])
        (work/('window-%03d-input.json'%index)).write_text(json.dumps(data,ensure_ascii=False,indent=2))
        error=None
        for attempt in range(3):
            name='window-%03d-response'%index+('-retry%d'%attempt if attempt else '')
            raw=work/(name+'.json')
            instructions=PROMPT+ ('\n上次校验错误：'+str(error)+' 重新输出合法完整本批。' if error else '')
            result=ingest.structured_reply(json.loads(raw.read_text())) if raw.exists() else ingest.codex_json(agent,'low',work,instructions,[dict(type='text',text=json.dumps(data,ensure_ascii=False))],schema,name)
            try:validate(result['phrases'],window,core);break
            except RuntimeError as failure:error=failure;(work/(name+'-validation.txt')).write_text(str(error))
        else:raise error
        path.write_text(json.dumps(result,ensure_ascii=False,indent=2));ingest.emit('phrases',message='连续语义窗口 %d/%d 完成'%(index+1,len(groups)))
        return result['phrases']
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool: results=list(pool.map(process,enumerate(groups)))
    phrases=[p for batch in results for p in batch]
    # Boundary candidates may overlap. Prefer the enclosing complete expression
    # when it contains a shorter span; reject conflicting partial overlaps.
    positions={w['id']:i for i,w in enumerate(words)}
    chosen=[]
    for phrase in sorted(phrases,key=lambda p:(positions[p['wordIDs'][0]],-len(p['wordIDs']))):
        ids=set(phrase['wordIDs']);overlaps=[u for u in chosen if ids.intersection(u['wordIDs'])]
        if any(ids.issubset(set(u['wordIDs'])) for u in overlaps):continue
        if overlaps:
            if not all(set(u['wordIDs']).issubset(ids) for u in overlaps): raise RuntimeError('窗口边缘短语部分重叠，未发布，需重新核对。')
            chosen=[u for u in chosen if u not in overlaps]
        chosen.append(phrase)
    validate(chosen,words)
    for phrase in chosen:phrase['text']=' '.join(words[positions[x]]['text'] for x in phrase['wordIDs']).strip(' .,!?;:\"')
    for segment in parent['segments']:segment.pop('learningUnits',None)
    parent['learningUnits']=chosen
    job=uuid.uuid4().hex;root=pathlib.Path(args.library).expanduser().resolve();folder=root/'.staging'/job;folder.parent.mkdir(parents=True,exist_ok=True)
    shutil.copytree(source.parent,folder)
    parent.update(id=job,learningAgent=agent.provenance(),parentPackageID=parent['id'],sourceManifestSHA256=base_sha,revisionSource='automatic-semantic-phrases-v2',learningRecipeVersion=VERSION,learningPromptSHA256=hashlib.sha256(PROMPT.encode()).hexdigest(),reviewStatus='needs-review',revisedAt=datetime.datetime.now(datetime.timezone.utc).isoformat())
    (folder/'clip.json').write_text(json.dumps(parent,ensure_ascii=False,indent=2));shutil.copy2(PROMPT_PATH,folder/PROMPT_PATH.name);shutil.copytree(work,folder/'semantic-phrases-v2')
    if ingest.digest(source)!=base_sha:raise RuntimeError('原片段已变化，未发布。')
    destination=root/job;os.replace(folder,destination)
    cross=sum(len({words[positions[x]]['segmentID'] for x in p['wordIDs']})>1 for p in chosen)
    ingest.emit('completed',package=str(destination/'clip.json'),phrases=len(chosen),crossSegment=cross)

if __name__=='__main__':
    signal.signal(signal.SIGTERM,ingest.stop);signal.signal(signal.SIGINT,ingest.stop)
    p=argparse.ArgumentParser();p.add_argument('--package',required=True);p.add_argument('--work',required=True);p.add_argument('--library',required=True);p.add_argument('--codex');main(p.parse_args())
