#!/usr/bin/env python3
"""Add reference IPA and validated contiguous phrase spans to an existing clip.

Does not infer recorded accents, rewrite ASR, or replace word timing. Publish a
new revision only after every batch validates; keep the original package intact.
"""
import argparse, concurrent.futures, datetime, hashlib, json, os, pathlib, shutil, signal, sys, uuid
import ingest

PROMPT = pathlib.Path(__file__).with_name('learning-units-prompt.md').read_text()
VERSION = 'learning-units-v1'

def batches(segments, limit=80):
    batch=[]; count=0
    for segment in segments:
        if ingest.is_non_speech(segment['text']): continue
        if batch and count+len(segment['words'])>limit:
            yield batch; batch=[]; count=0
        batch.append(segment); count+=len(segment['words'])
    if batch: yield batch

def validate(result, batch):
    expected=[w['id'] for s in batch for w in s['words']]
    words=result.get('words',[])
    if [w.get('id') for w in words]!=expected: raise RuntimeError('IPA 词 ID 或顺序不一致，未发布。')
    def ipa(value):
        return isinstance(value,str) and len(value)<=200 and not any('\u4e00'<=c<='\u9fff' or c in '\n\r<>/' for c in value)
    for word in words:
        if not all(ipa(word.get(key)) for key in ['ipaUK','ipaUS']): raise RuntimeError('IPA 字段无效，未发布。')
    locations={w['id']:(s['id'], i) for s in batch for i,w in enumerate(s['words'])}
    used=set()
    for phrase in result.get('phrases',[]):
        ids=phrase.get('wordIDs',[])
        if len(ids)<2 or any(x not in locations or x in used for x in ids): raise RuntimeError('短语词范围无效或重叠，未发布。')
        points=[locations[x] for x in ids]
        if len({s for s,_ in points})!=1 or [i for _,i in points]!=list(range(points[0][1],points[0][1]+len(ids))):
            raise RuntimeError('短语必须是同一句的连续原词，未发布。')
        if not all(isinstance(phrase.get(k),str) and phrase[k].strip() for k in ['meaningZh','explanationZh']): raise RuntimeError('短语讲解缺失。')
        if not all(ipa(phrase.get(k)) for k in ['ipaUK','ipaUS']): raise RuntimeError('短语 IPA 无效。')
        used.update(ids)
    return result

