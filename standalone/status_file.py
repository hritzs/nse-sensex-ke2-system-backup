"""Atomic telemetry publication with bounded Windows sharing-lock retries."""
from __future__ import annotations
import json
import logging
from pathlib import Path
import tempfile
import time

LOG = logging.getLogger(__name__)


class StatusWriter:
    def __init__(self, path):
        self.path = Path(path)

    def write(self, value):
        """Publish complete JSON or retain the previous file; run off the feed loop."""
        payload = json.dumps(value, indent=2, allow_nan=False)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                    prefix=self.path.name + ".", suffix=".tmp",
                    dir=self.path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(payload)
            for attempt in range(4):
                try:
                    temporary.replace(self.path)
                    return
                except PermissionError:
                    if attempt == 3:
                        raise
                    time.sleep(.02 * (attempt + 1))
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError as exc:
                    LOG.debug("Unable to remove temporary status file %s: %s", temporary, exc)
