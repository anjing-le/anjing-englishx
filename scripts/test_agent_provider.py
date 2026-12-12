"""Offline contract tests: real subprocess adapter, synthetic transcript and media stubs."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

PROCESSING = Path(__file__).resolve().parents[1] / 'Sources/EnglishX/Resources/Processing'
sys.path.insert(0, str(PROCESSING))
import agent_provider as provider
import ingest
import review

ADAPTER = """
import json, pathlib, sys
data = json.load(sys.stdin)
assert data['protocol'] == 'englishx-agent-v1'
with open(sys.argv[1], 'a') as log:
    log.write(json.dumps(data) + '\\n')
if data['operation'] == 'check':
    assert set(data) == {'protocol', 'operation', 'model'}
    print(json.dumps(dict(model=data['model'], capabilities=sys.argv[2:])))
    sys.exit()
assert data['operation'] == 'generate' and data['instructions'] and data['effort'] == 'low'
source = json.loads(data['input'][0]['text'])
if 'targetSegmentIDs' in source:
    assert len(data['input']) == 7
    for item in data['input'][2::2]:
        assert item['type'] == 'localImage' and pathlib.Path(item['path']).read_bytes() == b'frame'
    result = dict(characters=[], assignments=[dict(segmentID=0, confidence='unknown',
                  characterID='', evidence='fixture', frameIDs=[])])
elif 'segments' in source:
    result = dict(words=[dict(id=w['id'], lemma=w['text'], partOfSpeech='词', meaningZh='义',
                         explanationZh='解释', phrase='') for s in source['segments'] for w in s['words']])
elif 'pronunciationRequests' in source:
    result = dict(words=[dict(id=w['id'], ipaUK='a', ipaUS='b') for w in source['pronunciationRequests']],
                  phrases=[dict(wordIDs=source['coreWordIDs'], meaningZh='当然', explanationZh='表示同意',
                                ipaUK='əv kɔːs', ipaUS='əv kɔrs')])
elif 'minWords' in source:
    result = dict(sentences=[dict(start=0, end=1, translationZh='当然。')])
else:
    result = dict(sentences=[dict(id=0, parts=[dict(text='当然。', indices=[0,1])])])
assert set(result) == set(data['outputSchema']['properties'])
print(json.dumps(result))
"""

CODEX = """#!/usr/bin/python3
import json, pathlib, sys
for line in sys.stdin:
    request = json.loads(line)
    with open(pathlib.Path(__file__).with_suffix('.log'), 'a') as log:
        log.write(request['method'] + '\\n')
    if 'id' not in request:
        continue
    method = request['method']
    if method == 'model/list':
        result = dict(data=[dict(id='alternate', inputModalities=['text'],
                      supportedReasoningEfforts=[dict(reasoningEffort='low')])])
    elif method == 'thread/start':
        assert request['params']['model'] == 'alternate'
        assert request['params']['ephemeral']
        result = dict(thread=dict(id='t1'), model='alternate')
    elif method == 'turn/start':
        assert request['params']['model'] == 'alternate'
        result = dict(turn=dict(id='r1'))
    else:
        result = {}
    print(json.dumps(dict(id=request['id'], result=result)), flush=True)
    if method == 'turn/start':
        item = dict(id='answer', type='agentMessage', phase='final_answer', text='{"value":1}')
        print(json.dumps(dict(method='item/completed', params=dict(item=item))), flush=True)
        print(json.dumps(dict(method='turn/completed', params=dict(turn=dict(id='r1',status='completed')))), flush=True)
