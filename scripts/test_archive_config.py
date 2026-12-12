"""Exercise opt-in, bootstrap and portable recovery without real media or credentials."""
import base64
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'Sources/EnglishX/Resources/Processing'))
import archive_config
import archive_store as store
import pipeline_archive as pipeline
import restore_archive


class ArchiveConfigTests(unittest.TestCase):
    repo = 'reader/lessons'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve()
        self.archive = self.root / 'Archive'
        self.archive.mkdir()
        for mocked in (patch.dict(os.environ, {'ENGLISHX_HOME': str(self.root)}),
                       patch.object(store, 'REPO', None)):
            mocked.start()
            self.addCleanup(mocked.stop)
        os.environ.pop('ENGLISHX_ARCHIVE_REPOSITORY', None)
        self.settings = self.archive / 'repository.txt'
        self.catalog = dict(schemaVersion=1, repository=self.repo, videos=[], increments=[])

    def test_new_install_and_legacy_catalog_cannot_enable_upload(self):
        with patch.object(store, 'api') as api:
            with self.assertRaises(RuntimeError):
                pipeline.check()
            store.atomic(self.archive / 'catalog.json', self.catalog)
            self.assertEqual(archive_config.repository(reading=True), self.repo)
            with self.assertRaises(RuntimeError):
                pipeline.check()
            api.assert_not_called()

    def test_invalid_conflicting_or_swapped_repositories_do_not_contact_github(self):
        with patch.object(store, 'api') as api:
            for value in ('', 'user/..', 'owner', 'user/repo?a=1', 'user/org/repo', 'https://example.com/owner/repo'):
                self.settings.write_text(value)
                with self.assertRaises(RuntimeError):
                    pipeline.check()
            self.settings.write_text(self.repo)
            store.atomic(self.root / 'task.json', dict(archiveRepository='other/lessons'))
            with self.assertRaises(RuntimeError):
                pipeline.check(self.root, self.root / 'Library')
            store.atomic(self.archive / 'catalog.json', self.catalog)
            os.environ['ENGLISHX_ARCHIVE_REPOSITORY'] = 'other/lessons'
            with self.assertRaises(RuntimeError):
                pipeline.check()
            api.assert_not_called()

    def test_only_exact_private_repository_is_accepted(self):
        self.settings.write_text(self.repo + '\n')
        private = dict(full_name=self.repo, private=True, visibility='private')
        with patch.object(store, 'api') as api:
            for invalid in (dict(private, visibility='internal'), dict(private, private=False),
                            dict(private, full_name='redirect/lessons'), {}):
                api.return_value = invalid
                with self.assertRaises(RuntimeError):
                    pipeline.check()
                self.assertIsNone(store.REPO)
            api.return_value = private
            pipeline.check()
            self.assertEqual(store.REPO, self.repo)

    def test_missing_catalog_is_different_from_permission_or_network_failure(self):
        store.REPO = self.repo
        for status in (403, 404, 500):
            failure = subprocess.CalledProcessError(1, [], stderr=f'HTTP {status}'.encode())
            with patch.object(store, 'api', side_effect=failure), patch.object(store, 'gh') as gh:
                with self.assertRaises(subprocess.CalledProcessError):
                    pipeline.get_catalog()
                if status == 404:
                    self.assertEqual(pipeline.get_catalog(allow_create=True), (self.catalog, None))
                else:
                    with self.assertRaises(subprocess.CalledProcessError):
                        pipeline.get_catalog(allow_create=True)
                    with self.assertRaises(subprocess.CalledProcessError):
                        store.release('test')
                    gh.assert_not_called()

    def test_first_video_publication_readback_and_recovery(self):
        library = self.root / 'Library'
        folder = library / ('a' * 32)
        folder.mkdir(parents=True)
        job = self.root / 'job'
        job.mkdir()
        self.settings.write_text(self.repo)
        package = folder / 'clip.json'
        (folder / 'media.mp4').write_bytes(b'video')
        (folder / 'audio.wav').write_bytes(b'audio')
        (folder / 'thumbnail.jpg').write_bytes(b'thumbnail')
        store.atomic(package, dict(id=folder.name, processingRecipeVersion='complete-import-v1'))
        store.atomic(job / 'task.json', dict(archiveRepository=self.repo, package=str(package), source=str(self.root / 'missing')))
        objects = {}
        remote = {}

        def api(endpoint):
            if endpoint == 'repos/' + self.repo:
                return dict(private=True, visibility='private', full_name=self.repo)
            self.assertEqual(endpoint, 'repos/' + self.repo + '/contents/catalog.json')
            if not remote:
                raise subprocess.CalledProcessError(1, [], stderr=b'HTTP 404')
            raw = remote['catalog']
            sha = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
            return dict(sha=sha, encoding='base64', content=base64.b64encode(raw).decode())

        def upload(file, sha, work):
            objects[sha] = file.read_bytes()
            return dict(repository=self.repo, sha256=sha)

        def verify(obj, work, video=False):
            target = work / 'recovered.bin'
            target.write_bytes(objects[obj['sha256']])
            return target

        def put(args, input):
            self.assertEqual(args[:4], ['gh', 'api', '--method', 'PUT'])
            body = json.loads(input)
            self.assertNotIn('sha', body)
            remote['catalog'] = base64.b64decode(body['content'])

        def download(obj, destination, repo):
            self.assertEqual(repo, self.repo)
            destination.write_bytes(objects[obj['sha256']])

        with patch.object(store, 'api', side_effect=api), patch.object(store, 'run', side_effect=put), \
             patch.object(store, 'upload', side_effect=upload), patch.object(store, 'verify', side_effect=verify), \
             patch.object(pipeline, 'emit'), patch.object(restore_archive, 'download', side_effect=download):
            pipeline.prepare(job, library)
            store.atomic(job / 'native-proof.json', dict(packageID=folder.name, sha256=store.digest(folder / 'media.mp4'),
                                                       nativeAVPlayerVerified=True))
            pipeline.publish(job, library)
            self.assertTrue((job / 'cleanup-plan.json').exists())
            published = json.loads(remote['catalog'])
            self.assertEqual(pipeline.read(self.archive / 'catalog.json'), published)
            self.assertNotIn('recovery', published)
            destination = self.root / 'recovery' / 'Library'
            work = self.root / 'work'
            work.mkdir()
            self.assertEqual(restore_archive.restore(published, destination, work), 2)
            self.assertEqual((destination / folder.name / 'clip.json').read_bytes(), package.read_bytes())
            self.assertFalse((destination / folder.name / 'media.mp4').exists())
            published['increments'][0]['repository'] = 'wrong/owner'
            with self.assertRaises(RuntimeError):
                pipeline.require_published(published, pipeline.read(job / 'receipt.json'))


if __name__ == '__main__':
    unittest.main()
