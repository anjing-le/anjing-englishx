import importlib.util, pathlib, sys, unittest
root=pathlib.Path(__file__).resolve().parents[1]/'Sources/EnglishX/Resources/Processing'
sys.path.insert(0,str(root))
import enrich_learning as module

class LearningUnitsTests(unittest.TestCase):
 def setUp(self):
  self.batch=[dict(id=0,text='Of course.',words=[dict(id='s0-w0',text='Of'),dict(id='s0-w1',text='course.')]),dict(id=1,text='Hello.',words=[dict(id='s1-w0',text='Hello.')])]
  self.result=dict(words=[dict(id=w['id'],ipaUK='əv',ipaUS='əv') for s in self.batch for w in s['words']],phrases=[dict(wordIDs=['s0-w0','s0-w1'],meaningZh='当然',explanationZh='整体表示肯定回答。',ipaUK='əv kɔːs',ipaUS='əv kɔːrs')])
 def test_contiguous_phrase_and_reference_ipa(self):
  self.assertEqual(module.validate(self.result,self.batch),self.result)
 def test_rejects_cross_sentence_and_reversed_spans(self):
  for ids in [['s0-w1','s1-w0'],['s0-w1','s0-w0']]:
   self.result['phrases'][0]['wordIDs']=ids
   with self.assertRaises(RuntimeError):module.validate(self.result,self.batch)
 def test_rejects_duplicate_phrase_and_changed_word_ids(self):
  self.result['phrases']*=2
  with self.assertRaises(RuntimeError):module.validate(self.result,self.batch)
  self.result['phrases']=[];self.result['words'][0]['id']='fake'
  with self.assertRaises(RuntimeError):module.validate(self.result,self.batch)
 def test_batches_never_split_a_sentence(self):
  self.assertEqual([len(batch) for batch in module.batches(self.batch,1)],[1,1])
 def test_unknown_pronunciation_can_remain_empty_but_chinese_spelling_is_rejected(self):
  self.result['words'][0]['ipaUK']=''
  self.assertEqual(module.validate(self.result,self.batch)['words'][0]['ipaUK'],'')
  self.result['words'][0]['ipaUK']='欧夫'
  with self.assertRaises(RuntimeError):module.validate(self.result,self.batch)

if __name__=='__main__':unittest.main()
