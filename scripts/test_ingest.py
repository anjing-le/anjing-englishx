import copy,importlib.util,pathlib,unittest,sys,tempfile,types,json
from unittest.mock import patch
sys.dont_write_bytecode = True
script=pathlib.Path(__file__).resolve().parents[1]/'Sources/EnglishX/Resources/Processing/ingest.py'
sys.path.insert(0,str(script.parent))
spec=importlib.util.spec_from_file_location('ingest',script);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
import review
class AlignmentTests(unittest.TestCase):
 def token(self,text,anchor):return dict(text=text,t_dtw=anchor,p=.9)
 def test_contractions_and_punctuation_preserved(self):
  raw={'transcription':[{'tokens':[self.token(' Don',100),self.token("'t",120),self.token(' stop',160),self.token('.',190)]}]}
  s=module.aligned_segments(raw,3)[0]
  self.assertEqual(s['text'],"Don't stop.")
  self.assertEqual(len(s['words']),2)
  self.assertLess(s['words'][0]['start'],s['words'][0]['end'])
  self.assertLessEqual(s['words'][0]['end'],s['words'][1]['start'])
 def test_missing_acoustic_alignment_does_not_become_fake_timing(self):
  with self.assertRaises(RuntimeError):module.aligned_segments({'transcription':[{'tokens':[self.token(' Hello',-1)]}]},3)
 def test_no_speech_does_not_produce_teaching_data(self):
  with self.assertRaises(RuntimeError):module.aligned_segments({'transcription':[]},3)
class ASREncodingTests(unittest.TestCase):
 def test_split_utf8_tokens_rejoin_without_replacing_spoken_text(self):
  raw=b'{"transcription":[{"text":" caf\\u00e9","tokens":[{"text":" caf\xc3","t_dtw":100,"p":0.9},{"text":"\xa9","t_dtw":110,"p":0.9}]}]}'
  with tempfile.TemporaryDirectory() as directory:
   path=pathlib.Path(directory)/'asr.json';path.write_bytes(raw)
   segments=module.aligned_segments(module.read_asr(path),2)
   self.assertEqual(segments[0]['text'],'café')
   self.assertEqual(path.read_bytes(),raw)

class AlignmentFallbackTests(unittest.TestCase):
 def test_collapsed_dtw_uses_only_returned_valid_asr_intervals(self):
  tokens=[dict(text=' '+w,t_dtw=100,p=.9,offsets=dict(**{'from':i*100,'to':(i+1)*100})) for i,w in enumerate(['I','need','this','now'])]
  raw=dict(transcription=[dict(text='I need this now',tokens=tokens)])
  words=module.aligned_segments(raw,2)[0]['words']
  self.assertEqual([(w['start'],w['end']) for w in words],[(0,.1),(.1,.2),(.2,.3),(.3,.4)])
  self.assertTrue(all(w['alignmentStatus']=='asr-token-estimate-needs-review' for w in words))
  tokens[1]['offsets']['to']=tokens[1]['offsets']['from']
  with self.assertRaises(RuntimeError):module.aligned_segments(raw,2)
 def test_non_speech_annotations_do_not_become_english_vocabulary(self):
  raw=dict(transcription=[dict(text='[BLANK_AUDIO]',tokens=[]),dict(text='Hello',tokens=[dict(text=' Hello',t_dtw=100,p=.9)])])
  self.assertEqual(module.aligned_segments(raw,2)[0]['text'],'Hello')

