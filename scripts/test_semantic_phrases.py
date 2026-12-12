import pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'Sources/EnglishX/Resources/Processing'))
import enrich_phrases as module

class SemanticPhrasesTests(unittest.TestCase):
 def setUp(self):
  self.segments=[dict(id=0,speaker='未标注',text='down',words=[dict(id='a',text='down',start=0,end=.4)]),dict(id=1,speaker='未标注',text='the road',words=[dict(id='b',text='the',start=.4,end=.6),dict(id='c',text='road',start=.6,end=1)])]
  self.phrase=dict(wordIDs=['a','b','c'],meaningZh='将来',explanationZh='指未来某个时候。',ipaUK='daʊn ðə rəʊd',ipaUS='daʊn ðə roʊd')
 def test_accepts_continuous_phrase_across_asr_cuts(self):
  words=module.flatten(self.segments)
  self.assertEqual(module.validate([self.phrase],words),[self.phrase])
 def test_rejects_skipped_or_reordered_words(self):
  words=module.flatten(self.segments)
  for ids in [['a','c'],['b','a']]:
   p=dict(self.phrase,wordIDs=ids)
   with self.assertRaises(RuntimeError):module.validate([p],words)
 def test_rejects_speaker_change_or_long_gap(self):
  self.segments[0]['speaker']='A';self.segments[1]['speaker']='B'
  with self.assertRaises(RuntimeError):module.validate([self.phrase],module.flatten(self.segments))
  self.segments[1]['speaker']='A';self.segments[1]['words'][0]['start']=5
  with self.assertRaises(RuntimeError):module.validate([self.phrase],module.flatten(self.segments))
 def test_overlap_windows_keep_complete_expression_and_single_owner(self):
  words=module.flatten(self.segments);windows=list(module.windows(words,core_size=1,overlap=2))
  core,window=windows[0]
  self.assertEqual(module.validate([self.phrase],window,core),[self.phrase])
  with self.assertRaises(RuntimeError):module.validate([self.phrase],windows[1][1],windows[1][0])
 def test_rejects_music_and_overlapping_phrases(self):
  words=module.flatten(self.segments);words[1]['nonSpeech']=True
  with self.assertRaises(RuntimeError):module.validate([self.phrase],words)
  words[1]['nonSpeech']=False
  with self.assertRaises(RuntimeError):module.validate([self.phrase,self.phrase],words)
 def test_reconcile_keeps_complete_cross_cut_expression(self):
  words=module.flatten(self.segments)
  shorter=dict(self.phrase,wordIDs=['b','c'])
  result=module.reconcile([shorter,dict(self.phrase)],words)
  self.assertEqual(len(result),1);self.assertEqual(result[0]['text'],'down the road')
 def test_reconcile_rejects_partial_overlap_without_inventing_a_merge(self):
  words=module.flatten(self.segments)
  with self.assertRaises(RuntimeError):module.reconcile([dict(self.phrase,wordIDs=['a','b']),dict(self.phrase,wordIDs=['b','c'])],words)

if __name__=='__main__':unittest.main()
