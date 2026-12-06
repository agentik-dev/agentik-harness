"""term: the one writer. Every byte a person reads leaves through here, by message id or surface helper.

Each stream is judged alone, by isatty: on a terminal a status is a glyph, colour may be on across
four tiers (ColorTrue, Color256, Color16, ColorNone), and a table, reading or refusal card is laid
out to the width (`COLUMNS`, else the terminal's own, else 80): a long cell wraps inside its column
and a path or a command that does not fit goes whole under its row, so neither is cut; off one a
status is a word (ok, warn, FAIL, note, unknown, step), with no escape byte and no redraw.
NO_COLOR set to a value, TERM=dumb or --no-color turns colour off; the glyphs stay. CI or
--accessible / *_ACCESSIBLE stops live redraws while keeping static layout. Columns are
left-aligned, two spaces apart; a name is bold, a path or a hint dim; nothing is told by colour
alone (`visible(screen) == no_color`).

A stream that is closed, or whose reader has gone, takes nothing more and raises nothing, at a
write or at the interpreter's exit; a character a stream cannot encode is replaced; a value has
its control characters (C0, DEL, C1) removed, so no file or variable puts an escape byte out; a
tab or a line break in it is one space, and the line and direction controls (U+2028, U+2029,
U+202A to U+202E, U+2066 to U+2069) and the zero-width characters (U+200B to U+200F, U+FEFF) are
removed. `put` is the one write with no line break, and the one that need not wait (row
sc12-picker R1): the picker draws through it.
"""
import json
import os
import re
import select
import sys
import unicodedata

from . import catalogue

RESET = "\x1b[0m"
BOLD = "\x1b[1m"
DIM = "\x1b[2m"
RED = "\x1b[31m"
GREEN = "\x1b[32m"
YELLOW = "\x1b[33m"
MAGENTA = "\x1b[35m"
CYAN = "\x1b[36m"

SURFACE_SCREEN = "screen"
SURFACE_PLAIN = "plain"
SURFACE_JSON = "json"

ColorNone = "none"
Color16 = "16"
Color256 = "256"
ColorTrue = "truecolor"


class ColorTier:
    ColorNone = ColorNone
    Color16 = Color16
    Color256 = Color256
    ColorTrue = ColorTrue
    ALL = (ColorNone, Color16, Color256, ColorTrue)


TokenAccent = "accent"
TokenOK = "ok"
TokenWarn = "warn"
TokenBroken = "broken"
TokenUnknown = "unknown"
TokenInfo = "info"
TokenMuted = "muted"
TokenRule = "rule"
TokenTitle = "title"

TOKENS = (
    TokenAccent,
    TokenOK,
    TokenWarn,
    TokenBroken,
    TokenUnknown,
    TokenInfo,
    TokenMuted,
    TokenRule,
    TokenTitle,
)


def rgb_sgr(r, g, b):
    """24-bit foreground SGR escape sequence."""
    return "\x1b[38;2;%d;%d;%dm" % (int(r), int(g), int(b))


def ansi256_sgr(code):
    """256-color foreground SGR escape sequence."""
    return "\x1b[38;5;%dm" % int(code)


PALETTES = {
    ColorNone: {tok: "" for tok in TOKENS},
    Color16: {
        TokenAccent: CYAN,
        TokenOK: GREEN,
        TokenWarn: YELLOW,
        TokenBroken: RED,
        TokenUnknown: MAGENTA,
        TokenInfo: CYAN,
        TokenMuted: DIM,
        TokenRule: DIM,
        TokenTitle: BOLD,
    },
    Color256: {
        TokenAccent: ansi256_sgr(81),
        TokenOK: ansi256_sgr(78),
        TokenWarn: ansi256_sgr(214),
        TokenBroken: ansi256_sgr(203),
        TokenUnknown: ansi256_sgr(177),
        TokenInfo: ansi256_sgr(117),
        TokenMuted: ansi256_sgr(245),
        TokenRule: ansi256_sgr(240),
        TokenTitle: BOLD + ansi256_sgr(255),
    },
    ColorTrue: {
        TokenAccent: rgb_sgr(56, 189, 248),
        TokenOK: rgb_sgr(52, 211, 153),
        TokenWarn: rgb_sgr(251, 191, 36),
        TokenBroken: rgb_sgr(248, 113, 113),
        TokenUnknown: rgb_sgr(192, 132, 252),
        TokenInfo: rgb_sgr(125, 211, 252),
        TokenMuted: rgb_sgr(148, 163, 184),
        TokenRule: rgb_sgr(71, 85, 105),
        TokenTitle: BOLD + rgb_sgr(241, 245, 249),
    },
}

STATE_TOKEN = {
    "ok": TokenOK,
    "done": TokenOK,
    "warn": TokenWarn,
    "attention": TokenWarn,
    "drift": TokenWarn,
    "held": TokenWarn,
    "fail": TokenBroken,
    "broken": TokenBroken,
    "refused": TokenBroken,
    "failed": TokenBroken,
    "unknown": TokenUnknown,
    "waiting": TokenInfo,
    "note": TokenInfo,
    "skipped": TokenMuted,
    "transition": TokenAccent,
}

GLYPH = {
    "ok": "\u2713",
    "warn": "!",
    "fail": "\u2717",
    "note": "\u00b7",
    "unknown": "?",
    "transition": "\u2192",
}
ASCII_GLYPH = {
    "ok": "+",
    "warn": "!",
    "fail": "x",
    "note": ".",
    "unknown": "?",
    "transition": ">",
}
WORD = {
    "ok": "ok",
    "warn": "warn",
    "fail": "FAIL",
    "note": "note",
    "unknown": "unknown",
    "transition": "step",
}
MARK_SGR = {
    "ok": "32",
    "warn": "33",
    "fail": "31",
    "note": "36",
    "unknown": "35",
    "transition": "36",
}
STYLE_SGR = {"name": "1", "path": "2", "hint": "2"}

SPINNER_UTF8 = ("\u280b", "\u2819", "\u2839", "\u2838", "\u283c", "\u2834", "\u2826", "\u2827", "\u2807", "\u280f")
SPINNER_ASCII = ("|", "/", "-", "\\")


class GlyphSet:
    """Sealed glyph and structural chrome set for either UTF-8 or 1-column ASCII mode."""

    def __init__(self, data):
        self._data = dict(data)
        for key, val in self._data.items():
            setattr(self, key, val)

    def __getitem__(self, key):
        return self._data[key]

    def get(self, key, default=None):
        return self._data.get(key, default)

    def mark(self, state):
        st = str(state or "").lower()
        if st in ("ok", "done"):
            return self.done
        if st in ("fail", "broken", "failed", "refused"):
            return self.broken
        if st in ("warn", "attention", "drift", "held"):
            return self.attention
        if st in ("note", "progress", "waiting", "skipped"):
            return self.progress
        if st == "transition":
            return self.transition
        return self.unknown

    def light(self, grade, mode=None):
        pal = palette_for(mode if mode is not None else Color16)
        g = str(grade or "").lower()
        if g == "healthy":
            return self.light_on, pal[TokenOK]
        if g == "degraded":
            return self.light_on, pal[TokenWarn]
        if g == "unhealthy":
            return self.light_on, pal[TokenBroken]
        if g == "needs you":
            return self.attention, pal[TokenWarn]
        return self.light_off, pal[TokenMuted]