class TeachingBatchTests(unittest.TestCase):
 def segments(self,count):
  return [dict(id=0,text=' '.join('word%d'%i for i in range(count)),words=[dict(id='s0-w%d'%i,text='word%d'%i,start=i,end=i+1) for i in range(count)])]
 def test_single_long_sentence_keeps_all_ids_without_changing_times(self):
  segments=self.segments(161);before=copy.deepcopy(segments)
  batches=list(module.teaching_batches(segments))
  self.assertEqual([len(b) for b in batches],[80,80,1])
  self.assertEqual([w['id'] for b in batches for _,w in b],[w['id'] for w in segments[0]['words']])
  self.assertEqual(segments,before)
 def test_explanation_batches_merge_into_one_complete_word_map(self):
  segments=self.segments(161);before=copy.deepcopy(segments);calls=[]
  def fake(*args):
   data=json.loads(args[4][0]['text']);calls.append(data)
   return dict(words=[dict(id=w['id'],lemma=w['text'],partOfSpeech='名词',meaningZh='意思',explanationZh='语境讲解',phrase='') for s in data['segments'] for w in s['words']])
  with patch.object(module,'codex_json',side_effect=fake),patch.object(module,'emit'):
   notes=module.explain('codex',segments,'low',pathlib.Path('.'))
  self.assertEqual(len(notes),161);self.assertEqual(len(calls),3);self.assertEqual(segments,before)
  self.assertTrue(all(c['context'] for c in calls))
 def test_wrong_batch_word_or_order_is_rejected(self):
  for ids in [['foreign'],['s0-w0','s0-w0'],['s0-w1','s0-w0']]:
   result=dict(words=[dict(id=i,lemma='x',partOfSpeech='名词',meaningZh='意思',explanationZh='说明',phrase='') for i in ids])
   with patch.object(module,'codex_json',return_value=result),patch.object(module,'emit'):
    with self.assertRaises(RuntimeError):module.explain('codex',self.segments(2),'low',pathlib.Path('.'))
class RecognitionRecipeTests(unittest.TestCase):
 def test_work_vocabulary_is_scoped_and_preserves_real_names(self):
  self.assertIn('Heisenberg',module.recognition_vocabulary('Breaking Bad S05E07'))
  self.assertIn('Heisenberg',module.recognition_vocabulary('绝命毒师 第五季'))
  self.assertNotIn('Heisenberg',module.recognition_vocabulary('The Social Network'))
  self.assertEqual(module.recognition_vocabulary('unidentified home video'),'')
  self.assertLessEqual(len(module.recognition_vocabulary(' '.join(module.WORK_VOCABULARY))),900)
 def test_legacy_asr_package_is_not_reused_after_recipe_upgrade(self):
  with tempfile.TemporaryDirectory() as directory:
   source=pathlib.Path(directory)/'source.mp4';source.write_bytes(b'fixture');root=pathlib.Path(directory)/'library';(root/'old').mkdir(parents=True)
   cached=dict(sourceSHA256=module.digest(source),effort='low',promptSHA256=module.PROMPT_SHA,characterPromptSHA256=module.ROLE_PROMPT_SHA,workHint='Breaking Bad',contentKind='fiction',modelSHA256=module.MODEL_SHA)
   (root/'old/clip.json').write_text(json.dumps(cached))
   args=types.SimpleNamespace(source=str(source),library=str(root),codex=sys.executable,work='Breaking Bad',kind='fiction',effort='low',model=str(pathlib.Path(directory)/'ggml-small.en.bin'))
   with patch.object(module,'ensure_model',side_effect=RuntimeError('fresh recognition required')) as ensure:
    with self.assertRaisesRegex(RuntimeError,'fresh recognition required'):module.main(args)
    ensure.assert_called_once()
 def test_sound_labels_are_excluded_but_spoken_words_and_repetitions_remain(self):
  for text in ['(audience laughing)','[MUSIC]','(thunder rumbling)','[knock on door]']:
   self.assertTrue(module.is_non_speech(text))
  for text in ["It's not your fault.",'The music is beautiful.','(I understand.)']:
   self.assertFalse(module.is_non_speech(text))

