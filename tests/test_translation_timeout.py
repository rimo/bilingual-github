"""Run with: python -m unittest discover -s tests"""
import contextlib
import io
import os
import socket
import sys
import unittest
from unittest import mock

os.environ.setdefault("OPENAI_API_KEY", "test-key")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from utils import translation  # noqa: E402

CALLS = (
    (translation.detect_language, ("Hello, this is an English sentence.",)),
    (translation.translate_text, ("Hello", "ja")),
    (translation.translate_incremental, ("a", "b", "c", "ja")),
)


class TranslationTimeoutTest(unittest.TestCase):
    def test_every_openai_request_has_a_timeout(self):
        for func, args in CALLS:
            with self.subTest(func=func.__name__), \
                    mock.patch.object(translation.requests, "post", side_effect=RuntimeError) as post, \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                func(*args)
                self.assertIsNotNone(post.call_args[1].get("timeout"))

    def test_translation_returns_none_when_api_never_answers(self):
        real_post = translation.requests.post
        with socket.create_server(("127.0.0.1", 0)) as server:
            url = "http://127.0.0.1:%d/" % server.getsockname()[1]

            def post(_url, **kwargs):
                self.assertIsNotNone(kwargs.get("timeout"))
                return real_post(url, **dict(kwargs, timeout=0.2))

            for func, args in CALLS[1:]:
                with self.subTest(func=func.__name__), \
                        mock.patch.object(translation.requests, "post", side_effect=post) as mocked, \
                        contextlib.redirect_stdout(io.StringIO()) as out, \
                        contextlib.redirect_stderr(io.StringIO()):
                    self.assertIsNone(func(*args))
                    self.assertEqual(mocked.call_count, 1)
                    self.assertIn("Read timed out", out.getvalue())


if __name__ == "__main__":
    unittest.main()