GLYPHS_UTF8 = GlyphSet({
    "ok": "\u2713",
    "done": "\u2713",
    "fail": "\u2717",
    "broken": "\u2717",
    "warn": "!",
    "attention": "!",
    "unknown": "?",
    "question": "?",
    "note": "\u00b7",
    "progress": "\u00b7",
    "transition": "\u2192",
    "light_on": "\u25cf",
    "light_off": "\u25cb",
    "cursor": "\u276f",
    "spinner": SPINNER_UTF8,
    "bar_done": "\u2501",
    "bar_left": "\u2500",
    "rule": "\u2500",
    "accent": "\u2502",
    "tree_branch": "\u251c\u2500",
    "tree_last": "\u2514\u2500",
    "tree_stem": "\u2502 ",
    "ellipsis": "\u2026",
})

GLYPHS_ASCII = GlyphSet({
    "ok": "+",
    "done": "+",
    "fail": "x",
    "broken": "x",
    "warn": "!",
    "attention": "!",
    "unknown": "?",
    "question": "?",
    "note": ".",
    "progress": ".",
    "transition": ">",
    "light_on": "*",
    "light_off": "o",
    "cursor": ">",
    "spinner": SPINNER_ASCII,
    "bar_done": "#",
    "bar_left": "-",
    "rule": "-",
    "accent": "|",
    "tree_branch": "|-",
    "tree_last": "`-",
    "tree_stem": "| ",
    "ellipsis": "...",
})


class Mode:
    """Resolved output surface, color tier, redraw, prompt, and ASCII policy for one run."""

    def __init__(self, surface=SURFACE_SCREEN, redraw=True, prompt=False, color=True,
                 tier=Color16, ascii=False):
        self.surface = surface
        self.redraw = bool(redraw)
        self.prompt = bool(prompt)
        self.tier = tier if color and tier in PALETTES and tier != ColorNone else (Color16 if color else ColorNone)
        self.color = self.tier != ColorNone
        self.ascii = bool(ascii)

    def effective_tier(self):
        if not self.color:
            return ColorNone
        return self.tier if self.tier != ColorNone else Color16

    def as_dict(self):
        return {
            "surface": self.surface,
            "redraw": self.redraw,
            "prompt": self.prompt,
            "color": self.color,
            "tier": self.effective_tier(),
            "ascii": self.ascii,
        }


TRUECOLOR_TERMS = ("kitty", "ghostty", "wezterm", "alacritty", "iterm", "rio")


def detect_color_tier(colorterm="", term=""):
    """Detect ColorTrue, Color256, or Color16 when color is enabled."""
    ct = str(colorterm or "").lower()
    if "truecolor" in ct or "24bit" in ct:
        return ColorTrue
    t = str(term or "").lower()
    for kw in TRUECOLOR_TERMS:
        if kw in t:
            return ColorTrue
    if "256color" in t:
        return Color256
    return Color16


def utf8_locale(env=None):
    """Whether the effective character locale (LC_ALL, else LC_CTYPE, else LANG) names UTF-8."""
    env = {} if env is None else env
    for key in ("LC_ALL", "LC_CTYPE", "LANG"):
        val = env.get(key)
        if val:
            low = str(val).lower()
            return "utf-8" in low or "utf8" in low
    return True


def _is_accessible_env(env, accessible_env=None):
    if env.get("CLI_ACCESSIBLE"):
        return True
    if accessible_env:
        return bool(env.get(accessible_env))
    for key, val in env.items():
        if isinstance(key, str) and key.endswith("_ACCESSIBLE") and val:
            return True
    return False


def choose_mode(plain=False, json_mode=False, no_color=False, force_color=False,
                ascii_mode=False, accessible=False, no_input=False,
                stdout_tty=False, stdin_tty=False, env=None, accessible_env=None):
    """Resolve Mode from flags, stream ends, and injected environment."""
    if json_mode and plain:
        raise ValueError("refused: --json and --plain are two surfaces; give one")
    env = {} if env is None else env
    if json_mode:
        surface = SURFACE_JSON
    elif plain or not stdout_tty:
        surface = SURFACE_PLAIN
    else:
        surface = SURFACE_SCREEN

    is_acc = bool(accessible) or _is_accessible_env(env, accessible_env=accessible_env)
    is_ci = bool(env.get("CI"))
    term_val = str(env.get("TERM") or "")

    redraw = (surface == SURFACE_SCREEN) and (not is_acc) and (not is_ci) and (term_val != "dumb")
    color_on = (bool(force_color) and not plain and not json_mode) or (
        surface == SURFACE_SCREEN and not no_color and not env.get("NO_COLOR") and term_val != "dumb"
    )
    tier = detect_color_tier(env.get("COLORTERM", ""), term_val) if color_on else ColorNone
    prompt = bool(stdout_tty and stdin_tty and not no_input and not json_mode)
    use_ascii = bool(ascii_mode or term_val == "dumb" or not utf8_locale(env))
    return Mode(
        surface=surface,
        redraw=redraw,
        prompt=prompt,
        color=(tier != ColorNone),
        tier=tier,
        ascii=use_ascii,
    )


def glyphs_for(mode_or_ascii=False):
    """Return GLYPHS_ASCII when mode_or_ascii requests ASCII, else GLYPHS_UTF8."""
    if isinstance(mode_or_ascii, Mode):
        return GLYPHS_ASCII if mode_or_ascii.ascii else GLYPHS_UTF8
    return GLYPHS_ASCII if bool(mode_or_ascii) else GLYPHS_UTF8


def _tier_of(mode_or_tier):
    if isinstance(mode_or_tier, Mode):
        return mode_or_tier.effective_tier()
    if mode_or_tier in PALETTES:
        return mode_or_tier
    return ColorNone


def palette_for(mode_or_tier):
    """Semantic SGR dictionary for a Mode or ColorTier."""
    return PALETTES[_tier_of(mode_or_tier)]


def fg_escape(mode_or_tier, token):
    """Foreground SGR escape sequence for token at mode_or_tier, or empty string."""
    return palette_for(mode_or_tier).get(token, "")


def bold_fg_escape(mode_or_tier, token):
    """Bold foreground SGR escape sequence for token at mode_or_tier, or empty string."""
    fg = fg_escape(mode_or_tier, token)
    if not fg:
        return ""
    if BOLD in fg:
        return fg
    return fg + BOLD


def paint_token(text, token, mode_or_tier):
    """Wrap text in token's SGR and RESET when color is active; else return text untouched."""
    if not text:
        return ""
    attr = fg_escape(mode_or_tier, token)
    if not attr:
        return text
    return attr + text + RESET


