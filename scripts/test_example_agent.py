"""Exercise the real adapter process against an in-memory loopback HTTP stub."""
import base64
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "examples" / "chat_completions_agent.py"
SCHEMA = {"type": "object", "properties": {"meaning": {"type": "string"}},
          "required": ["meaning"], "additionalProperties": False}
CHECK = {"protocol": "englishx-agent-v1", "operation": "check", "model": "test-only"}
GENERATE = dict(CHECK, operation="generate", effort="low", instructions="Read the words.",
                input=[{"type": "text", "text": "Hi"}], outputSchema=SCHEMA)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append((self.path, self.headers.get("Authorization"), data))
        if self.server.redirect:
            self.send_response(302)
            self.send_header("Location", "/wrong")
        else:
            self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"choices": [self.server.choice]}).encode())

    def do_GET(self):
        self.server.requests.append((self.path, self.headers.get("Authorization"), None))
        self.send_error(404)


class ChatAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = HTTPServer(("127.0.0.1", 0), Handler)
        cls.base = "http://127.0.0.1:%d/v1/" % cls.http.server_port
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.thread.join()
        cls.http.server_close()

    def setUp(self):
        self.http.requests = []
        self.http.redirect = False
        self.http.choice = dict(finish_reason="stop", message={"content": '{"meaning":"你好"}'})
        self.key = secrets.token_hex(16)

    def invoke(self, job, base=None):
        with tempfile.TemporaryDirectory() as cwd:
            return subprocess.run([sys.executable, str(ADAPTER)], cwd=cwd,
                                  input=json.dumps(job).encode(), capture_output=True, timeout=10,
                                  env={"ENGLISHX_CHAT_API_KEY": self.key,
                                       "ENGLISHX_CHAT_BASE_URL": base or self.base})

    def test_check_is_offline_and_rejects_insecure_endpoint(self):
        result = self.invoke(CHECK)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), dict(model=CHECK["model"], capabilities=["text", "image"]))
        for base in ["http://example.org", "https://foo@example.org", "https://example.org/v1?key=bad"]:
            self.assertNotEqual(self.invoke(CHECK, base).returncode, 0)
        self.assertFalse(self.http.requests)

    def test_image_text_and_strict_schema(self):
        with tempfile.TemporaryDirectory() as td:
            frame = Path(td) / "character-frames" / "s0-f0.jpg"
            frame.parent.mkdir()
            image = b"\xff\xd8\xff\xd9"
            frame.write_bytes(image)
            job = dict(GENERATE, input=GENERATE["input"] + [{"type": "localImage", "path": str(frame)}])
            result = self.invoke(job)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"meaning": "你好"})
        [(path, auth, data)] = self.http.requests
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(auth, "Bearer " + self.key)
        self.assertEqual(data["model"], CHECK["model"])
        self.assertEqual(data["messages"][0], dict(role="system", content=GENERATE["instructions"]))
        text, picture = data["messages"][1]["content"]
        self.assertEqual(text, GENERATE["input"][0])
        self.assertEqual(picture["image_url"]["url"], "data:image/jpeg;base64," + base64.b64encode(image).decode())
        self.assertTrue(data["response_format"]["json_schema"]["strict"])
        self.assertEqual(data["response_format"]["json_schema"]["schema"], SCHEMA)
        self.assertNotIn(td, json.dumps(data))

    def test_malformed_reply_and_truncated_generation_fail_closed(self):
        for choice in [
            dict(finish_reason="length", message=self.http.choice["message"]),
            dict(finish_reason="stop", message={"content": '{"meaning":42}'}),
            dict(finish_reason="stop", message={"content": '{"meaning":"a","meaning":"b"}'}),
            dict(finish_reason="stop", message={"content": self.key}),
        ]:
            self.http.choice = choice
            result = self.invoke(GENERATE)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(result.stdout)
            self.assertNotIn(self.key.encode(), result.stderr)

    def test_redirect_is_not_followed(self):
        self.http.redirect = True
        result = self.invoke(GENERATE)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(result.stdout)
        self.assertNotIn(self.key.encode(), result.stderr)
        self.assertEqual(len(self.http.requests), 1)


if __name__ == "__main__":
    unittest.main()
