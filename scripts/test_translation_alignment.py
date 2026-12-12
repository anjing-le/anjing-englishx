import pathlib,sys,tempfile,types,unittest,copy
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'Sources/EnglishX/Resources/Processing'))
import translation_alignment as a
class AlignmentTests(unittest.TestCase):
 def setUp(self):
  self.sentence=dict(wordIDs=['a','b','c','d'],text='I like this book.',translationZh='这本书我喜欢。')
  self.source=[dict(id=0,words=['I','like','this','book.'],translationZh=self.sentence['translationZh'])]
  self.result=dict(sentences=[dict(id=0,parts=[dict(text='这本书',indices=[2,3]),dict(text='我',indices=[0]),dict(text='喜欢。',indices=[1])])])
 def test_reordering_is_valid_without_changing_translation(self):
  parts=a.validate(self.result,self.source,[self.sentence])[0]
  self.assertEqual(''.join(p['text'] for p in parts),self.sentence['translationZh']);self.assertEqual(parts[0]['wordIDs'],['c','d'])
 def test_rejects_translation_edits_missing_duplicate_and_outside_words(self):
  for change in ('edit','missing','duplicate','outside'):
   result=copy.deepcopy(self.result);parts=result['sentences'][0]['parts']
   if change=='edit':parts[0]['text']='这书'
   if change=='missing':parts[0]['indices']=[2]
   if change=='duplicate':parts[0]['indices']=[2,3,3]
   if change=='outside':parts[0]['indices']=[2,4]
   with self.assertRaises(RuntimeError):a.validate(result,self.source,[self.sentence])
 def test_validated_cache_and_immutable_translation(self):
  package=dict(name='test',segments=[dict(words=[dict(id=id,text=text) for id,text in zip(['a','b','c','d'],self.source[0]['words'])])],sentenceTranslations=[copy.deepcopy(self.sentence)])
  before=copy.deepcopy(package);calls=[]
  def generate(*_):calls.append(1);return self.result
  api=types.SimpleNamespace(object_schema=lambda x:x,codex_json=generate,emit=lambda *a,**k:None)
  with tempfile.TemporaryDirectory() as td:
   a.apply(package,pathlib.Path(td),api,'mock','low');a.apply(package,pathlib.Path(td),api,'mock','low')
  self.assertEqual(len(calls),1);self.assertEqual(package['segments'],before['segments']);self.assertEqual(package['sentenceTranslations'][0]['translationZh'],before['sentenceTranslations'][0]['translationZh'])
if __name__=='__main__':unittest.main()
