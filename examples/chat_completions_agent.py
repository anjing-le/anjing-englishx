#!/usr/bin/env python3
"""Bridge EnglishX's command protocol to a trusted Chat Completions endpoint."""
import base64
import json
import os
from pathlib import Path
import sys
import urllib.error
import urllib.parse
import urllib.request

# Reuse the exact schema checks applied by the app, with no third-party packages.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Sources/EnglishX/Resources/Processing"))
from agent_provider import PROTOCOL, MAX_OUTPUT, strict_json, validate_output

DEFAULT_BASE = "http://127.0.0.1:1234/v1"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        # Both the Authorization header and the prompt belong only at this URL.
        return None


def endpoint():
    base = os.environ.get("ENGLISHX_CHAT_BASE_URL", DEFAULT_BASE)
    url = urllib.parse.urlsplit(base)
    if (not url.hostname or url.username is not None or url.query or url.fragment
            or "\\" in base or any(c.isspace() or not c.isprintable() for c in base)):
        raise ValueError()
    if url.scheme != "https" and not (
        url.scheme == "http" and url.hostname in ("127.0.0.1", "localhost", "::1")
    ):
        raise ValueError()
    if url.port == 0:
        raise ValueError()
    return base.rstrip("/") + "/chat/completions"


def content_part(item):
    if item["type"] == "text" and isinstance(item["text"], str):
        return {"type": "text", "text": item["text"]}
    if item["type"] != "localImage":
        raise ValueError()
    # Only accept the local JPEG frames produced by EnglishX, never a remote URL.
    path = Path(item["path"])
    if (not path.is_absolute() or path.parent.name != "character-frames"
            or path.is_symlink() or path.parent.is_symlink() or not path.is_file()
            or path.suffix.lower() != ".jpg" or path.stat().st_size > 2 * 1024 * 1024):
        raise ValueError()
    data = path.read_bytes()
    if not data.startswith(b"\xff\xd8\xff"):
        raise ValueError()
    image = "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")
    return {"type": "image_url", "image_url": {"url": image}}


def run(job):
    if job["protocol"] != PROTOCOL or not isinstance(job["model"], str) or not job["model"].strip():
        raise ValueError()
    url = endpoint()
    if job["operation"] == "check":
        # This describes what the adapter can encode, without contacting a model.
        return {"model": job["model"], "capabilities": ["text", "image"]}
    if job["operation"] != "generate":
        raise ValueError()
    schema = job["outputSchema"]
    content = [content_part(item) for item in job["input"]]
    body = {
        "model": job["model"],
        "messages": [
            {"role": "system", "content": job["instructions"]},
            {"role": "user", "content": content},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "englishx", "strict": True, "schema": schema},
        },
        "stream": False,
    }
    headers = {"Content-Type": "application/json"}
    key = os.environ.get("ENGLISHX_CHAT_API_KEY")
    if key:
        headers["Authorization"] = "Bearer " + key
    request = urllib.request.Request(url, json.dumps(body, ensure_ascii=False).encode(), headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(request, timeout=300) as response:
        raw = response.read(MAX_OUTPUT + 1)
    if len(raw) > MAX_OUTPUT:
        raise ValueError()
    choice = strict_json(raw.decode("utf-8"))["choices"][0]
    message = choice["message"]
    if choice["finish_reason"] != "stop" or message.get("refusal") or message.get("tool_calls"):
        raise ValueError()
    result = strict_json(message["content"])
    validate_output(result, schema)
    return result


if __name__ == "__main__":
    try:
        reply = run(strict_json(sys.stdin.buffer.read().decode("utf-8")))
        sys.stdout.buffer.write((json.dumps(reply, ensure_ascii=False) + "\n").encode())
    except urllib.error.HTTPError as error:
        print("Agent HTTP error", error.code, file=sys.stderr)
        sys.exit(1)
    except Exception:
        # Never print the request, file paths, upstream errors or credentials.
        print("Invalid EnglishX request or Chat Completions response.", file=sys.stderr)
        sys.exit(1)