def main(args):
    agent=ingest.agent_provider.load(args.library,args.codex)
    ingest.prepare_agent(agent,'speech')
    source=pathlib.Path(args.package).resolve(); parent=json.loads(source.read_text())
    base_sha=ingest.digest(source)
    work=pathlib.Path(args.work).resolve(); work.mkdir(parents=True,exist_ok=True)
    signature=hashlib.sha256((base_sha+PROMPT+agent.fingerprint).encode()).hexdigest()
    state=work/'input-signature.txt'
    if state.exists() and state.read_text()!=signature: raise RuntimeError('工作目录对应其他原件或规则，请换目录。')
    state.write_text(signature)
    phrase_schema=ingest.object_schema({'wordIDs':{'type':'array','items':{'type':'string'}},**{k:{'type':'string'} for k in ['meaningZh','explanationZh','ipaUK','ipaUS']}})
    schema=ingest.object_schema({'words':{'type':'array','items':ingest.object_schema({k:{'type':'string'} for k in ['id','ipaUK','ipaUS']})},'phrases':{'type':'array','items':phrase_schema}})
    groups=list(batches(parent['segments']))
    def process(item):
        index,batch=item; path=work/('batch-%03d.json'%index)
        if path.exists(): return validate(json.loads(path.read_text()),batch)
        first=parent['segments'].index(batch[0]); last=parent['segments'].index(batch[-1])
        data=dict(context=[s['text'] for s in parent['segments'][max(0,first-1):last+2]],segments=[dict(id=s['id'],text=s['text'],words=[dict(id=w['id'],text=w['text'],partOfSpeech=w['analysis']['partOfSpeech'],meaning=w['analysis']['meaningZh']) for w in s['words']]) for s in batch])
        (work/('batch-%03d-input.json'%index)).write_text(json.dumps(data,ensure_ascii=False,indent=2))
        # Reuse valid raw responses after interruption; retry rejected output with
        # its concrete validation error, without relaxing the span contract.
        failure=None
        for attempt in range(3):
            name='batch-%03d-response'%index + ('-retry%d'%attempt if attempt else '')
            raw_path=work/(name+'.json')
            instructions=PROMPT
            if failure:
                instructions+='\n上次输出校验失败：'+str(failure)+' 若原 ASR 把固定表达切到不同 segment，本批宁可不输出该短语，不能跨 segment。重新输出完整本批 words 和合法 phrases。'
            response=ingest.structured_reply(json.loads(raw_path.read_text())) if raw_path.exists() else ingest.codex_json(agent,'low',work,instructions,[dict(type='text',text=json.dumps(data,ensure_ascii=False))],schema,name)
            try:
                result=validate(response,batch)
                break
            except RuntimeError as error:
                failure=error
                (work/(name+'-validation.txt')).write_text(str(error))
        else: raise failure
        path.write_text(json.dumps(result,ensure_ascii=False,indent=2))
        ingest.emit('learning',message='参考音标与短语 %d/%d 完成'%(index+1,len(groups)))
        return result
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool: results=list(pool.map(process,enumerate(groups)))
    notes={w['id']:w for r in results for w in r['words']}
    phrases=[p for r in results for p in r['phrases']]
    for s in parent['segments']:
        for w in s['words']:
            if w['id'] in notes:
                w['analysis'].update(pronunciationUK=notes[w['id']]['ipaUK'],pronunciationUS=notes[w['id']]['ipaUS'])
        ids={w['id'] for w in s['words']}
        s['learningUnits']=[]
        for p in phrases:
            if p['wordIDs'][0] in ids:
                p=dict(p);p['text']=' '.join(w['text'] for w in s['words'] if w['id'] in p['wordIDs']).strip(' .,!?;:\"')
                s['learningUnits'].append(p)
    root=pathlib.Path(args.library).expanduser().resolve(); job=uuid.uuid4().hex
    folder=root/'.staging'/job; folder.parent.mkdir(parents=True,exist_ok=True)
    shutil.copytree(source.parent,folder)
    parent.update(id=job,learningAgent=agent.provenance(),parentPackageID=parent['id'],sourceManifestSHA256=base_sha,revisionSource='automatic-learning-units-v1',reviewStatus='needs-review',learningRecipeVersion=VERSION,learningPromptSHA256=hashlib.sha256(PROMPT.encode()).hexdigest(),pronunciationReferenceAccent=args.reference_accent,pronunciationProvenance='model-generated dictionary-reference IPA; not audio accent detection; needs review',revisedAt=datetime.datetime.now(datetime.timezone.utc).isoformat())
    (folder/'clip.json').write_text(json.dumps(parent,ensure_ascii=False,indent=2))
    shutil.copy2(pathlib.Path(__file__).with_name('learning-units-prompt.md'),folder/'learning-units-prompt.md')
    shutil.copytree(work,folder/'learning-enrichment')
    if ingest.digest(source)!=base_sha: raise RuntimeError('原片段已变化，未发布新版。')
    destination=root/job;os.replace(folder,destination)
    ingest.emit('completed',package=str(destination/'clip.json'),words=len(notes),phrases=len(phrases))

if __name__=='__main__':
    signal.signal(signal.SIGTERM,ingest.stop);signal.signal(signal.SIGINT,ingest.stop)
    parser=argparse.ArgumentParser();parser.add_argument('--package',required=True);parser.add_argument('--work',required=True);parser.add_argument('--library',required=True);parser.add_argument('--reference-accent',choices=['uk','us'],required=True);parser.add_argument('--codex')
    main(parser.parse_args())
