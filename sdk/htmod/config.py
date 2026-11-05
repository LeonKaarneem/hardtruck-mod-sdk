import math
import re

from .errors import PatchError


CONFIG_DESTINATION = "game/usr/config.cfg"
DEFAULT_SENSITIVITY = 0.5
WINDOWS_CURSOR_COMPONENT = "windows_cursor"
WINDOWS_CURSOR_EXEC = b"exec windows_cursor.cfg\r\n"
WINDOWS_CURSOR_EXEC_LINE = re.compile(
    br'(?m)^[ \t]*exec[ \t]+windows_cursor\.cfg[ \t]*\r?\n'
)
SENSITIVITY_LINE = re.compile(
    br'(?m)^([ \t]*uset[ \t]+m_sensitivity[ \t]+")([^"\r\n]*)("[ \t]*\r?$)'
)


def sensitivity_value(existing):
    if not isinstance(existing, (bytes, bytearray)):
        return DEFAULT_SENSITIVITY
    matches = list(SENSITIVITY_LINE.finditer(existing))
    if len(matches) != 1:
        return DEFAULT_SENSITIVITY
    try:
        value = float(matches[0].group(2).decode("ascii"))
    except (UnicodeError, ValueError):
        return DEFAULT_SENSITIVITY
    if not math.isfinite(value) or value < 0:
        return DEFAULT_SENSITIVITY
    return value


def render_config(template, existing=None, selected=()):
    value = sensitivity_value(existing)
    template = WINDOWS_CURSOR_EXEC_LINE.sub(b"", template)
    matches = list(SENSITIVITY_LINE.finditer(template))
    if len(matches) != 1:
        raise PatchError("config template must contain exactly one m_sensitivity line")
    match = matches[0]
    if value == 0:
        value = 0.0
    rendered = f"{value:.6f}".encode("ascii")
    content = (
        template[:match.start(2)]
        + rendered
        + template[match.end(2):]
    )
    if WINDOWS_CURSOR_COMPONENT in selected:
        if not content.endswith((b"\n", b"\r")):
            content += b"\r\n"
        content += WINDOWS_CURSOR_EXEC
    return content
