"""Semantic sentence translations; immutable source words remain authoritative."""
import hashlib,json,pathlib
VERSION='sentence-translations-v1'
PROMPT=pathlib.Path(__file__).with_name('sentence-translations-prompt.md').read_text()
PROMPT_SHA=hashlib.sha256(PROMPT.encode()).hexdigest()

def blocks(package,api):
    result=[];block=[];speaker=''
    for s in package['segments']:
        if api.is_non_speech(s['text']):
            if block:result.append(block)
            block=[];speaker='';continue
        name=s.get('speakerID') or s.get('speaker','').strip()
        if name in ('未标注','待确认'):name=''
        if block and ((speaker and name and speaker!=name) or s['start']-block[-1]['end']>8):
            result.append(block);block=[];speaker=''
        if name:speaker=name
        block.extend(s['words'])
    if block:result.append(block)
    return result

def validate(rows,words,minimum,final):
    if not isinstance(rows,list) or not rows:raise RuntimeError('缺少整句翻译')
    cursor=0;units=[]
    for row in rows:
        a,b=row.get('start'),row.get('end');zh=row.get('translationZh')
        if type(a)!=int or type(b)!=int or a!=cursor or b<a or b>=len(words):raise RuntimeError('翻译词范围不连续或越界')
        if not isinstance(zh,str) or not zh.strip() or len(zh)>1600 or not any('\u4e00'<=c<='\u9fff' for c in zh):raise RuntimeError('第 %d–%d 词（%s）必须译成含汉字的中文；包括拉丁语、感叹词和称呼，不能仅保留原文：%s'%(a,b,' '.join(w['text'] for w in words[a:b+1]),zh))
        span=words[a:b+1];units.append(dict(wordIDs=[w['id'] for w in span],text=' '.join(w['text'] for w in span),translationZh=zh.strip()));cursor=b+1
    if cursor<minimum or (final and cursor!=len(words)):raise RuntimeError('整句翻译覆盖不完整')
    return units,cursor

def apply(package,folder,api,codex,effort):
    cache_identity=getattr(codex,'fingerprint','')+effort
    folder=pathlib.Path(folder);folder.mkdir(parents=True,exist_ok=True)
    schema=api.object_schema({'sentences':{'type':'array','items':api.object_schema({'start':{'type':'integer'},'end':{'type':'integer'},'translationZh':{'type':'string'}})}})
    units=[];batch=0
    source_blocks=blocks(package,api)
    boundaries=[];all_words=[]
    for block in source_blocks:
        if all_words:boundaries.append(len(all_words))
        all_words.extend(block)
    for block in [all_words]:
        cursor=0
        while cursor<len(block):
            words=block[cursor:cursor+650];final=cursor+len(words)==len(block);minimum=len(words) if final else 400
            cuts=[b-cursor for b in boundaries if cursor<b<cursor+len(words)]
            source=dict(title=package['name'],final=final,minWords=minimum,mandatorySentenceStarts=cuts,instruction='不得跨越 mandatorySentenceStarts 中的换人/静音边界，每个边界必须开始新句。',words=[dict(index=i,text=w['text']) for i,w in enumerate(words)])
            name='sentence-%04d'%batch;key=hashlib.sha256((PROMPT_SHA+cache_identity+json.dumps(source,sort_keys=True,ensure_ascii=False)).encode()).hexdigest()
            (folder/(name+'-input.json')).write_text(json.dumps(source,ensure_ascii=False,indent=2))
            cache=folder/(name+'-validated.json');result=None
            if cache.exists():
                saved=json.loads(cache.read_text())
                if saved.get('inputSHA256')==key:result=saved['result']
            error=None
            for attempt in range(3):
                api.emit('learning',message='补齐整句翻译 %d…'%(batch+1))
                if result is None:
                    result=api.codex_json(codex,effort,folder,PROMPT+ ('\n上次校验错误：'+str(error) if error else ''),[dict(type='text',text=json.dumps(source,ensure_ascii=False))],schema,name+'-attempt-'+str(attempt))
                try:
                    chosen,count=validate(result.get('sentences'),words,minimum,final)
                    for row in result['sentences']:
                        if any(row['start']<cut<=row['end'] for cut in cuts):raise RuntimeError('整句翻译跨越说话人或静音边界')
                    break
                except RuntimeError as e:error=e;result=None
            else:raise error
            cache.write_text(json.dumps(dict(inputSHA256=key,result=result),ensure_ascii=False,indent=2))
            units.extend(chosen);cursor+=count;batch+=1
    expected=[w['id'] for s in package['segments'] if not api.is_non_speech(s['text']) for w in s['words']]
    if [i for u in units for i in u['wordIDs']]!=expected:raise RuntimeError('整句翻译覆盖校验失败')
    package.update(sentenceTranslations=units,sentenceTranslationVersion=VERSION,sentenceTranslationPromptSHA256=PROMPT_SHA,sentenceTranslationStatus='automatic-needs-review')
    (folder/'sentence-translations-prompt.md').write_text(PROMPT)
    return package
