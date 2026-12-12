#!/usr/bin/env python3
"""Optional local acoustic CTC alignment; transcript accuracy still requires review.
Uses the TorchAudio Wav2Vec2 ASR bundle and its forced_align/merge_tokens APIs.
https://docs.pytorch.org/audio/stable/tutorials/forced_alignment_tutorial.html
"""
import argparse,json,pathlib,re,math,hashlib,wave,unicodedata
from ingest import is_non_speech, read_asr
MODEL_SHA256='488fd4f16de84438ffc945334278c1b9fb9b7159a806c1080b16111a958c945d'

def normalize_word(text):
    from num2words import num2words
    text=unicodedata.normalize('NFKD',text).replace('’',"'")
    text=re.sub(r'\d+(?:\.\d+)?',lambda m:num2words(m[0]),text)
    return ''.join(c for c in text.upper() if c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ'")

def ctc_segments(raw,audio,duration,model,labels,torch):
    import torchaudio
    dictionary={c:i for i,c in enumerate(labels)};result=[]
    for original in raw.get('transcription',[]):
        text=original['text'].strip()
        if is_non_speech(text):continue
        words=[w for w in text.split() if re.search(r'[A-Za-z0-9]',w)]
        if not words:continue
        normalized=[normalize_word(w) for w in words]
        if not all(normalized):raise RuntimeError('音频对齐遇到不支持的文字，没有猜测时间。')
        start=max(0,original['offsets']['from']/1000);end=min(duration,original['offsets']['to']/1000)
        sample=audio[int(start*16000):int(end*16000)]
        if len(sample)<400:raise RuntimeError('对白音频过短，无法对齐。')
        targets=[];owners=[]
        for index,word in enumerate(normalized):
            if index:targets.append(dictionary['|']);owners.append(None)
            for char in word:targets.append(dictionary[char]);owners.append(index)
        with torch.inference_mode():
            emissions,_=model(sample.unsqueeze(0));emissions=emissions.log_softmax(-1)
            path,scores=torchaudio.functional.forced_align(emissions,torch.tensor([targets],dtype=torch.int64),blank=0)
        import torchaudio
        spans=torchaudio.functional.merge_tokens(path[0],scores[0].exp())
        if len(spans)!=len(targets) or [s.token for s in spans]!=targets:raise RuntimeError('音频对齐字序不匹配。')
        scale=(len(sample)/16000)/emissions.size(1);grouped=[[] for _ in words]
        for owner,span in zip(owners,spans):
            if owner is not None:grouped[owner].append(span)
        cues=[]
        for index,(word,group) in enumerate(zip(words,grouped)):
            a=round(start+group[0].start*scale,4);b=round(min(duration,start+group[-1].end*scale),4)
            if not(math.isfinite(a) and math.isfinite(b) and 0<=a<b<=duration+.001):raise RuntimeError('音频对齐仍有无效词时。')
            cues.append(dict(id='s%d-w%d'%(len(result),index),text=word,start=a,end=b,asrProbability=None,
                alignmentConfidence=sum(s.score for s in group)/len(group),alignmentStatus='wav2vec2-ctc-audio-alignment-needs-review'))
        result.append(dict(id=len(result),speaker='未标注',text=' '.join(w['text'] for w in cues),start=cues[0]['start'],end=cues[-1]['end'],words=cues))
    if not result:raise RuntimeError('音频对齐没有返回可用对白。')
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--audio',required=True);p.add_argument('--asr',required=True);p.add_argument('--output',required=True);p.add_argument('--duration',type=float,required=True);p.add_argument('--model-root',required=True);a=p.parse_args()
    import torch,torchaudio,numpy as np
    torch.set_num_threads(4)
    with wave.open(a.audio,'rb') as wav:
        if (wav.getnchannels(),wav.getsampwidth(),wav.getframerate())!=(1,2,16000):raise RuntimeError('需要本地 16kHz 单声道 PCM 音轨。')
        audio=torch.from_numpy(np.frombuffer(wav.readframes(wav.getnframes()),dtype='<i2').astype('float32')/32768)
    bundle=torchaudio.pipelines.WAV2VEC2_ASR_BASE_960H
    model_path=pathlib.Path(a.model_root)/'wav2vec2_fairseq_base_ls960_asr_ls960.pth'
    model_path.parent.mkdir(parents=True,exist_ok=True)
    if not model_path.exists():
        temporary=model_path.with_suffix('.download')
        torch.hub.download_url_to_file('https://download.pytorch.org/torchaudio/models/'+model_path.name,str(temporary),progress=False)
        if hashlib.sha256(temporary.read_bytes()).hexdigest()!=MODEL_SHA256:raise RuntimeError('音频对齐模型校验失败。')
        temporary.replace(model_path)
    if hashlib.sha256(model_path.read_bytes()).hexdigest()!=MODEL_SHA256:raise RuntimeError('音频对齐模型校验失败。')
    model=bundle.get_model(dl_kwargs={'model_dir':a.model_root}).eval()
    raw=read_asr(pathlib.Path(a.asr))
    result=ctc_segments(raw,audio,a.duration,model,bundle.get_labels(),torch)
    model_path=pathlib.Path(a.model_root)/'wav2vec2_fairseq_base_ls960_asr_ls960.pth'
    provenance=dict(engine='torchaudio WAV2VEC2_ASR_BASE_960H CTC',torchaudio=torchaudio.__version__,torch=torch.__version__,
        modelSHA256=hashlib.sha256(model_path.read_bytes()).hexdigest(),transcriptSource='Unmodified Whisper ASR text, standalone event annotations excluded',segments=result)
    pathlib.Path(a.output+'.raw.json').write_text(json.dumps(provenance,ensure_ascii=False,indent=2))
    pathlib.Path(a.output).write_text(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