"""


class ProviderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.library = self.root / 'Library'
        self.config = self.root / 'agent.json'
        self.log = self.root / 'events'
        self.script = self.root / 'my adapter.py'
        self.script.write_text(ADAPTER)
        self.command = dict(provider='command', model='test-model', executable=sys.executable,
                            arguments=[str(self.script), str(self.log), 'text'])
        self.config.write_text(json.dumps(self.command))

    def cli(self, *options):
        return subprocess.run([sys.executable, '-B', str(PROCESSING / 'agent_provider.py'),
                               '--library', str(self.library), *options], capture_output=True, text=True)

    def test_probe_without_user_content_and_config_without_execution(self):
        self.assertFalse(json.loads(self.cli().stdout)['checked'])
        self.assertFalse(self.log.exists())
        result = self.cli('--check', '--codex', '/missing/codex')
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(json.loads(result.stdout)['capabilities'], ['text'])
        self.assertEqual(json.loads(self.log.read_text())['operation'], 'check')
        self.assertFalse(self.library.exists())
        self.assertNotIn(str(self.script), result.stdout)
        self.assertFalse(provider.load(self.library).matches(dict(model='test-model')))

    def test_malformed_configuration_cannot_fall_back_to_codex(self):
        for value in ('{', 'null', '{"provider":"command","provider":"codex"}',
                      json.dumps(dict(self.command, provider='other')),
                      json.dumps(dict(self.command, arguments='untrusted shell')),
                      json.dumps(dict(self.command, executable='./command')),
                      json.dumps(dict(self.command, api_key='DO-NOT-LEAK'))):
            self.config.write_text(value)
            result = self.cli('--check')
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(json.loads(result.stdout)['ok'])
            self.assertNotIn('DO-NOT-LEAK', result.stdout)
        self.assertFalse(self.log.exists())
        self.config.unlink()
        agent = provider.load(self.library)
        self.assertTrue(agent.matches(dict(model=provider.DEFAULT_MODEL)))
        self.assertFalse(agent.matches(dict(model='other')))

    def test_cannot_publish_invalid_or_extra_fields_or_nonzero_exit(self):
        schema = ingest.object_schema({'id': {'type': 'integer'}})
        for response in ('{}', '{"id":true}', '{"id":3,"newField":42}', '{"id":1,"id":3}',
                         '{"id":NaN}', 'message {"id":3}', '[]', '{"id":3} {}'):
            self.script.write_text('print(' + repr(response) + ')')
            with self.assertRaises(RuntimeError):
                ingest.codex_json(provider.load(self.library), 'low', self.root, '', [], schema, 'bad')
            self.assertEqual(ingest.children, [])
        self.script.write_text("import sys;print('DO-NOT-LEAK',file=sys.stderr);sys.exit(1)")
        with self.assertRaises(RuntimeError) as caught:
            ingest.codex_json(provider.load(self.library), 'low', self.root, '', [], schema, 'bad')
        self.assertNotIn('DO-NOT-LEAK', str(caught.exception))
        self.assertFalse((self.root / 'bad.json').exists())

    def test_bounded_time_and_output(self):
        self.script.write_text('import time;time.sleep(10)')
        with self.assertRaisesRegex(RuntimeError, '超时'):
            provider.command_request(provider.load(self.library), 'check', ingest.children, .1)
        self.script.write_text("print('x'*10000)")
        with patch.object(provider, 'MAX_OUTPUT', 1024), self.assertRaisesRegex(RuntimeError, '过大'):
            provider.command_request(provider.load(self.library), 'check', ingest.children, 3)
        self.assertEqual(ingest.children, [])

    def test_missing_codex_fails_before_media_processing(self):
        self.config.write_text(json.dumps(dict(provider='codex', executable=str(self.root / 'missing'))))
        with self.assertRaisesRegex(RuntimeError, 'Codex'):
            self.run_import('speech')
        self.assertFalse((self.library / '.staging').exists())

    def test_codex_metadata_probe_and_generation_use_selected_model(self):
        self.script.write_text(CODEX)
        self.script.chmod(0o700)
        self.config.write_text(json.dumps(dict(provider='codex', model='alternate', executable=str(self.script))))
        result = self.cli('--check')
        self.assertEqual(json.loads(result.stdout)['efforts'], ['low'])
        self.assertEqual(self.script.with_suffix('.log').read_text().splitlines(),
                         ['initialize', 'initialized', 'account/read', 'model/list'])
        schema = ingest.object_schema(dict(value=dict(type='integer')))
        self.assertEqual(ingest.codex_json(provider.load(self.library), 'low', self.root,
                                          'prompt', [], schema, 'answer'), dict(value=1))
        self.assertEqual(ingest.children, [])

    def run_import(self, kind, attribution=None):
        source = self.root / 'sample.mp4'
        source.write_bytes(b'fixture only')
        args = types.SimpleNamespace(library=str(self.library), model='ggml-small.en.bin',
                                     source=str(source), kind=kind, effort='low', work='', title='Example', attribution=attribution)
        def media(argv, *args):
            if argv[0] == 'ffmpeg':
                Path(argv[-1]).write_bytes(b'frame')
        asr = dict(transcription=[dict(text='Of course.', tokens=[
            dict(text=' Of', t_dtw=10, p=.9), dict(text=' course.', t_dtw=50, p=.9)])])
        with patch.object(ingest, 'tool', side_effect=lambda name: name), patch.object(ingest, 'run', side_effect=media), \
                patch.object(ingest, 'ensure_model'), patch.object(ingest, 'read_asr', return_value=asr), \
                patch.object(ingest.subprocess, 'check_output', return_value=b'{"format":{"duration":"1"}}'), \
                patch.object(ingest, 'emit') as events:
            ingest.main(args)
        return Path(events.call_args.kwargs['package'])

    def test_explicit_attribution_overrides_adjacent_and_invalidates_cache(self):
        explicit = self.root / 'metadata.json'
        adjacent = self.root / 'sample.attribution.json'
        adjacent.write_text('{"invalid": true}')
        with self.assertRaisesRegex(RuntimeError, '来源资料'):
            self.run_import('speech', explicit)
        self.assertFalse(self.log.exists())
        data = dict(title='My recording', author='Test', credit='Example', source='source',
                    license='Owned', licenseURL='', modification='none')
        explicit.write_text(json.dumps(data))
        path = self.run_import('speech', explicit)
        self.assertEqual(self.run_import('speech', explicit), path)
        self.assertEqual((path.parent / 'thumbnail.jpg').read_bytes(), b'frame')
        self.assertEqual(json.loads((path.parent / 'attribution.json').read_text()), data)
        data['credit'] = 'Changed'
        explicit.write_text(json.dumps(data))
        newer = self.run_import('speech', explicit)
        self.assertNotEqual(newer, path)
        self.assertEqual(json.loads(newer.read_text())['attribution'], data)
        self.assertEqual(json.loads(path.read_text())['attribution']['credit'], 'Example')

    def test_all_stages_cache_and_nonfiction_review_without_images(self):
        path = self.run_import('speech')
        clip = json.loads(path.read_text())
        self.assertEqual(clip['agentProvider'], 'command')
        self.assertEqual(clip['model'], 'test-model')
        self.assertNotIn(str(self.script), path.read_text())
        self.assertEqual(clip['sentenceTranslations'][0]['semanticParts'][0]['wordIDs'], ['s0-w0','s0-w1'])
        self.assertEqual(clip['learningUnits'][0]['meaningZh'], '当然')
        self.assertEqual(clip['segments'][0]['words'][0]['analysis']['pronunciationUS'], 'b')
        self.assertEqual(self.run_import('speech'), path)
        self.assertEqual(len(self.log.read_text().splitlines()), 5)
        self.config.write_text(json.dumps(dict(self.command, model='second-model')))
        self.assertNotEqual(self.run_import('speech'), path)
        self.assertEqual(len(self.log.read_text().splitlines()), 10)
        edits = self.root / 'edits.json'
        edits.write_text(json.dumps(dict(schemaVersion=1, baseSHA256=ingest.digest(path),
                         segments=[dict(speakerName='Example', speakerConfirmed=True,
                                        words=clip['segments'][0]['words'])])))
        with patch.object(ingest, 'emit') as events, patch.object(ingest, 'identify_characters') as identify:
            review.main(types.SimpleNamespace(library=str(self.library), package=str(path),
                                              corrections=str(edits), effort='low'))
            identify.assert_not_called()
        revised = json.loads(Path(events.call_args.kwargs['package']).read_text())
        self.assertEqual(revised['model'], 'second-model')
        self.assertEqual(revised['segments'][0]['speaker'], 'Example')
        self.assertEqual(revised['characterFrames'], [])
        self.assertEqual(len(self.log.read_text().splitlines()), 15)
        self.assertNotIn('localImage', self.log.read_text())

    def test_visual_analysis_needs_explicit_image_capability(self):
        with self.assertRaisesRegex(RuntimeError, '图像'):
            self.run_import('fiction')
        self.assertFalse(list(self.library.glob('*/clip.json')))
        self.command['arguments'].append('image')
        self.config.write_text(json.dumps(self.command))
        path = self.run_import('fiction')
        self.assertEqual(len(json.loads(path.read_text())['characterFrames']), 3)
        self.assertEqual(self.log.read_text().count('localImage'), 3)
        self.assertEqual(len(self.log.read_text().splitlines()), 7)


if __name__ == '__main__':
    unittest.main()