class RequestFailureTests(unittest.TestCase):
 def test_account_initialization_retry_does_not_repeat_a_completed_generation(self):
  with patch.object(module,'_codex_json',side_effect=[RuntimeError('account/read（-32603）'),dict(words=[])] ) as request,patch.object(module.time,'sleep'):
   self.assertEqual(module.codex_json('codex','low',pathlib.Path('.'),'prompt',[],{},'fixture'),dict(words=[]))
   self.assertEqual(request.call_count,2)
  with patch.object(module,'_codex_json',side_effect=RuntimeError('Codex 分析未完成')) as request:
   with self.assertRaises(RuntimeError):module.codex_json('codex','low',pathlib.Path('.'),'prompt',[],{},'fixture')
   self.assertEqual(request.call_count,1)
 def test_bad_source_metadata_fails_before_media_or_model_work(self):
  with tempfile.TemporaryDirectory() as directory:
   source=pathlib.Path(directory)/'video.mp4';source.write_bytes(b'fixture')
   source.with_suffix('.attribution.json').write_text('{"url":"https://example.invalid"}')
   args=types.SimpleNamespace(source=str(source),library=str(pathlib.Path(directory)/'library'),work='')
   with patch.object(module,'run') as run:
    with self.assertRaises(RuntimeError):module.main(args)
    run.assert_not_called()