def state_color_escape(state, mode_or_tier):
    """Tiered SGR escape sequence for a semantic state."""
    tok = STATE_TOKEN.get(str(state or "").lower(), TokenWarn)
    return fg_escape(mode_or_tier, tok)


GAP = "  "
LEAD = 6  # a value not ours to break stands whole at this column under its line (design/23 V11)
FALLBACK_WIDTH = 80
LEAST_WIDTH = 40  # a terminal's width under this is taken as this (row sc3-table R1)
LAST_ROOM = 24  # a last column with less room puts a long last cell under its row (R5)
ROW_LABEL = 11
ROW_COL = 2 + ROW_LABEL + 1
FINDING_WIDTH = 60
WIRE_WIDTH = 120
ZERO_WIDTH = ("Mn", "Me", "Cf")
CONTROL = re.compile("[\x00-\x1f\x7f-\x9f]")
JSON_CONTROL = re.compile("[\x00-\x09\x0b-\x1f\x7f-\x9f]")  # a line break survives, escaped


LINE_CONTROL = re.compile("[\u2028\u2029\u202a-\u202e\u2066-\u2069]")  # line and direction controls
ZERO_CONTROL = re.compile("[\u200b-\u200f\ufeff]")  # zero-width (row sc12-picker R1)
BREAK = re.compile("\r\n|[\t\n\x0b\x0c\r\x1c-\x1e\x85]")  # a tab or a line break
# a whole escape sequence (row sc17-narrow-screens R9; review 1 L1 and L2), in its 7-bit or its
# 8-bit form: a CSI (colour, a cursor move) to its final byte; an OSC (a title, a link), or
# another string (DCS, SOS, PM, APC), to its BEL or its ST, or to the ESC or the line break that
# cuts it short; an escape with intermediate bytes (`ESC ( B`, what `tput sgr0` sends); a
# two-byte one (`ESC 7`, `ESC =`, `ESC M`). A sequence the text ends inside goes as far as it
# goes, so a live line read between two chunks shows no half of one. A lone ESC before anything
# else, a lower-case letter included, is a control byte as before (R9).
ESCAPE = re.compile(
    "(?:\x1b\\[|\x9b)[0-?]*[ -/]*(?:[@-~]|\\Z)"
    "|(?:\x1b[\\]PX^_]|[\x90\x98\x9d\x9e\x9f])[^\x07\x1b\x9c\r\n]*(?:\x07|\x1b\\\\|\x9c|(?=[\x1b\r\n])|\\Z)"
    "|\x1b[ -/]+(?:[0-~]|\\Z)"
    "|\x1b[0-_]")

DEFAULT_COMMAND_OPENINGS = ("sudo ", "ssh ", "make ", "go ", "python3 ", "agentik ", "/")


def visible(text):
    """Return text with all ANSI escape sequences stripped."""
    return ESCAPE.sub("", str(text))


def clean(value):
    """The value as text, with its control characters removed: a whole escape sequence first, so
    a command's colour or title leaves none of its letters behind (row sc17-narrow-screens R9),
    then each control byte left; a tab or a line break becomes one space, so no value splits a
    row or glues two words, and the line and direction controls go, so no value reorders a row
    or starts another, and the zero-width characters go, so two values that look alike are alike
    (row sc12-picker R1)."""
    text = ESCAPE.sub("", str(value))
    return ZERO_CONTROL.sub("", LINE_CONTROL.sub("", CONTROL.sub("", BREAK.sub(" ", text))))


