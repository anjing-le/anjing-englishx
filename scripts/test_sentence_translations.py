import pathlib,sys,unittest,types,tempfile,copy
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'Sources/EnglishX/Resources/Processing'))
import sentence_translations as s
class SentenceTests(unittest.TestCase):
 def test_rejects_gaps_reordering_and_missing_tail(self):
  words=[dict(id=str(i),text=t) for i,t in enumerate(['Of','course.'])]
  for rows in ([dict(start=1,end=1,translationZh='当然')],[dict(start=0,end=0,translationZh='当然')],[dict(start=0,end=2,translationZh='当然')]):
   with self.assertRaises(RuntimeError):s.validate(rows,words,2,True)
  units,count=s.validate([dict(start=0,end=1,translationZh='当然。')],words,2,True)
  self.assertEqual(units[0]['wordIDs'],['0','1']);self.assertEqual(count,2)
 def test_complete_cross_segment_sentence_preserves_source_and_reuses_validated_cache(self):
  package=dict(name='test',segments=[dict(speaker='A',text='Of',start=0,end=1,words=[dict(id='a',text='Of',start=0,end=1)]),dict(speaker='A',text='course.',start=1,end=2,words=[dict(id='b',text='course.',start=1,end=2)])])
  original=copy.deepcopy(package['segments']);calls=[]
  def model(*args):calls.append(1);return dict(sentences=[dict(start=0,end=1,translationZh='当然。')])
  api=types.SimpleNamespace(object_schema=lambda x:x,emit=lambda *a,**k:None,is_non_speech=lambda x:False,codex_json=model)
  with tempfile.TemporaryDirectory() as td:
   first=s.apply(package,pathlib.Path(td),api,'mock','low');second=s.apply(package,pathlib.Path(td),api,'mock','low')
  self.assertEqual(first['segments'],original);self.assertEqual(first['sentenceTranslations'][0]['wordIDs'],['a','b']);self.assertEqual(len(calls),1)
if __name__=='__main__':unittest.main()