class CompleteImportTests(unittest.TestCase):
 def execute(self,root,fail_learning=False,reuse=False,fail_sentence=False,fail_alignment=False):
  source=root/'source.mp4';source.write_bytes(b'fixture-video')
  args=types.SimpleNamespace(source=str(source),library=str(root/'library'),model='ggml-small.en.bin',work='',kind='speech',title='Complete fixture',codex=sys.executable,effort='low',teaching_concurrency=1)
  if reuse:
   old=root/'library/old';old.mkdir(parents=True)
   (old/'media.mp4').write_bytes(b'normalized-media');(old/'audio.wav').write_bytes(b'normalized-audio')
   manifest=dict(id='old',name='old',sourceSHA256=module.digest(source),sourceFilename='retained-name.mp4',attribution=dict(source='retained-source'))
   (old/'clip.json').write_text(json.dumps(manifest));args.reuse_package=str(old/'clip.json')
  segments=[dict(id=0,speaker='未标注',text='Of course.',start=0.,end=1.,words=[dict(id='a',text='Of',start=0.,end=.4,alignmentStatus='automatic-needs-review'),dict(id='b',text='course.',start=.4,end=1.,alignmentStatus='automatic-needs-review')])]
  def notes(*_):
   return {w['id']:dict(id=w['id'],lemma=w['text'],partOfSpeech='词',meaningZh='测试',explanationZh='语境讲解',phrase='') for s in segments for w in s['words']}
  def model(*a):
   if fail_learning:raise RuntimeError('learning unavailable')
   data=json.loads(a[4][0]['text'])
   if 'sentences' in data:
    if fail_alignment:raise RuntimeError('alignment unavailable')
    return dict(sentences=[dict(id=0,parts=[dict(text='当然。',indices=[0,1])])])
   if 'minWords' in data:
    if fail_sentence:raise RuntimeError('sentence unavailable')
    return dict(sentences=[dict(start=0,end=1,translationZh='当然。')])
   return dict(words=[dict(id=w['id'],ipaUK='əv',ipaUS='əv') for w in data['pronunciationRequests']],phrases=[dict(wordIDs=['a','b'],meaningZh='当然',explanationZh='表示肯定。',ipaUK='əv kɔːs',ipaUS='əv kɔrs')])
  with patch.object(module,'ensure_model'),patch.object(module,'tool',side_effect=lambda name:name),patch.object(module,'run'),patch.object(module.subprocess,'check_output',return_value=b'{"format":{"duration":"1"}}'),patch.object(module,'read_asr',return_value={}),patch.object(module,'aligned_segments',return_value=segments),patch.object(module,'explain',side_effect=notes),patch.object(module,'codex_json',side_effect=model):module.main(args)
 def test_alignment_failure_does_not_publish_partial_import(self):
  with tempfile.TemporaryDirectory() as directory:
   root=pathlib.Path(directory)
   with self.assertRaisesRegex(RuntimeError,'alignment unavailable'):self.execute(root,fail_alignment=True)
   self.assertEqual(list((root/'library').glob('*/clip.json')),[])
 def test_sentence_failure_does_not_publish_partial_import(self):
  with tempfile.TemporaryDirectory() as directory:
   root=pathlib.Path(directory)
   with self.assertRaisesRegex(RuntimeError,'sentence unavailable'):self.execute(root,fail_sentence=True)
   self.assertEqual(list((root/'library').glob('*/clip.json')),[])
 def test_import_publishes_all_learning_fields_together(self):
  with tempfile.TemporaryDirectory() as directory:
   root=pathlib.Path(directory);self.execute(root)
   files=list((root/'library').glob('*/clip.json'));self.assertEqual(len(files),1)
   d=json.loads(files[0].read_text());self.assertEqual(d['processingRecipeVersion'],'complete-import-v1')
   self.assertEqual(d['sentenceTranslations'][0]['translationZh'],'当然。');self.assertEqual(d['sentenceTranslationPromptSHA256'],module.SENTENCE_PROMPT_SHA);self.assertEqual(d['translationAlignmentPromptSHA256'],module.TRANSLATION_ALIGNMENT_PROMPT_SHA)
   self.assertEqual(d['learningRecipeVersion'],'library-learning-v3');self.assertEqual(d['learningUnits'][0]['text'],'Of course')
   self.assertTrue(all('pronunciationUK' in w['analysis'] and 'pronunciationUS' in w['analysis'] for s in d['segments'] for w in s['words']))
 def test_reparse_reuses_immutable_media_and_retains_source_metadata(self):
  with tempfile.TemporaryDirectory() as directory:
   root=pathlib.Path(directory);self.execute(root,reuse=True)
   new=next(p for p in (root/'library').glob('*/clip.json') if p.parent.name!='old');d=json.loads(new.read_text())
   self.assertEqual((new.parent/'media.mp4').stat().st_ino,(root/'library/old/media.mp4').stat().st_ino)
   self.assertEqual((new.parent/'audio.wav').stat().st_ino,(root/'library/old/audio.wav').stat().st_ino)
   self.assertEqual(d['sourceFilename'],'retained-name.mp4');self.assertEqual(d['attribution']['source'],'retained-source')
   self.assertEqual(d['parentPackageID'],'old');self.assertEqual((root/'library/old/media.mp4').read_bytes(),b'normalized-media')
 def test_failed_learning_stage_never_publishes_base_only_package(self):
  with tempfile.TemporaryDirectory() as directory:
   root=pathlib.Path(directory)
   with self.assertRaisesRegex(RuntimeError,'learning unavailable'):self.execute(root,True)
   self.assertEqual(list((root/'library').glob('*/clip.json')),[])
   self.assertTrue(list((root/'library/.staging').glob('*/original.mp4')))

class ConcurrentImportTests(unittest.TestCase):
 def test_same_source_cache_fill_is_not_duplicated_by_two_queues(self):
  with tempfile.TemporaryDirectory() as directory:
   root=pathlib.Path(directory);source=root/'source.mp4';source.write_bytes(b'same-source')
   args=types.SimpleNamespace(source=str(source),library=str(root/'library'))
   cached=root/'result.json';fills=[]
   def fill_or_reuse(_):
    if cached.exists():return cached.read_text()
    module.time.sleep(.03)
    fills.append(1);cached.write_text('completed-package');return 'completed-package'
   with patch.object(module,'_main',side_effect=fill_or_reuse):
    with module.concurrent.futures.ThreadPoolExecutor(2) as pool:
     results=list(pool.map(module.main,[args,args]))
   self.assertEqual(results,['completed-package','completed-package'])
   self.assertEqual(len(fills),1)

