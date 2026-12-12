import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import englishx
spec = importlib.util.spec_from_file_location('release', Path(__file__).with_name('check-public.py'))
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class PublicImportTests(unittest.TestCase):
    def test_index_rejects_local_material_and_embedded_ids(self):
        for name in ['.local/readme.md', 'Jobs/state.json', 'demo.attribution.json', 'clip.json',
                     'demo.mov', 'config/agent.json', 'Resources/AppIcon-cutout.png']:
            self.assertIsNotNone(release.reason(name, b'data'))
        for value in [b'a' * 32, b'ghp_' + b'A' * 36, b'/Users' + b'/someone/file']:
            self.assertIsNotNone(release.reason('guide.md', value))
        self.assertIsNone(release.reason('prompt.md', b'hello'))

    def test_unverified_clip_or_missing_media_never_returns_success(self):
        with tempfile.TemporaryDirectory() as root:
            library = Path(root).resolve() / 'Library'
            path = library / 'abc' / 'clip.json'
            path.parent.mkdir(parents=True)
            path.write_text('{}')
            result = subprocess.CompletedProcess([], 0, json.dumps({'ok': True, 'id': 'abc', 'duration': 1}))
            with patch.object(englishx.subprocess, 'run', return_value=result):
                with self.assertRaisesRegex(RuntimeError, 'No local media'):
                    englishx.verify('test', library, path)
                with self.assertRaisesRegex(RuntimeError, 'published'):
                    englishx.verify('test', library.parent, path)
                path.with_name('media.mp4').write_bytes(b'fixture')
                with patch.object(englishx.subprocess, 'check_output',
                                  return_value=b'{"streams":[{"codec_type":"video"}]}'):
                    with self.assertRaisesRegex(RuntimeError, 'duration'):
                        englishx.verify('test', library, path)

    def test_isolated_home_must_be_absolute(self):
        with patch.dict(os.environ, ENGLISHX_HOME='relative'):
            with self.assertRaises(RuntimeError):
                englishx.home()
