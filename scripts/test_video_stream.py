import hashlib,importlib.util,pathlib,tempfile,unittest
from unittest.mock import patch

path=pathlib.Path(__file__).resolve().parents[1]/'Sources/EnglishX/Resources/Processing/video_stream.py'
spec=importlib.util.spec_from_file_location('stream',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Store(m.Store):
    def refresh(self):pass
class Tests(unittest.TestCase):
    def test_corrupt_cached_chunk_is_refetched(self):
        with tempfile.TemporaryDirectory() as td:
            store=Store(dict(bytes=3,asset='a',sha256='unused'),pathlib.Path(td)/'stream','unused')
            store.download_range=lambda a,b:b'abc'[a:b+1]
            self.assertEqual(store.chunk(0),b'abc')
            (store.root/'000000.chunk').write_bytes(b'bad')
            self.assertEqual(store.chunk(0),b'abc');self.assertEqual(store.requests,2)
            self.assertEqual(store.chunk(0),b'abc');self.assertEqual(store.hits,1)
    def test_preload_is_bounded_even_for_large_video(self):
        with tempfile.TemporaryDirectory() as td:
            store=Store(dict(bytes=500*m.CHUNK,asset='a',sha256='unused'),pathlib.Path(td)/'stream','unused')
            requested=[];store.chunk=lambda i:requested.append(i)
            store.prefetch();self.assertEqual(requested,[0,1,2,499])
    def test_prune_reclaims_old_chunks_but_keeps_response_chunk(self):
        with tempfile.TemporaryDirectory() as td:
            store=Store(dict(bytes=3,asset='a',sha256='unused'),pathlib.Path(td)/'stream','unused')
            old=store.root/'000000.chunk';keep=store.root/'000001.chunk'
            old.write_bytes(b'abc');keep.write_bytes(b'def');store.prune(keep=keep,limit=3)
            self.assertFalse(old.exists());self.assertTrue(keep.exists())
    def test_range_crosses_release_part_boundary(self):
        class Response:
            status=206
            def __init__(self,a,b,size,data):self.headers={'Content-Range':'bytes %d-%d/%d'%(a,b,size)};self.data=data[a:b+1]
            def read(self,n):return self.data
            def __enter__(self):return self
            def __exit__(self,*a):pass
        def open_(request,**kw):
            a,b=map(int,request.headers['Range'][6:].split('-'));data=b'abc' if request.full_url.endswith('a') else b'def'
            return Response(a,b,3,data)
        with tempfile.TemporaryDirectory() as td:
            store=Store(dict(bytes=6,parts=[dict(asset='a',offset=0,bytes=3),dict(asset='b',offset=3,bytes=3)]),pathlib.Path(td)/'stream','unused');store.signed=lambda name:'https://test/'+name
            with patch.object(m.urllib.request,'urlopen',side_effect=open_):self.assertEqual(store.download_range(2,4),b'cde')
if __name__=='__main__':unittest.main()