class CharacterTests(unittest.TestCase):
 def setUp(self):
  self.segments=[dict(id=0,start=0,end=1),dict(id=1,start=1,end=2)]
  self.frames=module.frame_plan(self.segments)
  self.result=dict(characters=[dict(id='c1',name='Celia',work='Tears of Steel',evidence='虚构样本角色')],assignments=[
   dict(segmentID=0,characterID='c1',confidence='high',evidence='测试依据',frameIDs=['s0-f0','s0-f1']),
   dict(segmentID=1,characterID='',confidence='unknown',evidence='看不到说话者',frameIDs=[])])
 def test_high_confidence_requires_own_sequence_not_listener_frame(self):
  self.assertEqual(module.validate_characters(self.result,self.segments,self.frames),self.result)
  for refs in [['s0-f0'],['s0-f0','s1-f0'],['s0-f0','s0-f0'],['invented']]:
   result=copy.deepcopy(self.result);result['assignments'][0]['frameIDs']=refs
   with self.assertRaises(RuntimeError):module.validate_characters(result,self.segments,self.frames)
 def test_missing_or_invented_assignment_cannot_shift_dialogue(self):
  for key,value in [('segmentID',2),('characterID','invented')]:
   result=copy.deepcopy(self.result);result['assignments'][0][key]=value
   with self.assertRaises(RuntimeError):module.validate_characters(result,self.segments,self.frames)
 def test_every_line_is_sampled_with_bounded_requests(self):
  segments=[dict(id=i,start=i*2,end=i*2+1) for i in range(100)]
  frames=module.frame_plan(segments)
  self.assertEqual(len(frames),300)
  self.assertEqual(frames[0]['segmentID'],0);self.assertEqual(frames[-1]['segmentID'],99)
  self.assertTrue(all(segments[f['segmentID']]['start']<=f['time']<=segments[f['segmentID']]['end'] for f in frames))
  batches=module.character_batches(segments)
  self.assertTrue(all(len(b)<=8 for b in batches))
  self.assertEqual([s['id'] for b in batches for s in b],list(range(100)))
 def test_audio_tail_does_not_invent_video_frames_or_speaker_evidence(self):
  segments=[dict(id=0,start=112,end=114),dict(id=1,start=115,end=120)]
  frames=module.frame_plan(segments,video_end=114.8)
  self.assertEqual(len(frames),3)
  self.assertTrue(all(f['segmentID']==0 and f['time']<114.8 for f in frames))
  result=copy.deepcopy(self.result)
  result['assignments'][1]=dict(segmentID=1,characterID='c1',confidence='high',evidence='invalid tail',frameIDs=['s1-f0','s1-f1'])
  with self.assertRaises(RuntimeError):module.validate_characters(result,segments,frames)
 def test_cross_batch_alias_keeps_character_identity(self):
  accumulated=dict(characters=copy.deepcopy(self.result['characters']),assignments=[])
  result=copy.deepcopy(self.result);result['characters'][0]['id']='new-id';result['assignments'][0]['characterID']='new-id'
  module.merge_character_batch(accumulated,result)
  self.assertEqual(len(accumulated['characters']),1)
  self.assertEqual(accumulated['assignments'][0]['characterID'],'c1')
  result['characters'][0]['id']='c1';result['characters'][0]['name']='Another person'
  with self.assertRaises(RuntimeError):module.merge_character_batch(accumulated,result)
 def test_first_batch_local_ids_may_be_out_of_order(self):
  result=dict(characters=[dict(id='c2',name='Holmes',work='fixture',evidence='fixture'),dict(id='c1',name='Watson',work='fixture',evidence='fixture')],
   assignments=[dict(segmentID=0,characterID='c2'),dict(segmentID=1,characterID='c1')])
  merged=module.merge_character_batch(dict(characters=[],assignments=[]),result)
  people={c['id']:c['name'] for c in merged['characters']}
  self.assertEqual([people[a['characterID']] for a in merged['assignments']],['Holmes','Watson'])
