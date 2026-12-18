"""Console output with severity levels.

Every line carries a level, and a session prints the levels at or above its
threshold. The default threshold is "warning": a user sees the reports that ask
for something, and the timing and state notes stay out of the console.
QYI_LOG_LEVEL=debug (or info) lowers the threshold for a session, and
console.set_level does the same from Python.

console_print is the historical entry point. A line written through it without
a level is a debug note, because that is what nearly every one of them is; the
lines that report a real problem were moved onto console.warning and
console.error.
"""

import os
import sys

DEBUG = 10
INFO = 20
WARNING = 30
ERROR = 40
OFF = 100

LEVELS = {
    "debug": DEBUG,
    "info": INFO,
    "warning": WARNING,
    "error": ERROR,
    "off": OFF,
}

# What a session prints when nothing asks otherwise.
DEFAULT_LEVEL = WARNING


def _coerce_level(level) -> int:
    """Accept a level name or a level value."""
    if isinstance(level, str):
        name = level.strip().lower()
        if name not in LEVELS:
            raise ValueError(f"unknown console level: {level}")
        return LEVELS[name]
    return int(level)


def _level_from_env() -> int:
    name = os.environ.get("QYI_LOG_LEVEL", "").strip().lower()
    return LEVELS.get(name, DEFAULT_LEVEL)


class ConsoleColors:
    """ANSI colour codes."""

    HEADER = '\033[95m'
    BLUE = '\033[94m'
    GREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'
    WHITE = '\033[97m'
    DIM = '\033[90m'


class Console:
    """Writes levelled, coloured lines to Blender's console."""

    def __init__(self, encoding='gbk', level=None):
        self.encoding = encoding
        self.colors = ConsoleColors
        self.level = _level_from_env() if level is None else _coerce_level(level)

    def set_level(self, level) -> None:
        """Set the threshold from a name ('debug' ... 'off') or a level value."""
        self.level = _coerce_level(level)

    def _write(self, message, color_code, level):
        if level < self.level:
            return
        colored_message = f"{color_code}{message}{self.colors.ENDC}"
        sys.__stderr__.buffer.write(colored_message.encode(self.encoding))
        sys.__stderr__.flush()

    def _format_message(self, *args, **kwargs):
        sep = kwargs.get('sep', ' ')
        end = kwargs.get('end', '\n')
        return sep.join(str(arg) for arg in args) + end

    def _emit(self, color_code, level, *args, **kwargs):
        self._write(self._format_message(*args, **kwargs), color_code, level)

    def debug(self, *args, **kwargs):
        """Timing and state notes (dim)."""
        self._emit(self.colors.DIM, DEBUG, *args, **kwargs)

    def print(self, *args, **kwargs):
        """Plain output (white)."""
        self._emit(self.colors.WHITE, INFO, *args, **kwargs)

    def info(self, *args, **kwargs):
        """Progress and refusals (blue)."""
        self._emit(self.colors.BLUE, INFO, *args, **kwargs)

    def success(self, *args, **kwargs):
        """A step that worked (green)."""
        self._emit(self.colors.GREEN, INFO, *args, **kwargs)

    def warning(self, *args, **kwargs):
        """Something the user has to know about (yellow)."""
        self._emit(self.colors.WARNING, WARNING, *args, **kwargs)

    def error(self, *args, **kwargs):
        """An operation failed (red)."""
        self._emit(self.colors.FAIL, ERROR, *args, **kwargs)

    def header(self, *args, **kwargs):
        """A section title (purple)."""
        self._emit(self.colors.HEADER, INFO, *args, **kwargs)

    def bold(self, *args, **kwargs):
        """Emphasised output."""
        self._emit(self.colors.BOLD, INFO, *args, **kwargs)

    def underline(self, *args, **kwargs):
        """Underlined output."""
        self._emit(self.colors.UNDERLINE, INFO, *args, **kwargs)

    def custom(self, *args, color=ConsoleColors.WHITE, level=INFO, **kwargs):
        """Output with a chosen colour and level."""
        self._emit(color, _coerce_level(level), *args, **kwargs)


# One shared instance, so a session has one threshold.
console = Console('utf8')

_LEVEL_COLORS = {
    DEBUG: ConsoleColors.DIM,
    INFO: ConsoleColors.WHITE,
    WARNING: ConsoleColors.WARNING,
    ERROR: ConsoleColors.FAIL,
}


def console_print(*args, level=DEBUG, **kwargs):
    """Print one line at the given level; a line without one is a debug note."""
    value = _coerce_level(level)
    console.custom(*args, color=_LEVEL_COLORS.get(value, ConsoleColors.WHITE),
                   level=value, **kwargs)


def console_jupyter_print(*args, **kwargs):
    print(*args, **kwargs)
    console_print(*args, **kwargs)
