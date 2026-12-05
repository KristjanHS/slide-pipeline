"""tokens2.py asks count_tokens for the measured B/token; no
network (`urlopen` patched)."""

import contextlib
import email.message
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deck"))
sys.path.insert(0, str(ROOT / "scripts/deck2"))

import tokens2  # noqa: E402


def run(argv, env):
    out, err = io.StringIO(), io.StringIO()
    with (
        mock.patch.dict("os.environ", env, clear=True),
        contextlib.redirect_stdout(out),
        contextlib.redirect_stderr(err),
    ):
        rc = tokens2.main(argv)
    return rc, out.getvalue(), err.getvalue()


def reply(payload):
    r = mock.MagicMock()
    r.__enter__.return_value.read.return_value = json.dumps(payload).encode()
    return r


class Tokens2(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pack = Path(self.tmp.name) / "deck2.md"
        self.pack.write_text("x" * 3500, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_request_shape(self):
        req = tokens2.request("pack text", "k")
        self.assertEqual(
            req.full_url, "https://api.anthropic.com/v1/messages/count_tokens"
        )
        self.assertEqual(req.get_method(), "POST")
        headers = {k.lower(): v for k, v in req.header_items()}
        self.assertEqual(
            headers,
            {
                "x-api-key": "k",
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
        )
        self.assertEqual(
            json.loads(req.data),
            {
                "model": tokens2.MODEL,
                "messages": [{"role": "user", "content": "pack text"}],
            },
        )

    def test_missing_key_exit_1(self):
        with mock.patch("urllib.request.urlopen") as urlopen:
            rc, _, err = run([str(self.pack)], {})
        self.assertEqual(rc, 1)
        self.assertIn("error: ANTHROPIC_API_KEY not set", err)
        self.assertNotIn("Traceback", err)
        urlopen.assert_not_called()

    def test_http_error_one_line(self):
        e = urllib.error.HTTPError(
            tokens2.API_URL,
            401,
            "Unauthorized",
            email.message.Message(),
            io.BytesIO(b'{"error":\n "bad key"}'),
        )
        with mock.patch("urllib.request.urlopen", side_effect=e):
            rc, out, err = run([str(self.pack)], {"ANTHROPIC_API_KEY": "k"})
        self.assertEqual(rc, 1)
        self.assertEqual(
            err.splitlines(), ['error: count_tokens HTTP 401: {"error": "bad key"}']
        )
        self.assertEqual(out, "")

    def test_bad_reply_one_line(self):
        for body in (b"<html>", b"{}", b'{"input_tokens": 0}'):
            r = mock.MagicMock()
            r.__enter__.return_value.read.return_value = body
            with mock.patch("urllib.request.urlopen", return_value=r):
                rc, out, err = run([str(self.pack)], {"ANTHROPIC_API_KEY": "k"})
            self.assertEqual((rc, out, len(err.splitlines())), (1, "", 1), body)
            self.assertTrue(err.startswith("error: count_tokens "), err)

    def test_prints_measured_ratio(self):
        with mock.patch(
            "urllib.request.urlopen", return_value=reply({"input_tokens": 1000})
        ):
            rc, out, err = run([str(self.pack)], {"ANTHROPIC_API_KEY": "k"})
        self.assertEqual(rc, 0, err)
        self.assertIn("1000 tokens · 3500 B · 3500 milli-B/token measured", out)
        self.assertIn("retune: MILLI_B_PER_TOK <= 3500", out)


if __name__ == "__main__":
    unittest.main()