class StructuredReplyTests(unittest.TestCase):
 def test_commentary_cannot_pollute_structured_final(self):
  messages=[dict(phase='commentary',text='Working on it.'),dict(phase='partial_answer',text='partial'),dict(phase='final_answer',text='{"words":[]}')]
  self.assertEqual(module.structured_reply(messages),dict(words=[]))
 def test_legacy_completed_reply_remains_supported(self):
  self.assertEqual(module.structured_reply([dict(text='{"words":[]}')]),dict(words=[]))
 def test_invalid_final_is_not_repaired_by_extracting_json_from_commentary(self):
  for text in ['{"words":[','not JSON','[]']:
   with self.assertRaises(RuntimeError):module.structured_reply([dict(phase='commentary',text='{"words":[]}'),dict(phase='final_answer',text=text)])
  with self.assertRaises(RuntimeError):module.structured_reply([dict(phase='commentary',text='working')])
class ReviewTests(unittest.TestCase):
 def setUp(self):
  self.parent=dict(duration=2)
  self.request=dict(segments=[dict(speakerName='Holmes',speakerConfirmed=False,words=[dict(id='w0',text='Hello',start=0,end=.5),dict(id='w1',text='there.',start=.5,end=1)])])
 def test_corrections_preserve_ids_and_times_but_not_old_analysis(self):
  self.request['segments'][0]['words'][0]['analysis']=dict(meaningZh='stale')
  s=review.corrected_segments(self.parent,self.request)
  self.assertEqual(s[0]['text'],'Hello there.')
  self.assertEqual(s[0]['words'][0]['start'],0)
  self.assertNotIn('analysis',s[0]['words'][0])
 def test_invalid_or_overlapping_word_times_cannot_be_saved(self):
  for start,end in [(.4,1),(.6,.4),(.6,3),(float('nan'),1),('0.5',1)]:
   request=copy.deepcopy(self.request);request['segments'][0]['words'][1].update(start=start,end=end)
   with self.assertRaises(RuntimeError):review.corrected_segments(self.parent,request)
 def test_unconfirmed_guess_is_not_upgraded_to_manual(self):
  roles=copy.deepcopy(CharacterTestsResult())
  review.apply_manual_speakers(roles,self.request,'fixture')
  self.assertEqual(roles['assignments'][0]['confidence'],'unknown')
  self.request['segments'][0]['speakerConfirmed']=True
  review.apply_manual_speakers(roles,self.request,'fixture')
  self.assertEqual(roles['assignments'][0]['confidence'],'manual')
  self.assertEqual(roles['assignments'][0]['reviewSource'],'user')
 def test_stale_base_hash_fails_before_creating_a_revision(self):
  with tempfile.TemporaryDirectory() as folder:
   root=pathlib.Path(folder)/'Library';parent=root/'parent';parent.mkdir(parents=True)
   source=parent/'clip.json';source.write_text('{"id":"parent"}')
   edits=pathlib.Path(folder)/'edits.json';edits.write_text(json.dumps(dict(schemaVersion=1,baseSHA256='wrong',segments=[])))
   args=types.SimpleNamespace(library=str(root),package=str(source),corrections=str(edits))
   before=source.read_bytes()
   with self.assertRaises(RuntimeError):review.main(args)
   self.assertEqual(source.read_bytes(),before)
   self.assertFalse((root/'.staging').exists())
 def test_nan_parent_duration_and_duplicate_ids_are_rejected(self):
  with self.assertRaises(RuntimeError):review.corrected_segments(dict(duration=float('nan')),self.request)
  self.request['segments'][0]['words'][1]['id']='w0'
  with self.assertRaises(RuntimeError):review.corrected_segments(self.parent,self.request)
def CharacterTestsResult():
 return dict(characters=[],assignments=[dict(segmentID=0,characterID='',confidence='unknown',evidence='fixture',frameIDs=[])])
if __name__=='__main__':unittest.main()
