"""Track optional read command support without permanently blacklisting failures."""
from time import monotonic
from .protocol import UnsupportedCommandError, JudoError

OPTIONAL = frozenset({"5100", "5600", "5700", "0E00"})

class Capabilities:
    def __init__(self):
        self.status = {}
        self.until = {}

    def due(self, command):
        return monotonic() >= self.until.get(command, 0)

    def record(self, command, error=None):
        if error is None:
            self.status[command] = "supported"
            self.until.pop(command, None)
            return
        self.status[command] = str(error)
        if command in OPTIONAL:
            self.until[command] = monotonic() + (86400 if isinstance(error, UnsupportedCommandError) else 3600)

    def diagnostics(self):
        return {cmd: {"status": status, "retry_in_seconds": max(0, round(self.until.get(cmd, 0) - monotonic()))}
                for cmd, status in self.status.items()}
