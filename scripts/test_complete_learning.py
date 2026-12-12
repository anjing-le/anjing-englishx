import json,pathlib,sys,tempfile,threading,types,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'Sources/EnglishX/Resources/Processing'))
import complete_learning,ingest

class CompleteLearningConcurrencyTests(unittest.TestCase):
 def test_three_windows_finish_without_dropping_original_word_associations(self):
  barrier=threading.Barrier(3)
  words=[dict(id=str(i),text='hello',start=float(i),end=i+.5,analysis=dict(lemma='hello',partOfSpeech='感叹词',meaningZh='你好')) for i in range(260)]
  package=dict(segments=[dict(id=0,speaker='未标注',text=' '.join(w['text'] for w in words),words=words)])
  def answer(*args):
   data=json.loads(args[4][0]['text']);barrier.wait(timeout=5)
   return dict(words=[dict(id=w['id'],ipaUK='həˈləʊ',ipaUS='həˈloʊ') for w in data['pronunciationRequests']],phrases=[])
  api=types.SimpleNamespace(object_schema=ingest.object_schema,codex_json=answer,emit=lambda *a,**k:None,is_non_speech=ingest.is_non_speech)
  with tempfile.TemporaryDirectory() as directory:result=complete_learning.apply(package,pathlib.Path(directory),api,'mock','low')
  self.assertEqual([w['id'] for w in result['segments'][0]['words']],[str(i) for i in range(260)])
  self.assertTrue(all(w['analysis']['pronunciationUK']=='həˈləʊ' and w['analysis']['pronunciationUS']=='həˈloʊ' for w in words))

if __name__=='__main__':unittest.main()
