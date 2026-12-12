"""Link exact Chinese substrings to immutable English word IDs, allowing reordered meaning."""
import hashlib,json,pathlib,uuid
VERSION='translation-alignment-v1'
PROMPT=pathlib.Path(__file__).with_name('translation-alignment-prompt.md').read_text()
PROMPT_SHA=hashlib.sha256(PROMPT.encode()).hexdigest()
def validate(result,source,sentences):
    rows=result.get('sentences')
    if not isinstance(rows,list) or [r.get('id') for r in rows]!=[s['id'] for s in source]:raise RuntimeError('句子关联不完整或顺序错误')
    mapped=[]
    for row,request,sentence in zip(rows,source,sentences):
        parts=row.get('parts');ids=sentence['wordIDs'];seen=[];chosen=[]
        if not isinstance(parts,list) or not parts:raise RuntimeError('缺少中文意群')
        for part in parts:
            indices=part.get('indices');text=part.get('text')
            if not part.get('indices'):
                raise RuntimeError('句 %s 的中文意群「%s」没有关联英语词。补出的疑问或语气表达不要单独成组，请与相邻有英语词的中文合并；这类短问句可整体作为一组，不能丢掉任何中文。'%(request['id'],text))
            if not isinstance(text,str) or not text or not isinstance(indices,list) or not indices or any(type(i)!=int or i<0 or i>=len(ids) for i in indices) or sorted(set(indices))!=indices:raise RuntimeError('意群关联词范围无效')
            seen.extend(indices);chosen.append(dict(text=text,wordIDs=[ids[i] for i in indices]))
        if sorted(seen)!=list(range(len(ids))):raise RuntimeError('英语词关联遗漏或重复：句 '+str(request['id']))
        if ''.join(p['text'] for p in chosen)!=sentence['translationZh']:raise RuntimeError('必须原样保留中文译文，含标点空格：句 '+str(request['id'])+'，原文 '+sentence['translationZh'])
        mapped.append(chosen)
    return mapped

def apply(package,folder,api,codex,effort):
    cache_identity=getattr(codex,'fingerprint','')+effort
    folder=pathlib.Path(folder);folder.mkdir(parents=True,exist_ok=True)
    sentences=package.get('sentenceTranslations')
    if not sentences:raise RuntimeError('缺少整句译文，不能建立意群对应')
    by_id={w['id']:w for s in package['segments'] for w in s['words']}
    schema=api.object_schema({'sentences':{'type':'array','items':api.object_schema({'id':{'type':'integer'},'parts':{'type':'array','items':api.object_schema({'text':{'type':'string'},'indices':{'type':'array','items':{'type':'integer'}}})}})}})
    # Keep generation small, but combine short dialogue turns into one request.
    groups=[];group=[];cost=0
    for index,sentence in enumerate(sentences):
        if group and (cost+len(sentence['wordIDs'])>250 or len(group)>=24):groups.append(group);group=[];cost=0
        group.append((index,sentence));cost+=len(sentence['wordIDs'])
    if group:groups.append(group)
    for batch,entries in enumerate(groups):
        source=[dict(id=i,words=[by_id[j]['text'] for j in s['wordIDs']],translationZh=s['translationZh']) for i,s in entries]
        data=dict(title=package['name'],sentences=source)
        key=hashlib.sha256((PROMPT_SHA+cache_identity+json.dumps(data,sort_keys=True,ensure_ascii=False)).encode()).hexdigest()
        name='translation-alignment-%04d'%batch
        (folder/(name+'-input.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2))
        cache=folder/(name+'-validated.json');result=None
        if cache.exists():
            saved=json.loads(cache.read_text())
            if saved.get('inputSHA256')==key:result=saved['result']
        error=None
        for attempt in range(3):
            api.emit('learning',message='中英文意群对应 %d/%d…'%(batch+1,len(groups)))
            if result is None:
                response_name=name+'-attempt-%d-%s'%(attempt,uuid.uuid4().hex[:12])
                (folder/(response_name+'-request.json')).write_text(json.dumps(dict(inputSHA256=key,validationFeedback=str(error) if error else ''),ensure_ascii=False,indent=2))
                result=api.codex_json(codex,effort,folder,PROMPT+ ('\n校验错误，请修正：'+str(error) if error else ''),[dict(type='text',text=json.dumps(data,ensure_ascii=False))],schema,response_name)
            try:parts=validate(result,source,[s for _,s in entries]);break
            except RuntimeError as e:error=e;result=None
        else:raise error
        cache.write_text(json.dumps(dict(inputSHA256=key,result=result),ensure_ascii=False,indent=2))
        for (_,sentence),parts in zip(entries,parts):sentence['semanticParts']=parts
    package.update(translationAlignmentVersion=VERSION,translationAlignmentPromptSHA256=PROMPT_SHA,translationAlignmentStatus='model-semantic-correspondence-needs-review; timing from original English words')
    (folder/'translation-alignment-prompt.md').write_text(PROMPT)
    return package
