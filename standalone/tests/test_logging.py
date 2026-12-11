import io
import logging
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from standalone.logging_utils import configure_file_logging, LogStream, uvicorn_config


class WindowedLoggingTests(unittest.TestCase):
    def test_uvicorn_config_accepts_missing_console_streams(self):
        root = logging.getLogger()
        handlers, level = root.handlers[:], root.level
        names = ("uvicorn", "uvicorn.error", "uvicorn.access")
        levels = {name: logging.getLogger(name).level for name in names}
        try:
            with tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / "launcher.log"
                with patch.object(sys, "stdout", None), patch.object(sys, "stderr", None):
                    config = uvicorn_config(object(), log_level="info")
                    self.assertIsNone(config.log_config)
                    configure_file_logging(path, "launcher")
                    self.assertIsInstance(sys.stdout, LogStream)
                    self.assertIsInstance(sys.stderr, LogStream)
                    self.assertFalse(sys.stdout.isatty())
                    print("windowed output")
                    logging.getLogger("uvicorn.error").info("server diagnostic")
                for handler in root.handlers:
                    handler.flush()
                contents = path.read_text(encoding="utf-8")
                self.assertIn("windowed output", contents)
                self.assertIn("server diagnostic", contents)
                for handler in root.handlers:
                    handler.close()
        finally:
            root.handlers = handlers
            root.setLevel(level)
            for name in names:
                logging.getLogger(name).setLevel(levels[name])

    def test_console_streams_are_preserved_and_worker_redirect_is_explicit(self):
        root = logging.getLogger()
        handlers, level = root.handlers[:], root.level
        try:
            with tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / "worker.log"
                with patch.object(sys, "stdout", io.StringIO()) as stdout, \
                     patch.object(sys, "stderr", io.StringIO()) as stderr:
                    configure_file_logging(path, "launcher")
                    self.assertIs(sys.stdout, stdout)
                    self.assertIs(sys.stderr, stderr)
                    configure_file_logging(path, "worker", redirect_streams=True)
                    print("worker diagnostic")
                    self.assertIsInstance(sys.stdout, LogStream)
                for handler in root.handlers:
                    handler.flush()
                self.assertIn("worker diagnostic", path.read_text(encoding="utf-8"))
                for handler in root.handlers:
                    handler.close()
        finally:
            root.handlers = handlers
            root.setLevel(level)


if __name__ == "__main__":
    unittest.main()
