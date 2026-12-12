import pathlib, sys, tempfile, unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'Sources/EnglishX/Resources/Processing'))
import archive_store as m
class Tests(unittest.TestCase):
    def test_split_resume_recovery_and_corruption_rejection(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td);source=root/'source.mp4';source.write_bytes(b'abcdefghi');scratch=root/'scratch';scratch.mkdir()
            assets=[];remote={};uploads=[]
            def gh(*args):
                path=pathlib.Path(args[3]);data=path.read_bytes();uploads.append(path.name);remote[path.name]=data
                assets.append(dict(name=path.name,size=len(data),digest='sha256:'+m.digest(path)))
            def run(argv,**kw):
                name=argv[argv.index('--pattern')+1];pathlib.Path(argv[argv.index('--output')+1]).write_bytes(remote[name]);return b''
            with patch.object(m,'REPO','reader/lessons'),patch.object(m,'require_private'),patch.object(m,'LIMIT',3),patch.object(m,'release',lambda tag:dict(assets=assets)),patch.object(m,'gh',side_effect=gh),patch.object(m,'run',side_effect=run):
                obj=m.upload(source,m.digest(source),scratch);self.assertEqual([x['offset'] for x in obj['parts']],[0,3,6]);self.assertEqual(len(uploads),3)
                self.assertEqual(m.upload(source,m.digest(source),scratch),obj);self.assertEqual(len(uploads),3)
                restored=m.verify(obj,scratch);self.assertEqual(restored.read_bytes(),source.read_bytes());restored.unlink()
                remote[obj['parts'][1]['asset']]=b'bad'
                with self.assertRaises(RuntimeError):m.verify(obj,scratch)
                self.assertEqual(source.read_bytes(),b'abcdefghi')
if __name__=='__main__':unittest.main()
