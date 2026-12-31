"""Run with: python -m unittest discover -s tests"""
import contextlib
import io
import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("OPENAI_API_KEY", "test-key")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from utils import translation  # noqa: E402

# Newline + `::`, `##[` in the middle of a line, and terminal escapes (ANSI, OSC 52, C1).
HOSTILE = "x\n::add-mask::a\r::error::b ##[add-mask]c \x1b[2J\x1b]52;c;aGk=\x07\x9b31m"


def _response(status_code=200, content="", text=""):
    response = mock.Mock(status_code=status_code, text=text)
    response.json.return_value = {"choices": [{"message": {"content": content}}]}
    return response


class TranslationLoggingTest(unittest.TestCase):
    def run_logged(self, response, func, *args):
        out = io.StringIO()
        with mock.patch.object(translation.requests, "post", return_value=response), \
                contextlib.redirect_stdout(out):
            result = func(*args)
        return result, out.getvalue()

    def assert_log_is_safe(self, log):
        for line in log.splitlines():
            self.assertFalse(line.lstrip().startswith("::"), repr(line))
            self.assertNotIn("##[", line)
        for char in "\r\x1b\x07\x9b":
            self.assertNotIn(char, log)

    def test_language_detection_escapes_llm_output(self):
        result, log = self.run_logged(
            _response(content=HOSTILE), translation.detect_language, "Hello, this is an English sentence.")
        self.assertEqual(result, "en")
        self.assert_log_is_safe(log)

    def test_language_detection_escapes_input_text(self):
        result, log = self.run_logged(
            _response(content="en"), translation.detect_language, "Hello there, world\n" + HOSTILE)
        self.assertEqual(result, "en")
        self.assert_log_is_safe(log)

    def test_incremental_translation_escapes_log_but_not_result(self):
        result, log = self.run_logged(
            _response(content=HOSTILE), translation.translate_incremental, "a", "b", "c", "ja")
        self.assertEqual(result, HOSTILE)
        self.assert_log_is_safe(log)

    def test_api_error_bodies_are_escaped(self):
        error = _response(status_code=500, text=HOSTILE)
        for func, args in (
            (translation.detect_language, ("Hello, this is an English sentence.",)),
            (translation.translate_text, ("Hello", "ja")),
            (translation.translate_incremental, ("a", "b", "c", "ja")),
        ):
            with self.subTest(func=func.__name__):
                _, log = self.run_logged(error, func, *args)
                self.assert_log_is_safe(log)

    def test_japanese_stays_readable(self):
        _, log = self.run_logged(
            _response(content="会議のノート"), translation.translate_incremental, "a", "b", "c", "ja")
        self.assertIn("会議のノート", log)


if __name__ == "__main__":
    unittest.main()
