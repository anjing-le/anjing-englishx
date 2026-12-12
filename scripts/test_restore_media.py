import importlib.util,json,pathlib,sys,tempfile,unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'Sources/EnglishX/Resources/Processing'))
spec=importlib.util.spec_from_file_location('restore',pathlib.Path(__file__).resolve().parents[1]/'Sources/EnglishX/Resources/Processing/restore_media.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Tests(unittest.TestCase):
    def setUp(self):
        for mocked in (patch.object(m,'require_private'),patch.dict(m.os.environ,ENGLISHX_ARCHIVE_REPOSITORY='reader/lessons')):
            mocked.start();self.addCleanup(mocked.stop)
    def test_restore_keeps_existing_material_and_revision_order(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td);folder=root/'Library'/'clip';folder.mkdir(parents=True);archive=root/'Archive';archive.mkdir()
            package=folder/'clip.json';package.write_text('{}');(folder/'original.mp4').write_bytes(b'existing original')
            obj=dict(sha256='media');catalog=dict(schemaVersion=1,repository='reader/lessons',recovery=dict(sha256='index'),videos=[obj]);(archive/'catalog.json').write_text(json.dumps(catalog))
            full=dict(files=[dict(path='clip/media.mp4',sha256='media'),dict(path='clip/original.mp4',sha256='original')])
            def download(obj,target,repo):target.write_bytes(json.dumps(full).encode() if obj['sha256']=='index' else b'verified media')
            before=folder.stat().st_mtime_ns
            with patch.object(m,'download',side_effect=download):m.restore(package)
            self.assertEqual((folder/'media.mp4').read_bytes(),b'verified media')
            self.assertEqual((folder/'original.mp4').read_bytes(),b'existing original')
            self.assertEqual(folder.stat().st_mtime_ns,before)
    def test_batch_revision_restores_from_its_shared_recovery_index(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td);folder=root/'Library'/'new';folder.mkdir(parents=True);(root/'Archive').mkdir();package=folder/'clip.json';package.write_text('{}')
            catalog=dict(schemaVersion=1,repository='reader/lessons',recovery=dict(sha256='old-index'),videos=[dict(sha256='media')],increments=[dict(packageID='batch',packageIDs=['new'],recovery=dict(sha256='new-index'))])
            (root/'Archive/catalog.json').write_text(json.dumps(catalog));seen=[]
            def download(obj,target,repo):
                seen.append(obj['sha256'])
                target.write_bytes(json.dumps(dict(files=[dict(path='new/media.mp4',sha256='media')])).encode() if obj['sha256']=='new-index' else b'verified')
            with patch.object(m,'download',side_effect=download):m.restore(package)
            self.assertEqual(seen,['new-index','media']);self.assertEqual((folder/'media.mp4').read_bytes(),b'verified')
    def test_escape_path_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td);folder=root/'Library'/'clip';folder.mkdir(parents=True);(root/'Archive').mkdir();package=folder/'clip.json';package.write_text('{}')
            (root/'Archive/catalog.json').write_text(json.dumps(dict(schemaVersion=1,repository='reader/lessons',recovery=dict(sha256='index'),videos=[])))
            with patch.object(m,'download',side_effect=lambda _,p,repo:p.write_text(json.dumps(dict(files=[dict(path='../outside',sha256='bad')])))):
                with self.assertRaises(RuntimeError):m.restore(package)
if __name__=='__main__':unittest.main()