def columns(text):
    """The screen columns a text takes: a wide or fullwidth character two, a combining mark or a
    zero-width character none (row sc3-table R2), any other one."""
    return sum(0 if unicodedata.combining(c) or unicodedata.category(c) in ZERO_WIDTH and c != "\xad"
               else 2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def measure(text):
    """Visible screen columns of text, ignoring ANSI escape sequences."""
    return columns(visible(text))


def resolve_width(columns_env="", tty_columns=None):
    """Width ladder: COLUMNS (>= 40) overrides, else tty_columns (>= 40), else 80."""
    given = str(columns_env or "").strip()
    if re.fullmatch(r"[0-9]+", given):
        n = int(given)
        if n >= LEAST_WIDTH:
            return n
    if tty_columns is not None:
        try:
            n = int(tty_columns)
            if n >= LEAST_WIDTH:
                return n
        except (TypeError, ValueError):
            pass
    return FALLBACK_WIDTH


def starts_command(text, command_openings=None):
    """Whether text begins with a runnable shell command prefix."""
    s = str(text or "")
    openings = tuple(command_openings) if command_openings is not None else DEFAULT_COMMAND_OPENINGS
    for prefix in openings:
        if prefix and s.startswith(prefix):
            return True
    return False


def opens_command(line, command_openings=None):
    """Whether line (ignoring ANSI escapes) starts with or labels a runnable command."""
    vis = visible(line)
    if starts_command(vis, command_openings):
        return True
    if ": " in vis:
        _, after = vis.split(": ", 1)
        if starts_command(after, command_openings):
            return True
    stripped = vis.lstrip(" ")
    if "  " in stripped:
        lbl, rest = stripped.split("  ", 1)
        if lbl and " " not in lbl and ":" not in lbl and starts_command(rest.lstrip(" "), command_openings):
            return True
    return False


def _wrap(text, room):
    """The text in lines of at most `room` columns, broken at spaces; a word longer than the room
    stands whole on a line of its own (row sc3-table R4)."""
    if not text:
        return [""]
    lines, now = [], ""
    for word in text.split():
        if now and columns(now) + 1 + columns(word) <= room:
            now += " " + word
        else:
            if now:
                lines.append(now)
            now = word
    return lines + [now] if now or not lines else lines


def _hang(first_head, cont_head, text, width):
    """Wrap text after first_head with continuations prefixed by cont_head."""
    room = width - measure(first_head)
    if room < 10:
        return [first_head.rstrip(" "), (cont_head + text).rstrip(" ")]
    parts = _wrap(text, room)
    out = [(first_head + parts[0]).rstrip(" ")]
    for part in parts[1:]:
        out.append((cont_head + part).rstrip(" "))
    return out


def _cut_to(text, room, ellipsis="\u2026"):
    """The text whole where it fits the room, else cut to it with ellipsis (row sc7 F1)."""
    return text if columns(text) <= room else fit(text, room, ellipsis)


def fit(text, room, mark):
    """The text cut so that it and its mark take at most `room` columns; a combining mark stays
    with the character it follows."""
    room -= columns(mark)
    kept, used = [], 0
    for c in text:
        used += columns(c)
        if used > room:
            break
        kept.append(c)
    return "".join(kept) + mark


def _cleaned(obj):
    """For --json: control characters removed but the line break, which json.dumps writes as
    the two characters of its escape, so a tool's block of lines keeps its shape."""
    if isinstance(obj, str):
        return JSON_CONTROL.sub("", obj)
    if isinstance(obj, dict):
        return {clean(k): _cleaned(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_cleaned(v) for v in obj]
    return obj


def name(text):
    return (text, "name")


def path(text):
    return (text, "path")


def cut(text):
    """A cell that, on a terminal, ends at its room with `…` where it does not fit (row sc7 R2):
    a summary, never a key, a value, a path or a command. Off a terminal it prints whole."""
    return (text, "cut")


def colour_off(env, no_color):
    return bool(no_color or env.get("NO_COLOR") or env.get("TERM") == "dumb")


def format_rule(mode, width=FALLBACK_WIDTH, label=""):
    """Width-aware horizontal rule on Screen; bare or unornamented title on Plain."""
    w = width if width and width >= LEAST_WIDTH else FALLBACK_WIDTH
    if mode.surface != SURFACE_SCREEN:
        if not label:
            return ""
        return paint_token(label, TokenTitle, mode)
    g = glyphs_for(mode)
    if not label:
        return paint_token(g.rule * w, TokenRule, mode)
    lw = measure(label)
    lead_cols = 2
    if w >= lead_cols + 1 + lw + 1 + 1:
        lead = paint_token(g.rule * lead_cols, TokenRule, mode)
        trail = paint_token(g.rule * (w - lead_cols - 1 - lw - 1), TokenRule, mode)
        return lead + " " + paint_token(label, TokenTitle, mode) + " " + trail
    if w >= lead_cols + 1 + lw:
        return paint_token(g.rule * lead_cols, TokenRule, mode) + " " + paint_token(label, TokenTitle, mode)
    return paint_token(_cut_to(label, w, g.ellipsis), TokenTitle, mode)


def format_empty_section(title, start_cmd="", guide_url="", count_note="", mode=None):
    """Render empty-section capability scaffolding (`none yet` + `start` + `guide`)."""
    m = mode if isinstance(mode, Mode) else Mode(surface=SURFACE_PLAIN, color=False)
    g = glyphs_for(m)
    mark = paint_token(g.progress, TokenMuted, m) if m.color else g.progress
    tail = "none yet"
    if count_note:
        tail += "   " + clean(count_note)
    pad = " " * max(2, 12 - columns(clean(title)))
    head_text = "%s %s%s%s" % (mark, clean(title), pad, paint_token(tail, TokenMuted, m))
    out = [head_text.rstrip(" ")]
    if start_cmd:
        out.append(("    %s%s" % (paint_token("start", TokenMuted, m) + "     ", clean(start_cmd))).rstrip(" "))
    if guide_url:
        out.append(("    %s%s" % (paint_token("guide", TokenMuted, m) + "     ", clean(guide_url))).rstrip(" "))
    return out


def _reading_counts_words(need=None, unknown=None, passed=None):
    parts = []
    has_need = need is not None and need > 0
    if has_need:
        parts.append("1 check needs you" if need == 1 else "%d checks need you" % need)
    if unknown is not None and unknown > 0:
        if has_need:
            parts.append("%d unknown" % unknown)
        else:
            parts.append("1 check could not be read" if unknown == 1 else "%d checks could not be read" % unknown)
    if passed is not None:
        parts.append("%d pass" % passed)
    if not parts:
        return "nothing needs you"
    return " \u00b7 ".join(parts)


def _normalize_reading_row(row):
    if isinstance(row, dict):
        return {
            "state": str(row.get("state", "unknown")),
            "label": clean(row.get("label", "")),
            "finding": clean(row.get("finding", "")),
            "fix": clean(row.get("fix", "")),
            "at_remote": bool(row.get("at_remote", False)),
        }
    items = list(row)
    return {
        "state": str(items[0]) if len(items) > 0 else "unknown",
        "label": clean(items[1]) if len(items) > 1 else "",
        "finding": clean(items[2]) if len(items) > 2 else "",
        "fix": clean(items[3]) if len(items) > 3 else "",
        "at_remote": bool(items[4]) if len(items) > 4 else False,
    }


def format_reading(header="", grade="healthy", rows=(), need=None, unknown=None, passed=None,
                   say="", under=(), tail=(), more="", at="", all_rows=False, elapsed="",
                   bare=False, mode=None, width=FALLBACK_WIDTH, command_openings=None):
    """Format a quiet-by-default Reading screen as a list of lines."""
    m = mode if isinstance(mode, Mode) else Mode(surface=SURFACE_PLAIN, color=False)
    w = width if width and width >= LEAST_WIDTH else FALLBACK_WIDTH
    g = glyphs_for(m)
    out = []

    if header:
        out.append(paint_token(clean(header), TokenTitle, m).rstrip(" "))
        if m.surface == SURFACE_SCREEN:
            out.append(format_rule(m, w, ""))
        else:
            out.append("")

    light_glyph, light_sgr = g.light(grade, m)
    painted_light = (light_sgr + light_glyph + RESET) if (m.color and light_sgr) else light_glyph
    words = clean(say) if say else _reading_counts_words(need=need, unknown=unknown, passed=passed)
    if bare:
        left = "%s %s" % (painted_light, clean(grade))
    else:
        left = "%s %s   %s" % (painted_light, clean(grade), words)
    if elapsed:
        dur = clean(elapsed)
        dur_painted = paint_token(dur, TokenMuted, m)
        gap = 2
        if m.surface == SURFACE_SCREEN and measure(left) + 2 + measure(dur) <= w:
            gap = w - measure(left) - measure(dur)
        out.append((left + (" " * gap) + dur_painted).rstrip(" "))
    else:
        out.append(left.rstrip(" "))

    for line in under:
        out.append(str(line).rstrip(" "))

    norm_rows = [_normalize_reading_row(r) for r in rows]
    shown_rows = [
        r for r in norm_rows
        if all_rows or r["state"].lower() not in ("ok", "done")
    ]
    lw = max([columns(r["label"]) for r in shown_rows] or [0])
    col = 2 + 2 + lw + len(GAP)
    fw = FINDING_WIDTH
    if m.surface == SURFACE_SCREEN and (w - col) < fw:
        fw = max(w - col, 20)
    at_pad = " " * col

    if shown_rows:
        out.append("")
    for r in shown_rows:
        finding = r["finding"]
        under_cmd = bool(
            finding
            and opens_command(finding, command_openings)
            and (col + columns(finding) > min(w, WIRE_WIDTH))
        )
        flines = [""]
        if finding and not under_cmd:
            flines = _wrap(finding, fw)
        st_sgr = state_color_escape(r["state"], m)
        raw_mark = g.mark(r["state"])
        mark = (st_sgr + raw_mark + RESET) if (m.color and st_sgr) else raw_mark
        head = "  %s %s%s%s" % (
            mark,
            r["label"],
            " " * (lw - columns(r["label"]) + len(GAP)),
            flines[0],
        )
        out.append(head.rstrip(" "))
        if under_cmd:
            out.append(("    " + finding).rstrip(" "))
        for extra in flines[1:]:
            out.append((at_pad + extra.lstrip(" ")).rstrip(" "))
        if r["fix"]:
            out.append((at_pad + "fix: " + r["fix"]).rstrip(" "))
            if r["at_remote"] and at:
                out.append((at_pad + "at   " + clean(at)).rstrip(" "))

    for line in tail:
        out.append(str(line).rstrip(" "))
    if more:
        out.append("")
        out.append(("  " + paint_token("more: " + clean(more), TokenMuted, m)).rstrip(" "))
    return out


def _label_cell(label):
    return label + (" " * max(1, ROW_LABEL + 1 - columns(label)))


def _painted_label_cell(mode, label):
    pad = " " * max(1, ROW_LABEL + 1 - columns(label))
    return paint_token(label, TokenMuted, mode) + pad


def _holds_copied(text, command_openings=None):
    s = str(text or "")
    for idx in range(len(s)):
        if idx > 0 and s[idx - 1] not in (" ", "`"):
            continue
        rest = s[idx:]
        if rest.startswith("'"):
            rest = rest[1:]
        if starts_command(rest, command_openings) or rest.startswith("/") or rest.startswith("~/"):
            return True
    return False


def format_refusal_card(label="server", state="", thing="", chosen=False, state_wraps=False,
                        why="", rows=(), fix="", next_="", next_command=False, then=(),
                        ways=(), at="", log="", mode=None, width=FALLBACK_WIDTH,
                        command_openings=None):
    """Format a refusal as a copy-safe left-rail Card on Screen, or clean unbordered Lines on Plain."""
    m = mode if isinstance(mode, Mode) else Mode(surface=SURFACE_PLAIN, color=False)
    g = glyphs_for(m)
    lbl = clean(label) or "server"
    th = clean(thing)
    st = clean(state)
    if chosen and th and st:
        th = '"%s"' % th
    value = (" ".join(p for p in (th, st) if p)).strip()

    norm_rows = [(clean(k), clean(v)) for k, v in (rows.items() if isinstance(rows, dict) else rows)]
    norm_ways = [(clean(k), clean(v)) for k, v in (ways.items() if isinstance(ways, dict) else ways)]
    norm_then = [clean(t) for t in then if clean(t)]

    use_fix = clean(fix)
    use_then = norm_then
    is_cmd = bool(next_command)
    if use_fix:
        use_then = []
        is_cmd = True
    elif next_:
        use_fix = clean(next_)
        if use_fix.startswith("report it: "):
            use_fix = use_fix[len("report it: "):]

    if m.surface != SURFACE_SCREEN or (width is not None and width < LEAST_WIDTH):
        wrap = width is not None and width >= LEAST_WIDTH
        at_width = width if wrap else FALLBACK_WIDTH
        head0 = "%s %s%s" % (g.broken, _label_cell(lbl), value)
        if wrap and state_wraps and columns(head0) > at_width:
            lead0 = "%s %s" % (g.broken, _label_cell(lbl))
            out = _hang(lead0, " " * columns(lead0), value, at_width)
        else:
            out = [head0.rstrip(" ")]

        if why:
            wlines = _wrap(clean(why), max(at_width - ROW_COL, 20)) if wrap else [clean(ln) for ln in str(why).splitlines()]
            for wl in wlines:
                out.append(((" " * ROW_COL) + wl).rstrip(" "))

        for rk, rv in norm_rows:
            out.append(("  " + _label_cell(rk) + rv).rstrip(" "))

        if use_fix:
            fhead = "  " + _label_cell("fix")
            cmd_like = is_cmd or starts_command(use_fix, command_openings)
            if columns(fhead + use_fix) <= at_width or (not wrap and (cmd_like or _holds_copied(use_fix, command_openings))):
                out.append((fhead + use_fix).rstrip(" "))
            elif cmd_like:
                out.extend(["  fix", "    " + use_fix])
            else:
                out.extend(_hang(fhead, " " * columns(fhead), use_fix, at_width))

        for tl in use_then:
            if columns((" " * ROW_COL) + tl) > at_width:
                out.append("    " + tl)
            else:
                out.append((" " * ROW_COL) + tl)

        if at:
            out.append(("  " + _label_cell("at") + clean(at)).rstrip(" "))

        for wk, wv in norm_ways:
            wrow = "  " + _label_cell(wk) + wv
            if columns(wrow) <= at_width or not wrap:
                out.append(wrow.rstrip(" "))
            else:
                out.extend(["  " + wk, "    " + wv])

        if log:
            lclean = clean(log)
            lrow = "  " + _label_cell("log") + lclean
            if columns(lrow) <= at_width:
                out.append(lrow.rstrip(" "))
            else:
                out.extend(["  log", "    " + lclean])
        return out

    w = width if width and width >= LEAST_WIDTH else FALLBACK_WIDTH
    rail = paint_token(g.accent, TokenBroken, m) + " "
    cont_pad = rail + (" " * (ROW_LABEL + 1))
    bmark_sgr = bold_fg_escape(m, TokenBroken)
    mark0 = (bmark_sgr + g.broken + RESET) if (m.color and bmark_sgr) else g.broken
    row0_head = mark0 + " " + _painted_label_cell(m, lbl)

    if state_wraps and measure(row0_head + value) > w:
        out = _hang(row0_head, cont_pad, value, w)
    else:
        out = [(row0_head + value).rstrip(" ")]

    if why:
        room = max(w - ROW_COL, 20)
        for wl in _wrap(clean(why), room):
            out.append((cont_pad + wl).rstrip(" "))

    for rk, rv in norm_rows:
        out.append((rail + _painted_label_cell(m, rk) + rv).rstrip(" "))

    if use_fix:
        if is_cmd or starts_command(use_fix, command_openings):
            out.append((rail + paint_token("fix", TokenMuted, m)).rstrip(" "))
            out.append("    " + use_fix)
        else:
            fhead = rail + _painted_label_cell(m, "fix")
            if measure(fhead + use_fix) <= w:
                out.append((fhead + use_fix).rstrip(" "))
            else:
                out.extend(_hang(fhead, cont_pad, use_fix, w))

    for tl in use_then:
        out.append("    " + tl)

    if at:
        out.append((rail + _painted_label_cell(m, "at") + clean(at)).rstrip(" "))

    for wk, wv in norm_ways:
        out.append((rail + paint_token(wk, TokenMuted, m)).rstrip(" "))
        out.append("    " + wv)

    if log:
        lclean = clean(log)
        lrow = rail + _painted_label_cell(m, "log") + lclean
        if measure(lrow) <= w:
            out.append(lrow.rstrip(" "))
        else:
            out.append((rail + paint_token("log", TokenMuted, m)).rstrip(" "))
            out.append("    " + lclean)

    return out


class _Stream:
    def __init__(self, raw, no_colour, env=None, plain=False, force_color=False,
                 ascii_mode=False, accessible=False, accessible_env=None, tier=None):
        self.raw = raw
        self.env = env if env is not None else {}
        self.gone = raw is None
        try:
            self.tty = raw.isatty()
        except (AttributeError, ValueError, OSError):
            self.tty = False
        self.encoding = getattr(raw, "encoding", None) or "ascii"
        try:
            "".join(GLYPH.values()).encode(self.encoding)
            enc_utf8 = True
        except (LookupError, UnicodeEncodeError):
            enc_utf8 = False
        self.mode = choose_mode(
            plain=plain,
            no_color=no_colour,
            force_color=force_color,
            ascii_mode=(ascii_mode or not enc_utf8),
            accessible=accessible,
            stdout_tty=self.tty,
            stdin_tty=False,
            env=self.env,
            accessible_env=accessible_env,
        )
        if tier is not None:
            if tier == ColorNone:
                self.mode = Mode(
                    surface=self.mode.surface,
                    redraw=self.mode.redraw,
                    prompt=self.mode.prompt,
                    color=False,
                    tier=ColorNone,
                    ascii=self.mode.ascii,
                )
            elif tier in PALETTES:
                self.mode = Mode(
                    surface=self.mode.surface,
                    redraw=self.mode.redraw,
                    prompt=self.mode.prompt,
                    color=True,
                    tier=tier,
                    ascii=self.mode.ascii,
                )
        self.colour = self.mode.color
        self.ascii = self.mode.ascii
        self.glyphs = self.tty and enc_utf8 and not self.ascii

    def width(self):
        """On a terminal, `COLUMNS` from the command's environment where it is a whole number
        above 0, else the terminal's own size, else 80, and never under 40; off one, 80, whatever
        `COLUMNS` holds (row sc3-table R1)."""
        if not self.tty:
            return FALLBACK_WIDTH
        given = str(self.env.get("COLUMNS") or "")
        cols = int(given) if re.fullmatch("[0-9]+", given) else 0
        if cols <= 0:
            try:
                cols = os.get_terminal_size(self.raw.fileno()).columns
            except (AttributeError, ValueError, OSError):
                cols = 0
        return max(cols if cols > 0 else FALLBACK_WIDTH, LEAST_WIDTH)

    def paint(self, text, sgr):
        if not self.colour or not sgr or not text:
            return text
        return "\x1b[%sm%s\x1b[0m" % (sgr, text)

    def paint_token(self, text, token):
        return paint_token(text, token, self.mode)

    def mark(self, status):
        if not self.tty:
            shown = WORD[status]
        elif self.glyphs:
            shown = GLYPH[status]
        else:
            shown = ASCII_GLYPH.get(status, WORD[status])
        return shown, self.paint(shown, MARK_SGR[status])

    def encode(self, text):
        """The text as this stream's bytes, a character it cannot encode replaced."""
        try:
            return text.encode(self.encoding, "replace")
        except LookupError:
            return text.encode("ascii", "replace")

    def write(self, line):
        self.put(line + "\n")

    def put(self, data, wait=True):
        """A write with no line break of its own (row sc12-picker R1). With `wait`, text written
        as `write` writes it. Without, text or bytes go to the descriptor only as `select` says it
        takes them at once, 512 bytes at a time, and the bytes left are returned (b"" when all
        went), so no write waits on a screen that is stopped or unread (design/23 4a.5)."""
        if self.gone:
            return b""
        if wait:
            try:
                self.raw.write(self.encode(data).decode(self.encoding))
            except LookupError:
                self.raw.write(self.encode(data).decode("ascii"))
            except (AttributeError, ValueError, OSError):
                self.drop()
            return b""
        data = self.encode(data) if isinstance(data, str) else data
        try:
            self.raw.flush()
            fd = self.raw.fileno()
            blocking = os.get_blocking(fd)
            os.set_blocking(fd, False)  # a write takes what the screen takes, never more
            try:
                while data and select.select([], [fd], [], 0)[1]:
                    data = data[os.write(fd, data[:512]):]
            except (BlockingIOError, InterruptedError):
                pass
            finally:
                os.set_blocking(fd, blocking)
        except (AttributeError, ValueError, OSError):
            self.drop()
            return b""
        return data

    def flush(self):
        try:
            self.gone or self.raw.flush()
        except (AttributeError, ValueError, OSError):
            self.drop()

    def drop(self):
        """Take nothing more; the stream's descriptor now points at the null device, so the
        interpreter's own flush at exit finds a place for what its buffer still holds."""
        self.gone = True
        try:
            null = os.open(os.devnull, os.O_WRONLY)
            try:
                os.dup2(null, self.raw.fileno())
            finally:
                os.close(null)
        except (AttributeError, ValueError, OSError):
            pass


def _ordered(line):
    """A refusal's line with U+2028, U+2029 and the direction controls (U+202A to U+202E, U+2066
    to U+2069) removed, so a typed word neither starts a line nor reorders one (sc4 review 1 F8)."""
    return re.sub("[\u2028\u2029\u202a-\u202e\u2066-\u2069]", "", line)


def unreadable(path, err=None):  # the one line written with no catalogue to write it from
    _Stream(sys.stderr if err is None else err, True).write(
        "FAIL  cannot read %s; reinstall the plugin to mend it" % path)
    return 2


class Term:
    def __init__(self, no_color=False, quiet=False, env=None, out=None, err=None, messages=None,
                 plain=False, force_color=False, ascii_mode=False, accessible=False,
                 accessible_env=None, tier=None):
        env = os.environ if env is None else env
        off = colour_off(env, no_color) and not force_color
        self.out = _Stream(
            out if out is not None else sys.stdout,
            off,
            env,
            plain=plain,
            force_color=force_color,
            ascii_mode=ascii_mode,
            accessible=accessible,
            accessible_env=accessible_env,
            tier=tier,
        )
        self.err = _Stream(
            err if err is not None else sys.stderr,
            off,
            env,
            plain=plain,
            force_color=force_color,
            ascii_mode=ascii_mode,
            accessible=accessible,
            accessible_env=accessible_env,
            tier=tier,
        )
        self.quiet = quiet
        self.messages = messages if messages is not None else catalogue.load()

    def mode(self, err=False):
        return self._stream(err).mode

    def paint_token(self, text, token, err=False):
        return self._stream(err).paint_token(text, token)

    def text(self, mid, **values):
        return catalogue.fill(self.messages[mid], {k: clean(v) for k, v in values.items()})

    def _stream(self, err):
        return self.err if err else self.out

    def line(self, mid, err=False, style=None, **values):
        stream = self._stream(err)
        stream.write(stream.paint(self.text(mid, **values), STYLE_SGR.get(style)))

    def wrapped(self, mid, err=False, style=None, **values):
        """`line`'s text; on a terminal too narrow for it (row sc17-narrow-screens R1), broken at
        its first gap of three spaces where it has one, so a title's name and version stay whole
        on the first line and its words go on the next, else at spaces; a word wider than the
        window stands whole. Off a terminal, or where it fits, the one line of `line`."""
        stream = self._stream(err)
        text = self.text(mid, **values)
        width = stream.width()
        if not stream.tty or columns(text) <= width:
            return self.line(mid, err=err, style=style, **values)
        head, gap, rest = text.partition(GAP + " ")
        parts = [head.rstrip(), rest.strip()] if gap and head.strip() and rest.strip() else [text]
        for part in parts:
            for piece in (_wrap(part, width) if columns(part) > width else [part]):
                stream.write(stream.paint(piece, STYLE_SGR.get(style)))

    def put(self, data, err=True, wait=True):
        """Text with no line break added, on stderr unless told; see `_Stream.put`."""
        return self._stream(err).put(data, wait)

    def blank(self, err=False):
        self._stream(err).write("")

    def table(self, rows, err=False, indent=2, mark_at=0):
        """rows: (status or None, [cell...], after or None); a cell is a str or (str, style).
        The status shows as a column at mark_at. `after` is a line under the row, set at the
        last column's start. Columns are measured and padded by `columns`. Off a terminal one row
        is one line (row sc3-table R9); on one the table is laid out to its width (`_laid`).
        Nothing is cut but a `cut` cell on a terminal (row sc7 R2)."""
        stream = self._stream(err)
        if not rows:
            return
        marked = any(r[0] for r in rows)
        grid = []
        for status, cells, after in rows:
            cells = [(clean(c[0]), c[1]) if isinstance(c, tuple) else (clean(c), None) for c in cells]
            if marked:
                shown, painted = stream.mark(status) if status else ("", "")
                cells.insert(mark_at, (shown, painted))
            grid.append((cells, clean(after) if after else after))
        ncols = max(len(cells) for cells, _ in grid)
        widths = [max((columns(cells[i][0]) for cells, _ in grid if i < len(cells)), default=0)
                  for i in range(ncols)]
        if stream.tty and stream.mode.surface == SURFACE_SCREEN:
            return self._laid(stream, grid, widths, indent, marked, mark_at)
        for cells, after in grid:  # off a terminal one row is one line (R9)
            shown = " " * indent
            for i, (text, style) in enumerate(cells):
                is_mark = marked and i == mark_at  # its style slot holds the painted mark
                painted = style if is_mark else stream.paint(text, STYLE_SGR.get(style))
                pad = "" if i == len(cells) - 1 else " " * (widths[i] - columns(text)) + GAP
                shown += painted + pad
            stream.write(shown.rstrip(" "))
            if after:
                start = indent + sum(w + len(GAP) for w in widths[:len(cells) - 1])
                stream.write(" " * start + stream.paint(after, STYLE_SGR["hint"]))

    def _laid(self, stream, grid, widths, indent, marked, mark_at):
        """A table on a terminal of width W (row sc3-table R3 to R8): each column but a row's last
        is as wide as its widest cell and at most a third of W; the last takes what is left. A
        plain cell or a name too wide for its column wraps at spaces inside it, the other cells
        staying on the row's first line. A path that does not fit its column and is not the row's
        last stays whole at its column's start, unpadded, and each cell after it goes under the
        row at its indent plus 4, dim, wrapped to W (review 1 F1); a last path, or an `after`
        line, that does not fit goes whole there, but an `after` of a label and a command, which
        breaks after the label's `: ` (row sc17-narrow-screens R5); a last cell with under 24
        columns left, or with
        a word longer than its room, goes there too and wraps to W. Each line of a cell is
        painted on its own; nothing is cut but a `cut` cell, which ends at its room with `…`
        (row sc7 R2)."""
        width = stream.width()
        ellipsis = "..." if stream.ascii else "\u2026"
        widths = [min(w, width // 3) for w in widths]
        fixed = " " * (indent + 4)
        starts = [indent]
        for w in widths:
            starts.append(starts[-1] + w + len(GAP))
        dim = STYLE_SGR["hint"]
        for cells, after in grid:
            blocks, under, rest = [], [], False
            at = indent  # where the next cell starts on the row's first line, as laid
            for i, (text, style) in enumerate(cells):
                last = i == len(cells) - 1
                room = width - starts[i] if last else widths[i]
                if style == "cut" and last:  # from where the row's text really ends (sc7 F2)
                    room = width - at
                if rest and not (marked and i == mark_at):  # after a path that kept its place
                    blocks.append([""])
                    if style == "cut":
                        under.append(_cut_to(text, width - len(fixed), ellipsis))
                    else:
                        under.extend(_wrap(text, width - len(fixed)) if text.strip() else [])
                elif marked and i == mark_at or columns(text) <= room:
                    blocks.append([text])
                elif style == "path" and not last:  # it keeps the first line (review 1 F1)
                    blocks.append([text])
                    rest = True
                elif style == "path":
                    blocks.append([""])
                    under.append(text)
                elif style == "cut" and last and i and room < LAST_ROOM:  # under its row, cut there
                    blocks.append([""])
                    under.append(_cut_to(text, width - len(fixed), ellipsis))
                elif style == "cut":  # it ends at its room (row sc7 R2)
                    blocks.append([fit(text, room, ellipsis)])
                elif last and i and (room < LAST_ROOM or max(map(columns, text.split()), default=0) > room):
                    blocks.append([""])
                    under.extend(_wrap(text, width - len(fixed)))
                else:
                    blocks.append(_wrap(text, room))
                at += max(widths[i], columns(blocks[i][0])) + len(GAP)
            for k in range(max(len(b) for b in blocks)):
                shown = " " * indent
                for i, (text, style) in enumerate(cells):
                    piece = blocks[i][k] if k < len(blocks[i]) else ""
                    if marked and i == mark_at:  # the mark keeps its place on the first line (R8)
                        piece, painted = (text, style) if k == 0 else ("", "")
                    else:
                        painted = stream.paint(piece, STYLE_SGR.get(style))
                    pad = "" if i == len(cells) - 1 else " " * (widths[i] - columns(piece)) + GAP
                    shown += painted + pad
                stream.write(shown.rstrip(" "))
            for line in under:
                stream.write(fixed + stream.paint(line, dim))
            if after:
                start = starts[len(cells) - 1]
                lead = " " * start if start + columns(after) <= width else fixed
                label, colon, rest = after.partition(": ")
                if len(lead) + columns(after) > width and colon and label.strip() and rest.strip():
                    # a label and its command that fit at neither: the label keeps its line, the
                    # command, whole, goes under it at the lead (row sc17-narrow-screens R5)
                    stream.write(lead + stream.paint(label + ":", dim))
                    stream.write(fixed + stream.paint(rest.strip(), dim))
                else:
                    stream.write(lead + stream.paint(after, dim))

    def grid(self, status, label, rows, err=False):
        """One part of a status screen (packet su2-screen R4): the mark, or its blank when the
        status is None, two spaces, the label bold and padded to 8, two spaces, then each row at
        the text's column. A row is (text or [cell...], style, whole); a row of cells pads each
        cell but the last to the widest of its column among the part's rows, two spaces apart.
        On a terminal no cell but the last takes more than a third of the width: a longer one
        ends at it with an ellipsis, so one row's long cell never pushes another row's last cell
        off; a row past the width ends at it with an ellipsis, unless it is whole. A width is in
        screen columns (`columns`). No row ends in a space."""
        stream = self._stream(err)
        rows = rows or [("", None, False)]
        if stream.ascii:
            ellipsis = "..."
        else:
            try:
                ellipsis = "\u2026"
                ellipsis.encode(stream.encoding)
            except (LookupError, UnicodeEncodeError):
                ellipsis = "..."
        third = stream.width() // 3
        widths, laid = {}, []
        for cells, style, whole in rows:
            if isinstance(cells, (list, tuple)):
                cells = [clean(c) for c in cells]
                if stream.tty and not whole:
                    cells = [fit(c, third, ellipsis) if columns(c) > third else c for c in cells[:-1]] + cells[-1:]
                for i, cell in enumerate(cells[:-1]):
                    widths[i] = max(widths.get(i, 0), columns(cell))
            laid.append((cells, style, whole))
        lead = 1 if stream.tty else 4
        label = clean(label)
        for n, (cells, style, whole) in enumerate(laid):
            if isinstance(cells, list):
                line = "".join(c + " " * (widths[i] - columns(c)) + GAP for i, c in enumerate(cells[:-1]))
                line += cells[-1] if cells else ""
            else:
                line = clean(cells)
            line = line.rstrip(" ")
            plain = " " * (lead + len(GAP) + 8 + len(GAP))
            head = plain
            if n == 0:
                shown, painted = stream.mark(status) if status else ("", "")
                head = (painted + " " * max(0, lead - len(shown)) + GAP
                        + stream.paint(label, STYLE_SGR["name"]) + " " * max(0, 8 - columns(label)) + GAP)
            room = stream.width() - len(plain)
            if stream.tty and not whole and columns(line) > room:
                line = fit(line, room, ellipsis)
            shown = head + stream.paint(line, STYLE_SGR.get(style))
            stream.write(shown if line else shown.rstrip(" "))

    def reading(self, header="", grade="healthy", rows=(), need=None, unknown=None, passed=None,
                say="", under=(), tail=(), more="", at="", all_rows=False, elapsed="",
                bare=False, err=False, command_openings=None):
        """Render a quiet-by-default Reading screen (grade light, counts, findings, fixes)."""
        stream = self._stream(err)
        width = stream.width() if stream.tty else FALLBACK_WIDTH
        lines = format_reading(
            header=header,
            grade=grade,
            rows=rows,
            need=need,
            unknown=unknown,
            passed=passed,
            say=say,
            under=under,
            tail=tail,
            more=more,
            at=at,
            all_rows=all_rows,
            elapsed=elapsed,
            bare=bare,
            mode=stream.mode,
            width=width,
            command_openings=command_openings,
        )
        for ln in lines:
            stream.write(_ordered(ln))

    def empty_section(self, title, start_cmd="", guide_url="", count_note="", err=False):
        """Render an empty capability section (`none yet`, `start`, `guide`)."""
        stream = self._stream(err)
        for ln in format_empty_section(
            title=title,
            start_cmd=start_cmd,
            guide_url=guide_url,
            count_note=count_note,
            mode=stream.mode,
        ):
            stream.write(_ordered(ln))

    def refusal_card(self, label="server", state="", thing="", chosen=False, state_wraps=False,
                     why="", rows=(), fix="", next_="", next_command=False, then=(),
                     ways=(), at="", log="", err=True, command_openings=None):
        """Render a copy-safe left-rail refusal card on Screen, or plain lines off-TTY."""
        if err:
            self.out.flush()
        stream = self._stream(err)
        width = stream.width() if (stream.tty and stream.mode.surface == SURFACE_SCREEN) else 0
        lines = format_refusal_card(
            label=label,
            state=state,
            thing=thing,
            chosen=chosen,
            state_wraps=state_wraps,
            why=why,
            rows=rows,
            fix=fix,
            next_=next_,
            next_command=next_command,
            then=then,
            ways=ways,
            at=at,
            log=log,
            mode=stream.mode,
            width=width,
            command_openings=command_openings,
        )
        for ln in lines:
            stream.write(_ordered(ln))

    def hint(self, mid, values=None, **more):
        values = dict(values or {}, **more)
        if not self.quiet:
            self.flush()  # the answer first, where both streams share one pipe
            stream = self.err  # a message that starts `next:` has no mark before it (row sc4 R1)
            text = self.text(mid, **values)
            lead = ""
            if not text.startswith("next:"):  # its mark on a terminal, `next:` off one (review 1 F7)
                lead = stream.mark("note")[1] + GAP if stream.tty else "next: "
            stream.write(lead + stream.paint(text, STYLE_SGR["hint"]))

    def error(self, mid, next_=None, whole=None, **values):
        """A refusal: the cause behind the fail mark, wrapped under itself on a terminal too narrow
        for it; `whole`, where given, alone on the next line
        at LEAD, never cut (an address, row sc17-narrow-screens R6); then, where one mends it,
        `next: ` and the command to paste, with no mark (row sc4 R1); no line holds a line or
        direction control (sc4 review 1 F8). What stdout holds goes first, where both streams
        share one pipe (row ic1-close R4)."""
        self.out.flush()
        stream = self.err
        shown, painted = stream.mark("fail")
        text = _ordered(self.text(mid, **values))
        room = stream.width() - columns(shown + GAP)
        if stream.tty and columns(text) > room:  # it wraps under itself (row sc17 R6)
            text = ("\n" + " " * columns(shown + GAP)).join(_wrap(text, room))
        stream.write(_ordered(painted + GAP) + text)
        if whole:
            stream.write(_ordered(" " * LEAD + clean(whole)))
        if next_:  # a value of the cause's own may be called `command`
            stream.write(_ordered(self.text("err.next", command=next_)))

    def marked(self, text, spans, sgr="7"):
        """One line on stdout as it is, each (start, end) of `spans` painted on a terminal; off
        one, or with colour off, the text alone (the issue's draft, packet rp6-verb R4)."""
        stream = self.out
        if CONTROL.search(text):
            text, spans = clean(text), []
        shown, at = "", 0
        for a, b in sorted(spans):
            if a < at:
                continue
            shown += text[at:a] + stream.paint(text[a:b], sgr)
            at = b
        stream.write(shown + text[at:])

    def verbatim(self, text):
        """Text on stdout as the caller made it, a line break after it: a shell script, or the
        completion callback's `name<TAB>summary` lines, each part cleaned by the caller (row
        ak12-polish R5)."""
        self.out.write(text)

    def json(self, obj):
        self.out.write(json.dumps(_cleaned(obj), ensure_ascii=True, sort_keys=False))

    def flush(self):
        for stream in (self.out, self.err):
            stream.flush()


def append(path, text):
    """The one file this package appends to, setup's journal (packet ak3-setup R9)."""
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(text)


def keep(path, data, mode=0o600):
    """A file of the issue's drafts written whole, by a rename beside it, so a reader sees the old
    bytes or the new ones (packet rp6-verb R4, R5); a link at the temporary name is not followed."""
    folder, name = os.path.split(path)
    tmp = os.path.join(folder, ".%s.%d.tmp" % (name, os.getpid()))
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, mode)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
