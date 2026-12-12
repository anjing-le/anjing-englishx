import hashlib,importlib.util,json,pathlib,sys,tempfile,types,unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'Sources/EnglishX/Resources/Processing'))
import pipeline_archive as m
class Tests(unittest.TestCase):
    def test_gui_worker_resolves_tools_with_minimal_path(self):
        from unittest.mock import MagicMock
        process=MagicMock();process.communicate.return_value=(b'{}',b'');process.returncode=0
        with patch.object(m.store.shutil,'which',return_value=None),patch.object(m.store.os,'access',side_effect=lambda p,mode:p=='/opt/homebrew/bin/gh'),patch.object(m.store.subprocess,'Popen',return_value=process) as launch:
            self.assertEqual(m.store.run(['gh','api','user']),b'{}')
            self.assertEqual(launch.call_args.args[0][0],'/opt/homebrew/bin/gh')
    def test_catalog_merge_keeps_other_packages_and_is_idempotent(self):
        old=dict(videos=[dict(videoID='old',sha256='a')],metadata={'kept':True},recovery={'kept':True},increments=[])
        receipt=dict(packageID='new',packageSHA256='manifest',videos=[dict(videoID='new',sha256='b')],metadata={},recovery={},objects=[])
        first=m.merge(old,receipt);second=m.merge(first,receipt)
        self.assertEqual(len(second['videos']),2);self.assertEqual(len(second['increments']),1);self.assertEqual(second['metadata'],old['metadata'])
        receipt['videos'][0]['sha256']='changed'
        with self.assertRaises(RuntimeError):m.merge(first,receipt)
    def setUp(self):
        repo=patch.object(m.store,'REPO','reader/lessons');repo.start();self.addCleanup(repo.stop)
        self.private=patch.object(m,'check');self.private.start();self.addCleanup(self.private.stop)
    def fixture(self,td):
        root=pathlib.Path(td).resolve();library=root/'Library';folder=library/('a'*32);folder.mkdir(parents=True);job=root/'job';job.mkdir()
        (folder/'media.mp4').write_bytes(b'video');(folder/'audio.wav').write_bytes(b'audio');(folder/'thumbnail.jpg').write_bytes(b'thumbnail')
        path=folder/'clip.json';path.write_text(json.dumps(dict(id=folder.name,processingRecipeVersion='complete-import-v1')))
        source=root/'input.mp4';source.write_bytes(b'video');(job/'task.json').write_text(json.dumps(dict(package=str(path),source=str(source))))
        sha=m.store.digest(path)
        receipt=dict(repository=m.store.REPO,packageID=folder.name,packageSHA256=sha,objects=[],metadata={},recovery={},videos=[])
        receipt['objects']=[dict(sha256=m.store.digest(folder/name),verified=True) for name in ('media.mp4','audio.wav')]
        (job/'receipt.json').write_text(json.dumps(receipt))
        plan=dict(packageID=folder.name,packageSHA256=sha,owned=[m.file_row(folder/'media.mp4'),m.file_row(folder/'audio.wav')],external=m.file_row(source))
        (job/'cleanup-plan.json').write_text(json.dumps(plan));catalog=dict(videos=[],increments=[{k:v for k,v in receipt.items() if k!='objects'}])
        return library,job,folder,source,catalog
    def test_no_cleanup_without_exact_confirmation_and_source_opt_in(self):
        with tempfile.TemporaryDirectory() as td:
            library,job,folder,source,catalog=self.fixture(td)
            with self.assertRaises(RuntimeError):m.cleanup(job,library,'wrong',False)
            self.assertTrue((folder/'media.mp4').exists())
            with patch.object(m,'get_catalog',return_value=(catalog,'sha')),patch.object(m,'remote_object'),patch.object(m.store,'run'),patch.object(m.time,'sleep'):
                m.cleanup(job,library,m.store.digest(job/'cleanup-plan.json'),False)
            self.assertTrue(source.exists());self.assertFalse((folder/'media.mp4').exists());self.assertEqual((folder/'thumbnail.jpg').read_bytes(),b'thumbnail')
    def test_changed_file_stops_before_any_deletion(self):
        with tempfile.TemporaryDirectory() as td:
            library,job,folder,source,catalog=self.fixture(td);(folder/'audio.wav').write_bytes(b'changed')
            with patch.object(m,'get_catalog',return_value=(catalog,'sha')),patch.object(m,'remote_object'):
                with self.assertRaises(RuntimeError):m.cleanup(job,library,m.store.digest(job/'cleanup-plan.json'),True)
            self.assertTrue(source.exists());self.assertTrue((folder/'media.mp4').exists())
    def test_interrupted_cleanup_can_resume_without_touching_retained_data(self):
        with tempfile.TemporaryDirectory() as td:
            library,job,folder,source,catalog=self.fixture(td);real=m.store.atomic
            def interrupted(path,data):
                if path.name=='cleanup-progress.json' and len(data.get('deleted',[]))==1:raise KeyboardInterrupt()
                real(path,data)
            common=[patch.object(m,'get_catalog',return_value=(catalog,'sha')),patch.object(m,'remote_object'),patch.object(m.store,'run'),patch.object(m.time,'sleep')]
            with common[0],common[1],common[2],common[3]:
                with patch.object(m.store,'atomic',side_effect=interrupted):
                    with self.assertRaises(KeyboardInterrupt):m.cleanup(job,library,m.store.digest(job/'cleanup-plan.json'),True)
                m.cleanup(job,library,m.store.digest(job/'cleanup-plan.json'),True)
            self.assertFalse(source.exists());self.assertTrue((folder/'thumbnail.jpg').exists());self.assertEqual(len(m.read(job/'cleanup-result.json')['deleted']),3)
    def test_publish_requires_native_playback_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            library,job,folder,source,catalog=self.fixture(td)
            with self.assertRaises(FileNotFoundError):m.publish(job,library)
            self.assertTrue((folder/'media.mp4').exists())
if __name__=='__main__':unittest.main()
