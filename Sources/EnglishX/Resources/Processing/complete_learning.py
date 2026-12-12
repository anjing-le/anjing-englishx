"""Finish all learning fields in staging before a new import is published."""
import concurrent.futures, hashlib, json, pathlib
import enrich_phrases as semantic

VERSION = 'library-learning-v3'
PROMPT_PATH = pathlib.Path(__file__).with_name('library-learning-prompt.md')
PROMPT = PROMPT_PATH.read_text()
PROMPT_SHA = hashlib.sha256(PROMPT.encode()).hexdigest()

def apply(package, folder, api, codex, effort):
    # api is the active ingest module, including its child-process cleanup registry.
    words = semantic.flatten(package['segments'])
    originals = {w['id']: w for s in package['segments'] for w in s['words']}
    phrase_schema = api.object_schema({'wordIDs': {'type':'array','items':{'type':'string'}},
        **{k:{'type':'string'} for k in ['meaningZh','explanationZh','ipaUK','ipaUS']}})
    schema = api.object_schema({'words': {'type':'array','items':api.object_schema({k:{'type':'string'} for k in ['id','ipaUK','ipaUS']})},
                                'phrases': {'type':'array','items':phrase_schema}})
    notes = {}; phrases = []
    groups = list(semantic.windows(words))
    def process(entry):
        index,(core,window)=entry
        api.emit('learning',message=f'补齐英美音标与语义短语 {index+1}/{len(groups)}…')
        requests = []
        for word in core:
            if word['nonSpeech']: continue
            a = originals[word['id']]['analysis']
            requests.append(dict(id=word['id'],text=word['text'],lemma=a['lemma'],partOfSpeech=a['partOfSpeech'],meaningZh=a['meaningZh']))
        data = dict(coreWordIDs=[w['id'] for w in core],pronunciationRequests=requests,
            window=[dict(w,gapBefore=round(max(0,w['start']-window[i-1]['end']),3) if i else 0) for i,w in enumerate(window)],existingCandidates=[])
        name=f'learning-window-{index:03d}'
        (folder/(name+'-input.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2))
        failure = None
        for attempt in range(3):
            result = api.codex_json(codex,effort,folder,PROMPT+ ('\n上次校验错误：'+str(failure) if failure else ''),
                [dict(type='text',text=json.dumps(data,ensure_ascii=False))],schema,name+f'-attempt-{attempt}')
            try:
                if [w.get('id') for w in result['words']] != [w['id'] for w in requests]: raise RuntimeError('参考音标关联不完整。')
                for row in result['words']:
                    for key in ['ipaUK','ipaUS']:
                        v=row.get(key)
                        if not isinstance(v,str) or len(v)>200 or any('\u4e00'<=c<='\u9fff' or c in '\n\r<>/' for c in v):raise RuntimeError('参考音标格式无效。')
                semantic.validate(result['phrases'],window,core)
                break
            except RuntimeError as error: failure=error
        else: raise failure
        return result
    pool=concurrent.futures.ThreadPoolExecutor(max_workers=3)
    try:
        results=list(pool.map(process,enumerate(groups)))
    except BaseException:
        pool.shutdown(wait=True,cancel_futures=True)
        raise
    else:pool.shutdown(wait=True)
    for result in results:
        notes.update({row['id']:row for row in result['words']});phrases.extend(result['phrases'])
    chosen=semantic.reconcile(phrases,words)
    for segment in package['segments']:
        segment.pop('learningUnits',None)
        for word in segment['words']:
            if api.is_non_speech(segment['text']): continue
            note=notes.get(word['id'])
            if note is None:raise RuntimeError('参考音标覆盖不完整，尚未入库。')
            word['analysis'].update(pronunciationUK=note['ipaUK'],pronunciationUS=note['ipaUS'])
    package.update(learningRecipeVersion=VERSION,learningPromptSHA256=PROMPT_SHA,learningUnits=chosen,
        pronunciationProvenance='model-generated standard UK/US reference IPA; not recorded accent detection; needs review')
    (folder/'library-learning-v3-prompt.md').write_text(PROMPT)
    return package
