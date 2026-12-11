#!/usr/bin/env python3
"""A post or ad as it will look in the feed, to show the owner:

    python3 .claude/skills/social-post/social_mockup.py <folder> [<folder> …]
    python3 .claude/skills/social-post/social_mockup.py <folder> [<folder> …] --send "one line for the owner" [--again]

Writes creatives/<folder>/mockup.html: one page that stands alone (its
pictures and clips inside it), laid out like the platform's feed from the
creative.md's platform, copy and files, with the business's name and logo
from public/business.md and brand/logo/. Facebook, Instagram, X, LinkedIn
and TikTok have layouts of their own. Any other platform is a plain card.

Pictures and clips are drawn whole, never cut: at the first file's own
shape, or with bars beside them inside the tallest or widest shape the feed
shows (4:5 to 1.91:1 on Instagram and Facebook). A 9:16 clip on Instagram,
Facebook or TikTok is drawn as a vertical frame. An ad's files are
placements of one picture, so only the first is drawn. A post's several
files are a carousel. The caption is cut where the platform cuts it, and
`shows:` prints what a reader sees before the cut.

--send shows every mockup in this chat as one group of deliverables, one
per creative, and writes `status: sent` and `deliverable: <id>` into each
creative.md. A creative already sent is left alone. --again shows a
revision as a new deliverable.

    social_mockup: 1 mockup written
      creatives/2026-10-14-donuts/mockup.html  Facebook ad, 1 picture, 2.1 MB
        shows: "Three of the five boilers we saw this week had the same… See more"
        headline: "Boiler service in Leeds"

    Nothing was sent. To show the owner: python3 .claude/skills/social-post/social_mockup.py 2026-10-14-donuts --send "<one line for the owner>"

Exit 0 when done (an unchanged mockup included), 1 when a creative.md
cannot be read or the deliverables were refused, 2 on a bad folder or flag.
"""

import argparse
import base64
import html
import json
import mimetypes
import os
import re
import shlex
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ME = "python3 .claude/skills/social-post/social_mockup.py"
# each platform as a reader names it
LABELS = {"facebook": "Facebook", "instagram": "Instagram", "x": "X", "linkedin": "LinkedIn",
          "tiktok": "TikTok", "gbp": "Google Business Profile", "pinterest": "Pinterest", "youtube": "YouTube", "google": "Google"}


def root():
    """The app root: the folder holding .claude/skills/<skill>/, wherever
    the script is run from."""
    return os.path.abspath(os.path.join(HERE, "..", "..", ".."))


# ── refusals and arguments ──────────────────────────────────────────────

def die(msg, code=1):
    """Print a refusal on stderr and exit: 1 failed, 2 misused."""
    print(msg, file=sys.stderr)
    sys.exit(code)


class Parser(argparse.ArgumentParser):
    """argparse whose misuse (an unknown flag, a bad value) exits 2 with a
    Try: line, under the script's name like every other refusal here."""

    def error(self, message):
        script = os.path.relpath(os.path.abspath(sys.argv[0]), root())
        die(f"{self.prog.replace('.py', '')}: {message}\n  Try: python3 {script} --help", 2)


def again():
    """The command as it was run."""
    return "python3 " + shlex.join(sys.argv)


CLOSING = re.compile(r"\n---[ \t]*$", re.M)
KEY = re.compile(r"^([A-Za-z_][\w-]*):\s*(.*)$")
NESTED_KEY = re.compile(r"^(\s+)([A-Za-z_][\w-]*):\s*(.*)$")
BLOCK_TEXT = re.compile(r"^[|>][-+]?$")


class Unreadable(ValueError):
    """A file that cannot be read as a record. Its text finishes the
    sentence "<path> …"."""


def read_text(path):
    """The file's text. Raises Unreadable when it is not UTF-8."""
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except UnicodeDecodeError:
        raise Unreadable("is not UTF-8 text") from None


def split_frontmatter(text):
    """(frontmatter text, body), or ("", text) when there is none."""
    if not text.startswith("---\n"):
        return "", text
    end = CLOSING.search(text, 3)
    if not end:
        raise Unreadable("opens its frontmatter with --- and has no closing --- line")
    return text[4:end.start()], text[end.end():].lstrip("\n")


def read_record(path):
    """(frontmatter, body) of a Markdown record. Raises Unreadable."""
    fm, body = split_frontmatter(read_text(path))
    return parse_frontmatter(fm), body


def parse_frontmatter(text):
    """A small YAML subset: `key: scalar`, `key: [a, b]`, `key: {a: 1}`,
    block lists of scalars or flow maps (`- { ... }`), and one level of
    nested maps (`copy:` followed by indented `key: value` lines), and
    block text (`caption: |-` and its indented lines; `|`, `>` and their
    `-` forms). Comments after `#` outside quotes are dropped, except in
    block text, where a `#` is a hashtag."""
    data = {}
    raw = text.split("\n")
    lines = [_strip_comment(line) for line in raw]
    i = 0
    while i < len(lines):
        m = KEY.match(lines[i])
        if not m:
            i += 1
            continue
        key, rest = m.group(1), m.group(2).strip()
        if BLOCK_TEXT.match(rest):
            data[key], i = _block_text(raw, i + 1, 0, rest)
        elif rest:
            data[key] = _parse_scalar(rest)
            i += 1
        else:
            data[key], i = _block(raw, lines, i + 1)
    return data


def _block(raw, lines, start):
    """(value, next line index) of the indented lines from `start`: a list
    of scalars, a map one level deep, or None when there are none."""
    end = start
    while end < len(lines) and (lines[end].startswith(("  ", "\t")) or not lines[end].strip()):
        end += 1
    block = [line.strip() for line in lines[start:end] if line.strip()]
    if not block:
        return None, end
    if block[0].startswith("- "):
        return [_parse_scalar(line[2:]) for line in block if line.startswith("- ")], end
    sub, j = {}, start
    while j < end:
        m = NESTED_KEY.match(lines[j])
        if m and BLOCK_TEXT.match(m.group(3).strip()):
            sub[m.group(2)], j = _block_text(raw, j + 1, len(m.group(1)), m.group(3).strip())
            continue
        if m:
            sub[m.group(2)] = _parse_scalar(m.group(3))
        j += 1
    return sub, end


def _indent(line):
    return len(line) - len(line.lstrip())


def _block_text(raw, i, indent, style):
    """(text, next line index): the lines from `i` indented deeper than
    `indent`, as YAML block text in `style` (`|` keeps the line breaks, `>`
    folds them; `-` drops the final newline)."""
    body = []
    while i < len(raw) and (not raw[i].strip() or _indent(raw[i]) > indent):
        body.append(raw[i])
        i += 1
    while body and not body[-1].strip():
        body.pop()
        i -= 1
    cut = min((_indent(line) for line in body if line.strip()), default=0)
    text = "\n".join(line[cut:] if line.strip() else "" for line in body)
    if style.startswith(">"):
        text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)
        text = re.sub(r"\n\n", "\n", text)
    if not style.endswith("-") and text:
        text += "\n"
    return text, i


def _parse_scalar(s):
    """One YAML value on a line: null, true or false, a quoted string, a
    flow list or map, a number, else the text itself."""
    s = s.strip()
    if s in ("", "null", "~"):
        return None
    if s in ("true", "false"):
        return s == "true"
    if s.startswith('"') and s.endswith('"') and len(s) >= 2:
        try:
            return json.loads(s)
        except ValueError:
            return s[1:-1]
    if s.startswith("'") and s.endswith("'") and len(s) >= 2:
        return s[1:-1].replace("''", "'")
    if s.startswith("[") and s.endswith("]"):
        return [_parse_scalar(part) for part in _split_top(s[1:-1])]
    if s.startswith("{") and s.endswith("}"):
        pairs = (part.split(":", 1) for part in _split_top(s[1:-1]) if ":" in part)
        return {key.strip().strip('"'): _parse_scalar(value) for key, value in pairs}
    try:
        if re.fullmatch(r"-?\d+", s):
            return int(s)
        if re.fullmatch(r"-?\d+\.\d+", s):
            return float(s)
    except ValueError:  # more digits than Python will read as a number
        pass
    return s


def _split_top(s):
    """Split on commas outside quotes, brackets and braces."""
    parts, depth, quote, cur = [], 0, None, ""
    escaped = False
    for ch in s:
        if quote:
            cur += ch
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
            continue
        cur += ch
    if cur.strip():
        parts.append(cur)
    return parts


def _strip_comment(line):
    """The line without its `# comment`, a `#` inside quotes kept."""
    out, quote, escaped = "", None, False
    for ch in line:
        if quote:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#":
            break
        out += ch
    return out.rstrip()


def set_fields(path, fields):
    """Write `key: value` lines into a creative.md's frontmatter, replacing
    any line for the same key (with the indented lines under it) and adding
    the rest after `status:`."""
    text = read_text(path)
    fm, _ = split_frontmatter(text)
    head = fm
    for key, value in fields.items():
        line = f"{key}: {value}"
        if re.search(rf"^{key}:.*$", head, re.M):
            head = re.sub(rf"^{key}:[^\n]*(?:\n[ \t]+[^\n]*)*", lambda m: line, head, count=1, flags=re.M)
        elif re.search(r"^status:.*$", head, re.M):
            head = re.sub(r"^(status:[^\n]*)", lambda m: m.group(1) + "\n" + line, head, count=1, flags=re.M)
        else:
            head = head.rstrip("\n") + "\n" + line
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text.replace(fm, head, 1))


# ── creatives on disk ───────────────────────────────────────────────────

def creative_dirs(app_root):
    """[(name, dir)] for every folder under creatives/ holding a creative.md,
    newest first (the names start with their date)."""
    base = os.path.join(app_root, "creatives")
    if not os.path.isdir(base):
        return []
    out = []
    for name in sorted(os.listdir(base), reverse=True):
        d = os.path.join(base, name)
        if os.path.isdir(d) and os.path.isfile(os.path.join(d, "creative.md")):
            out.append((name, d))
    return out


def find_creatives(folders):
    """[(name, dir)] for the folders named, each `creatives/<name>` or just
    `<name>`, in the order given. Exit 2 for one that is not there."""
    have = creative_dirs(root())
    dirs = dict(have)
    out = []
    for folder in folders:
        name = os.path.basename(folder.rstrip("/"))
        if name not in dirs:
            die(f"social_mockup: no creative folder {name}\n  Folders: {', '.join(n for n, _ in have[:10]) or 'none yet'}\n"
                f"  Try: {ME} {have[0][0] if have else '<folder>'}", 2)
        if (name, dirs[name]) not in out:
            out.append((name, dirs[name]))
    return out


def picture_size(path):
    """(width, height) from a PNG's or JPEG's own header, else through
    Pillow when it is installed, else None."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(24)
            if head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR":
                return struct.unpack(">II", head[16:24])
            if head[:2] == b"\xff\xd8":
                fh.seek(2)
                while True:  # each segment is a marker and a length, and a start-of-frame one holds the size
                    marker, length = struct.unpack(">HH", fh.read(4))
                    if 0xFFC0 <= marker <= 0xFFCF and marker not in (0xFFC4, 0xFFC8, 0xFFCC):
                        height, width = struct.unpack(">HH", fh.read(5)[1:])
                        return width, height
                    fh.seek(length - 2, 1)
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:  # not a picture, or cut short
        return None


BRIDGE = os.path.expanduser("~/tools/taskandtool.py")
# The deliverable store takes a page up to 20 MB, pictures and clips inside it.
MAX_BYTES = 19 * 1024 * 1024
IMAGE = re.compile(r"\.(png|jpe?g|webp|gif|avif|svg)$", re.I)
VIDEO = re.compile(r"\.(mp4|webm|mov|m4v)$", re.I)

# other names a creative.md may give a platform
ALIASES = {"meta": "facebook", "twitter": "x", "google business": "gbp", "google business profile": "gbp"}
# the platforms with a layout of their own, and its CSS class
THEME = {"facebook": "fb", "instagram": "ig", "x": "x", "linkedin": "li", "tiktok": "tt"}
# Per platform: the characters shown before its "more", and the tallest and
# widest picture its feed shows.
FEED = {"facebook": {"cutoff": 125, "more": "See more", "tallest": "4:5", "widest": "1.91:1"},
        "instagram": {"cutoff": 125, "more": "more", "tallest": "4:5", "widest": "1.91:1"},
        "linkedin": {"cutoff": 150, "more": "see more"}, "tiktok": {"cutoff": 100, "more": "See more"}}
# where a profile's handle is, in public/business.md `same_as`
HANDLE = {"instagram": r"instagram\.com/([\w.]+)", "x": r"(?:x|twitter)\.com/(\w+)",
          "tiktok": r"tiktok\.com/@([\w.]+)", "linkedin": r"linkedin\.com/company/([\w-]+)",
          "facebook": r"facebook\.com/([\w.]+)"}


# ── what goes into a mockup ─────────────────────────────────────────────

def data_url(path):
    """The file as a data: URL, so the page carries it."""
    with open(path, "rb") as fh:
        return f"data:{mimetypes.guess_type(path)[0] or 'image/png'};base64," + base64.b64encode(fh.read()).decode()


def business(app):
    """(name, {platform: handle}, logo data URL or None)."""
    path = os.path.join(app, "public", "business.md")
    try:
        fm = read_record(path)[0] if os.path.isfile(path) else {}
    except Unreadable:
        fm = {}
    name = fm.get("name") if isinstance(fm.get("name"), str) and fm.get("name") != "to fill" else ""
    links = " ".join(str(u) for u in fm.get("same_as") or [])
    handles = {p: m.group(1) for p, rx in HANDLE.items() if (m := re.search(rx, links))}
    logo = None
    logo_dir = os.path.join(app, "brand", "logo")
    if os.path.isdir(logo_dir):
        found = sorted(f for f in os.listdir(logo_dir) if IMAGE.search(f))
        if found:
            logo = data_url(os.path.join(logo_dir, found[0]))
    return name or "Your business", handles, logo


def words(fm):
    """The text a reader sees, by role: caption (or primary text), headline,
    description, call to action."""
    copy = fm.get("copy") if isinstance(fm.get("copy"), dict) else {}
    text = copy.get("caption") or copy.get("primary_text") or ""
    tags = copy.get("hashtags")
    if isinstance(tags, str) and tags.strip():
        text = (str(text) + "\n\n" + tags.strip()).strip()
    return {"text": str(text), "headline": str(copy.get("headline") or ""),
            "description": str(copy.get("description") or ""), "cta": str(copy.get("cta") or "")}


def clip_size(path):
    """(width, height) of a clip through ffprobe, else None."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                            "-of", "csv=p=0:s=x", path], capture_output=True, text=True, timeout=30)
        width, height = r.stdout.strip().split("x")[:2]
        return int(width), int(height)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def media(folder, fm, first_only=False):
    """[(kind, data URL, name, (width, height) or None)] for the listed
    pictures and clips. An ad's files are placements of one picture, so
    `first_only` stops at the first. A post's are its slides."""
    out = []
    for f in fm.get("files") if isinstance(fm.get("files"), list) else []:
        if first_only and out:
            break
        f = str(f)
        path = os.path.join(folder, f)
        if not os.path.isfile(path) or not (IMAGE.search(f) or VIDEO.search(f)):
            continue
        clip = bool(VIDEO.search(f))
        out.append(("video" if clip else "image", data_url(path), f, clip_size(path) if clip else picture_size(path)))
    return out


def shape(platform, items):
    """The box the pictures are drawn in, as a CSS ratio ("1080/1080"): the
    first file's own shape, held to the tallest and widest the feed shows.
    None where the feed has no such limits or the size is not known, and the
    browser then draws each at its own shape. A 9:16 clip is a Reel and
    keeps its shape."""
    feed = FEED.get(platform, {})
    if not items or not items[0][3] or "tallest" not in feed:
        return None
    width, height = items[0][3]
    reel = items[0][0] == "video" and abs(width / height - 9 / 16) < 0.01
    for edge, beyond in (("tallest", lambda a, b: a < b), ("widest", lambda a, b: a > b)):
        a, b = (float(n) for n in feed[edge].split(":"))
        if not reel and beyond(width / height, a / b):
            return feed[edge].replace(":", "/")
    return f"{width}/{height}"


def shown(text, platform):
    """(the caption as far as the feed shows it, its "more" label or None)."""
    cut = FEED.get(platform, {}).get("cutoff")
    if not cut or len(text) <= cut:
        return text, None
    head = text[:cut]
    if " " in head and not text[cut].isspace():
        head = head.rsplit(" ", 1)[0]  # at a word, as the feeds cut
    return head.rstrip(" \n.,;:") + "…", FEED[platform]["more"]


# ── the page ────────────────────────────────────────────────────────────

def esc(s):
    return html.escape(str(s), quote=True)


def avatar(logo, name):
    """The business's logo, or its first letter in a circle."""
    if logo:
        return f'<img class="av" src="{logo}" alt="">'
    return f'<span class="av av-letter">{esc(name[:1].upper())}</span>'


def caption(text, platform, lead=""):
    """The caption cut where the platform cuts it, with the rest behind its "more"."""
    if not text:
        return ""
    head, more = shown(text, platform)
    if not more:
        return f'<p class="cap">{lead}{esc(text)}</p>'
    return (f'<p class="cap">{lead}<span class="short">{esc(head)} <button class="more" type="button">'
            f'{esc(more)}</button></span><span class="full" hidden>{esc(text)}</span></p>')


def media_block(items, box):
    """The pictures and clips in their box: one alone, or a carousel with its dots."""
    if not items:
        return '<div class="media empty">No picture or clip listed in files:</div>'
    box = f' style="aspect-ratio:{box}"' if box else ""
    slides = []
    for kind, url, name, _ in items:
        if kind == "video":
            slides.append(f'<video src="{url}" controls muted playsinline preload="metadata" aria-label="{esc(name)}"></video>')
        else:
            slides.append(f'<img src="{url}" alt="{esc(name)}">')
    if len(slides) == 1:
        return f'<div class="media"{box}>{slides[0]}</div>'
    dots = "".join("<i></i>" for _ in slides)
    return (f'<div class="media carousel"{box}>{"".join(f"<div class=slide>{s}</div>" for s in slides)}</div>'
            f'<div class="dots" aria-label="{len(slides)} slides">{dots}</div>')


def ad_bar(w, platform):
    """An ad's headline, description and button, under its picture."""
    if not (w["headline"] or w["cta"]):
        return ""
    cta = f'<span class="cta">{esc(w["cta"])}</span>' if w["cta"] else ""
    desc = f'<span class="desc">{esc(w["description"])}</span>' if w["description"] else ""
    return f'<div class="adbar adbar-{platform}"><div><b>{esc(w["headline"])}</b>{desc}</div>{cta}</div>'


# Line icons in each feed's own manner, drawn here (no platform's artwork).
ICON = {
    "like": '<path d="M7 10v11H3V10zm2 11h8.6a2 2 0 0 0 2-1.6l1.3-7A2 2 0 0 0 18.9 10H14V5.5A2.5 2.5 0 0 0 11.5 3L9 10z"/>',
    "comment": '<path d="M20 12a8 8 0 0 1-11.6 7.1L4 20l1-4.2A8 8 0 1 1 20 12z"/>',
    "share": '<path d="M13 5l8 7-8 7v-4c-5 0-8 1.5-10 5 .5-6 3.5-10 10-11z"/>',
    "send": '<path d="M22 3L2 10.5l8 3 3 8.5z M10 13.5L22 3"/>',
    "reply": '<path d="M21 11.5a8.4 8.4 0 0 1-8.5 8.4H11l-5 3v-3.6A8.4 8.4 0 0 1 12.5 3h0A8.5 8.5 0 0 1 21 11.5z"/>',
    "repost": '<path d="M4 9V7a2 2 0 0 1 2-2h11l-3-3M20 15v2a2 2 0 0 1-2 2H7l3 3"/>',
    "heart": '<path d="M12 20.5s-8-4.8-8-11A4.5 4.5 0 0 1 12 6.7a4.5 4.5 0 0 1 8 2.8c0 6.2-8 11-8 11z"/>',
    "views": '<path d="M4 20V11M9.5 20V4M15 20v-7M20.5 20V8"/>',
    "save": '<path d="M6 3h12v18l-6-5-6 5z"/>',
    "upload": '<path d="M12 3v12M7 8l5-5 5 5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3.5 3 14.5 0 18M12 3c-3 3.5-3 14.5 0 18"/>',
    "dots": '<circle cx="5" cy="12" r="1.3"/><circle cx="12" cy="12" r="1.3"/><circle cx="19" cy="12" r="1.3"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "music": '<path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>',
    "home": '<path d="M3 11l9-8 9 8v10h-6v-6H9v6H3z"/>',
    "people": '<circle cx="9" cy="8" r="4"/><path d="M2 21c0-4 3-6 7-6s7 2 7 6M16 4a4 4 0 0 1 0 8M22 21c0-3-1.5-5-4-5.7"/>',
    "inbox": '<path d="M4 4h16v12H9l-5 4z"/>',
    "person": '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4.5 3.5-7 8-7s8 2.5 8 7"/>',
}


# Each platform's mark, from Simple Icons (CC0; the marks are their owners'),
# with its colour: shown above the post to say which feed it is.
MARK = {
    "facebook": ("#0866FF", "M9.101 23.691v-7.98H6.627v-3.667h2.474v-1.58c0-4.085 1.848-5.978 5.858-5.978.401 0 .955.042 1.468.103a8.68 8.68 0 0 1 1.141.195v3.325a8.623 8.623 0 0 0-.653-.036 26.805 26.805 0 0 0-.733-.009c-.707 0-1.259.096-1.675.309a1.686 1.686 0 0 0-.679.622c-.258.42-.374.995-.374 1.752v1.297h3.919l-.386 2.103-.287 1.564h-3.246v8.245C19.396 23.238 24 18.179 24 12.044c0-6.627-5.373-12-12-12s-12 5.373-12 12c0 5.628 3.874 10.35 9.101 11.647Z"),
    "x": ("#000000", "M18.901 1.153h3.68l-8.04 9.19L24 22.846h-7.406l-5.8-7.584-6.638 7.584H.474l8.6-9.83L0 1.154h7.594l5.243 6.932ZM17.61 20.644h2.039L6.486 3.24H4.298Z"),
    "linkedin": ("#0A66C2", "M20.447 20.452h-3.554v-5.569c0-1.328-.027-3.037-1.852-3.037-1.853 0-2.136 1.445-2.136 2.939v5.667H9.351V9h3.414v1.561h.046c.477-.9 1.637-1.85 3.37-1.85 3.601 0 4.267 2.37 4.267 5.455v6.286zM5.337 7.433c-1.144 0-2.063-.926-2.063-2.065 0-1.138.92-2.063 2.063-2.063 1.14 0 2.064.925 2.064 2.063 0 1.139-.925 2.065-2.064 2.065zm1.782 13.019H3.555V9h3.564v11.452zM22.225 0H1.771C.792 0 0 .774 0 1.729v20.542C0 23.227.792 24 1.771 24h20.451C23.2 24 24 23.227 24 22.271V1.729C24 .774 23.2 0 22.222 0h.003z"),
    "instagram": ("#FF0069", "M7.0301.084c-1.2768.0602-2.1487.264-2.911.5634-.7888.3075-1.4575.72-2.1228 1.3877-.6652.6677-1.075 1.3368-1.3802 2.127-.2954.7638-.4956 1.6365-.552 2.914-.0564 1.2775-.0689 1.6882-.0626 4.947.0062 3.2586.0206 3.6671.0825 4.9473.061 1.2765.264 2.1482.5635 2.9107.308.7889.72 1.4573 1.388 2.1228.6679.6655 1.3365 1.0743 2.1285 1.38.7632.295 1.6361.4961 2.9134.552 1.2773.056 1.6884.069 4.9462.0627 3.2578-.0062 3.668-.0207 4.9478-.0814 1.28-.0607 2.147-.2652 2.9098-.5633.7889-.3086 1.4578-.72 2.1228-1.3881.665-.6682 1.0745-1.3378 1.3795-2.1284.2957-.7632.4966-1.636.552-2.9124.056-1.2809.0692-1.6898.063-4.948-.0063-3.2583-.021-3.6668-.0817-4.9465-.0607-1.2797-.264-2.1487-.5633-2.9117-.3084-.7889-.72-1.4568-1.3876-2.1228C21.2982 1.33 20.628.9208 19.8378.6165 19.074.321 18.2017.1197 16.9244.0645 15.6471.0093 15.236-.005 11.977.0014 8.718.0076 8.31.0215 7.0301.0839m.1402 21.6932c-1.17-.0509-1.8053-.2453-2.2287-.408-.5606-.216-.96-.4771-1.3819-.895-.422-.4178-.6811-.8186-.9-1.378-.1644-.4234-.3624-1.058-.4171-2.228-.0595-1.2645-.072-1.6442-.079-4.848-.007-3.2037.0053-3.583.0607-4.848.05-1.169.2456-1.805.408-2.2282.216-.5613.4762-.96.895-1.3816.4188-.4217.8184-.6814 1.3783-.9003.423-.1651 1.0575-.3614 2.227-.4171 1.2655-.06 1.6447-.072 4.848-.079 3.2033-.007 3.5835.005 4.8495.0608 1.169.0508 1.8053.2445 2.228.408.5608.216.96.4754 1.3816.895.4217.4194.6816.8176.9005 1.3787.1653.4217.3617 1.056.4169 2.2263.0602 1.2655.0739 1.645.0796 4.848.0058 3.203-.0055 3.5834-.061 4.848-.051 1.17-.245 1.8055-.408 2.2294-.216.5604-.4763.96-.8954 1.3814-.419.4215-.8181.6811-1.3783.9-.4224.1649-1.0577.3617-2.2262.4174-1.2656.0595-1.6448.072-4.8493.079-3.2045.007-3.5825-.006-4.848-.0608M16.953 5.5864A1.44 1.44 0 1 0 18.39 4.144a1.44 1.44 0 0 0-1.437 1.4424M5.8385 12.012c.0067 3.4032 2.7706 6.1557 6.173 6.1493 3.4026-.0065 6.157-2.7701 6.1506-6.1733-.0065-3.4032-2.771-6.1565-6.174-6.1498-3.403.0067-6.156 2.771-6.1496 6.1738M8 12.0077a4 4 0 1 1 4.008 3.9921A3.9996 3.9996 0 0 1 8 12.0077"),
    "tiktok": ("#000000", "M12.525.02c1.31-.02 2.61-.01 3.91-.02.08 1.53.63 3.09 1.75 4.17 1.12 1.11 2.7 1.62 4.24 1.79v4.03c-1.44-.05-2.89-.35-4.2-.97-.57-.26-1.1-.59-1.62-.93-.01 2.92.01 5.84-.02 8.75-.08 1.4-.54 2.79-1.35 3.94-1.31 1.92-3.58 3.17-5.91 3.21-1.43.08-2.86-.31-4.08-1.03-2.02-1.19-3.44-3.37-3.65-5.71-.02-.5-.03-1-.01-1.49.18-1.9 1.12-3.72 2.58-4.96 1.66-1.44 3.98-2.13 6.15-1.72.02 1.48-.04 2.96-.04 4.44-.99-.32-2.15-.23-3.02.37-.63.41-1.11 1.04-1.36 1.75-.21.51-.15 1.07-.14 1.61.24 1.64 1.82 3.02 3.5 2.87 1.12-.01 2.19-.66 2.77-1.61.19-.33.4-.67.41-1.06.1-1.79.06-3.57.07-5.36.01-4.03-.01-8.05.02-12.07z"),
}


def icon(name, size=20):
    return (f'<svg viewBox="0 0 24 24" width="{size}" height="{size}" fill="none" stroke="currentColor" '
            f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICON[name]}</svg>')


def facebook_card(ad, name, at, logo, w, pictures):
    when = "Sponsored" if ad else "Just now"
    return (f'<article class="fb"><header>{avatar(logo, name)}<div class="who"><b>{esc(name)}</b>'
            f'<small>{when} · {icon("globe", 12)}</small></div>'
            f'<span class="tools">{icon("dots")}{icon("close")}</span></header>'
            f'{caption(w["text"], "facebook")}{pictures}{ad_bar(w, "fb")}'
            f'<footer><span>{icon("like")}Like</span><span>{icon("comment")}Comment</span>'
            f'<span>{icon("share")}Share</span></footer></article>')


def instagram_card(ad, name, at, logo, w, pictures):
    sub = '<small>Sponsored</small>' if ad else ""
    return (f'<article class="ig"><header><span class="ring">{avatar(logo, name)}</span>'
            f'<div class="who"><b>{at}</b> <small>· now</small>{sub}</div>'
            f'<span class="tools">{icon("dots")}</span></header>'
            f'{pictures}{ad_bar(w, "ig")}'
            f'<div class="acts">{icon("heart", 24)}{icon("comment", 24)}{icon("send", 24)}<i></i>{icon("save", 24)}</div>'
            f'{caption(w["text"], "instagram", f"<b>{at}</b> ")}'
            f'<div class="add">Add a comment…</div></article>')


def x_card(ad, name, at, logo, w, pictures):
    return (f'<article class="x">{avatar(logo, name)}<div class="col">'
            f'<div class="who"><b>{esc(name)}</b><span>@{at} · {"Ad" if ad else "now"}</span>'
            f'<span class="tools">{icon("dots", 18)}</span></div>'
            f'{caption(w["text"] or w["headline"], "x")}{pictures}{ad_bar(w, "x")}'
            f'<footer>{icon("reply", 18)}{icon("repost", 18)}{icon("heart", 18)}{icon("views", 18)}'
            f'<span class="end">{icon("save", 18)}{icon("upload", 18)}</span></footer></div></article>')


def linkedin_card(ad, name, at, logo, w, pictures):
    when = "Promoted" if ad else f"Now · {icon('globe', 12)}"
    return (f'<article class="li"><header>{avatar(logo, name)}<div class="who"><b>{esc(name)}</b>'
            f'<small>Company page</small><small>{when}</small></div>'
            f'<span class="follow">+ Follow</span><span class="tools">{icon("dots")}</span></header>'
            f'{caption(w["text"], "linkedin")}{pictures}{ad_bar(w, "li")}'
            f'<footer><span>{icon("like")}Like</span><span>{icon("comment")}Comment</span>'
            f'<span>{icon("repost")}Repost</span><span>{icon("send")}Send</span></footer></article>')


def tiktok_card(ad, name, at, logo, w, pictures):
    cta = f'<span class="cta">{esc(w["cta"])}</span>' if ad and w["cta"] else ""
    return (f'<article class="tt">{pictures}'
            f'<nav class="tabs"><span>Following</span><b>For You</b></nav>'
            f'<div class="side"><span class="me">{avatar(logo, name)}<i>+</i></span>'
            f'{icon("heart", 34)}{icon("comment", 32)}{icon("save", 30)}{icon("share", 32)}'
            f'<span class="disc"></span></div>'
            f'<div class="over"><b>@{at}</b>{" <small>Sponsored</small>" if ad else ""}'
            f'{caption(w["text"], "tiktok")}<small class="sound">{icon("music", 13)} original sound · {at}</small>{cta}</div>'
            f'<nav class="bar"><span>{icon("home")}Home</span><span>{icon("people")}Friends</span>'
            f'<span class="plus">+</span><span>{icon("inbox")}Inbox</span><span>{icon("person")}Profile</span></nav></article>')


def plain_card(platform, name, logo, w, pictures):
    """A platform with no layout of its own: its name, the caption and the pictures."""
    return (f'<article class="plain"><header>{avatar(logo, name)}<div class="who"><b>{esc(name)}</b>'
            f'<small>{esc(LABELS.get(platform, platform))}</small></div></header>'
            f'{caption(w["text"], platform)}{pictures}{ad_bar(w, "fb")}</article>')


CARDS = {"facebook": facebook_card, "instagram": instagram_card, "x": x_card, "linkedin": linkedin_card, "tiktok": tiktok_card}


def card(platform, ad, name, handle, logo, w, items):
    """The post as `platform`'s feed lays it out: its header, its caption and
    cut, its picture frame and its action row."""
    pictures = media_block(items, shape(platform, items))
    if platform not in CARDS:
        return plain_card(platform, name, logo, w, pictures)
    at = esc(handle or re.sub(r"[^a-z0-9]", "", name.lower()))
    return CARDS[platform](ad, name, at, logo, w, pictures)


# The page around the post is the feed's own ground: Facebook's grey,
# LinkedIn's warm grey, X's and Instagram's white, TikTok's black.
CSS = """
*{box-sizing:border-box}
body{margin:0;padding:20px 16px;display:grid;gap:12px;justify-items:center;font:15px/1.35 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;color:#050505;background:#f0f2f5}
.label{font-size:13px;font-weight:600;color:#65676b;width:100%;max-width:500px;display:flex;gap:8px;align-items:center}
.mark{width:24px;height:24px;border-radius:6px;display:grid;place-items:center;flex:none}
svg{flex:none}.tools{margin-left:auto;display:flex;gap:14px;color:#65676b}
.av{width:40px;height:40px;border-radius:50%;object-fit:contain;background:#fff;flex:none}
.av-letter{display:grid;place-items:center;font-weight:700;color:#fff;background:#6b7280}
.who{display:grid;min-width:0}.who small{display:flex;align-items:center;gap:4px}
.cap{margin:0;white-space:pre-line;overflow-wrap:anywhere}
.more{border:0;background:none;padding:0;font:inherit;cursor:pointer}
.media{display:flex;background:#000}.media img,.media video{width:100%;height:100%;display:block;object-fit:contain}
.media.empty{background:#f3f4f6;color:#6b7280;padding:48px 16px;justify-content:center;font-size:13px}
.carousel{overflow-x:auto;scroll-snap-type:x mandatory}.slide{flex:0 0 100%;min-width:0;scroll-snap-align:start;display:flex}
.dots{display:flex;gap:4px;justify-content:center;padding:8px}.dots i{width:6px;height:6px;border-radius:50%;background:#c4c7cc}
.adbar{display:flex;gap:12px;align-items:center;justify-content:space-between;padding:10px 16px}.adbar div{display:grid}
.desc{font-size:13px;color:#65676b}.cta{border-radius:6px;padding:8px 14px;font-weight:600;font-size:14px;white-space:nowrap}

/* Facebook */
body.p-fb{font-family:"Segoe UI Historic","Segoe UI",Helvetica,Arial,sans-serif}
.fb{width:100%;max-width:500px;background:#fff;border-radius:8px;box-shadow:0 1px 2px rgba(0,0,0,.2);overflow:hidden}
.fb header{display:flex;gap:8px;align-items:center;padding:12px 16px 0}
.fb .who b{font-size:15px;font-weight:600}.fb .who small{font-size:13px;color:#65676b}
.fb .cap{padding:12px 16px 14px;font-size:15px}.fb .more{font-weight:600;color:#65676b}
.fb .media img{max-height:700px}.fb .adbar{background:#f0f2f5}.fb .cta{background:#e4e6eb}
.fb footer{display:flex;margin:0 16px;padding:4px 0;border-top:1px solid #ced0d4}
.fb footer span{flex:1;display:flex;gap:8px;justify-content:center;align-items:center;padding:8px 0;color:#65676b;font-weight:600;font-size:15px}

/* Instagram */
body.p-ig{background:#fff}.p-ig .label{max-width:470px}
.ig{width:100%;max-width:470px;padding-bottom:16px;border-bottom:1px solid #dbdbdb}
.ig header{display:flex;gap:10px;align-items:center;padding:0 4px 12px}
.ig .ring{padding:2px;border-radius:50%;background:linear-gradient(45deg,#f9ce34,#ee2a7b,#6228d7);display:flex}
.ig .ring .av{width:32px;height:32px;border:2px solid #fff}
.ig .who{display:flex;gap:4px;align-items:baseline;font-size:14px}.ig .who b{font-weight:600}.ig .who small{color:#737373;font-size:14px}
.ig .tools{color:#000}.ig .media{background:#fff;border:1px solid #dbdbdb;border-radius:4px;overflow:hidden}
.ig .acts{display:flex;gap:16px;padding:12px 0 8px;color:#000}.ig .acts i{flex:1}
.ig .cap{font-size:14px;line-height:18px}.ig .cap b{font-weight:600}.ig .more{color:#737373}
.ig .add{margin-top:8px;font-size:14px;color:#737373}
.adbar-ig{padding:12px 0;border-bottom:1px solid #efefef}.adbar-ig .cta{padding:0;color:#0095f6}

/* X, in its black theme ("Lights out") */
body.p-x{background:#000;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;color:#e7e9ea}
.p-x .label{max-width:600px;color:#71767b}.p-x .mark{box-shadow:0 0 0 1px #2f3336}
.x{width:100%;max-width:600px;display:flex;gap:12px;padding:12px 16px;border-top:1px solid #2f3336;border-bottom:1px solid #2f3336}
.x .col{flex:1;min-width:0;display:grid;gap:4px}
.x .who{display:flex;gap:4px;align-items:center;font-size:15px;white-space:nowrap}.x .who b{font-weight:700}.x .who span{color:#71767b}
.x .tools{color:#71767b}.x .cap{font-size:15px;line-height:20px}.x .more{color:#1d9bf0}
.x .media{margin-top:8px;border:1px solid #2f3336;border-radius:16px;overflow:hidden}.x .media img{max-height:510px}
.adbar-x{margin-top:4px;padding:8px 12px;border:1px solid #2f3336;border-radius:12px}.adbar-x .desc,.adbar-x .cta{padding:0;color:#71767b;font-weight:400}
.x footer{display:flex;justify-content:space-between;color:#71767b;padding:10px 0 0;max-width:100%}
.x footer .end{display:flex;gap:16px}

/* LinkedIn */
body.p-li{background:#f4f2ee;font-family:-apple-system,system-ui,"Segoe UI",Roboto,"Helvetica Neue",sans-serif;color:rgba(0,0,0,.9)}
.p-li .label{max-width:555px}
.li{width:100%;max-width:555px;background:#fff;border-radius:8px;box-shadow:0 0 0 1px rgba(140,140,140,.2);overflow:hidden}
.li header{display:flex;gap:8px;align-items:flex-start;padding:12px 16px 0}
.li .av{width:48px;height:48px;border-radius:4px;border:1px solid #e8e8e8}
.li .who b{font-size:14px;font-weight:600}.li .who small{font-size:12px;color:rgba(0,0,0,.6);line-height:16px}
.li .follow{margin-left:auto;color:#0a66c2;font-weight:600;font-size:16px;white-space:nowrap}.li .tools{margin-left:12px;color:rgba(0,0,0,.6)}
.li .cap{padding:8px 16px 12px;font-size:14px;line-height:20px}.li .more{color:rgba(0,0,0,.6)}
.li .media{background:#f3f2ef}.li .media img{max-height:700px}
.adbar-li{background:#eef3f8}.adbar-li .cta{border:1px solid #0a66c2;color:#0a66c2;border-radius:16px;padding:4px 14px}
.li footer{display:flex;margin:0 16px;padding:4px 0;border-top:1px solid #e8e8e8}
.li footer span{flex:1;display:flex;gap:6px;justify-content:center;align-items:center;padding:12px 0;color:rgba(0,0,0,.6);font-weight:600;font-size:14px}

/* TikTok */
body.p-tt{background:#121212}.p-tt .label{color:#a8a8a8;max-width:360px}.p-tt .mark{box-shadow:0 0 0 1px #333}
.tt{position:relative;width:100%;max-width:360px;aspect-ratio:9/16;background:#000;color:#fff;border-radius:18px;overflow:hidden;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
.tt .media{position:absolute;inset:0;background:#000}
.tt .tabs{position:absolute;top:14px;left:0;right:0;display:flex;gap:18px;justify-content:center;font-size:16px;text-shadow:0 1px 2px rgba(0,0,0,.5)}
.tt .tabs span{color:rgba(255,255,255,.7);font-weight:600}.tt .tabs b{border-bottom:2px solid #fff;padding-bottom:4px}
.tt .side{position:absolute;right:8px;bottom:96px;display:grid;gap:18px;justify-items:center;filter:drop-shadow(0 1px 2px rgba(0,0,0,.5))}
.tt .me{position:relative;display:flex}.tt .me .av{width:46px;height:46px;border:2px solid #fff}
.tt .me i{position:absolute;left:50%;bottom:-8px;transform:translateX(-50%);width:20px;height:20px;border-radius:50%;background:#fe2c55;color:#fff;font:700 15px/20px sans-serif;text-align:center;font-style:normal}
.tt .disc{width:40px;height:40px;border-radius:50%;background:radial-gradient(circle,#555 25%,#222 26%,#222 60%,#444 62%)}
.tt .over{position:absolute;left:12px;right:72px;bottom:72px;display:grid;gap:6px;font-size:15px;text-shadow:0 1px 2px rgba(0,0,0,.6)}
.tt .over small{color:#eee;font-size:13px;display:flex;gap:6px;align-items:center}.tt .cap{font-size:14px}.tt .more{color:#fff;font-weight:600}
.tt .cta{background:#fe2c55;color:#fff;text-align:center;text-shadow:none}
.tt .bar{position:absolute;left:0;right:0;bottom:0;height:56px;background:#000;display:flex;justify-content:space-around;align-items:center;font-size:10px}
.tt .bar span{display:grid;justify-items:center;gap:2px;color:#bbb}.tt .bar span:first-child{color:#fff}
.tt .bar .plus{width:42px;height:28px;border-radius:8px;background:#fff;color:#000;font:700 22px/28px sans-serif;box-shadow:-3px 0 0 #25f4ee,3px 0 0 #fe2c55}
.tt .dots{position:absolute;bottom:60px;left:0;right:0}

/* any other platform */
.plain{width:100%;max-width:500px;background:#fff;border-radius:8px;box-shadow:0 1px 2px rgba(0,0,0,.2);overflow:hidden}
.plain header{display:flex;gap:8px;align-items:center;padding:12px 16px}.plain .who small{color:#65676b;font-size:13px}
.plain .cap{padding:0 16px 12px}.plain .more{font-weight:600;color:#65676b}.plain .adbar{background:#f0f2f5}.plain .cta{background:#e4e6eb}
"""

JS = """document.querySelectorAll('.more').forEach(b=>b.addEventListener('click',()=>{const p=b.closest('.cap');p.querySelector('.short').hidden=true;p.querySelector('.full').hidden=false}))"""


def page(title, label, article, platform):
    """The whole page: the platform's mark and name above the post, never in it."""
    mark = MARK.get(platform)
    badge = (f'<span class="mark" style="background:{mark[0]}"><svg viewBox="0 0 24 24" width="14" height="14" '
             f'fill="#fff" aria-hidden="true"><path d="{mark[1]}"/></svg></span>') if mark else ""
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)}</title>'
            f'<style>{CSS}</style></head><body class="p-{THEME.get(platform, "plain")}">'
            f'<div class="label">{badge}{esc(label)}</div>{article}<script>{JS}</script></body></html>\n')


def drawn(platform, items):
    """What the page holds, for the output: "1 picture", "2 clips", and the
    box they are drawn inside when it is not their own shape."""
    pictures = sum(1 for kind, *_ in items if kind == "image")
    clips = len(items) - pictures
    parts = [f"{pictures} picture{'s' if pictures != 1 else ''}"]
    if clips:
        parts.append(f"{clips} clip{'s' if clips != 1 else ''}")
    box = shape(platform, items)
    if box and box != "{}/{}".format(*items[0][3]):
        parts.append(f"drawn whole inside {box.replace('/', ':')}")
    return ", ".join(parts)


def said(platform, ad, w):
    """The output lines for what a reader sees: the caption up to its cut,
    and an ad's headline and call to action."""
    head, more = shown(w["text"] or (w["headline"] if platform == "x" else ""), platform)
    head = " ".join(head.split())
    lines = []
    if head:
        rest = f" and {len(head) - 300} more characters" if len(head) > 300 else ""
        lines.append(f'shows: "{head[:300]}{" " + more if more else ""}"' + rest)
    if ad:
        lines += [f'{what}: "{w[key]}"' for key, what in (("headline", "headline"), ("cta", "call to action")) if w[key]]
    return lines


def build(name, folder, who):
    """(path, html, title, summary, what the feed shows) for one creative folder."""
    try:
        fm, _ = read_record(os.path.join(folder, "creative.md"))
    except Unreadable as e:
        die(f"social_mockup: creatives/{name}/creative.md {e}\n  Nothing was written for it.\n  Try: head -20 creatives/{name}/creative.md")
    platform = str(fm.get("platform") or "").strip().lower()
    platform = ALIASES.get(platform, platform)
    ad = str(fm.get("kind") or "").strip().lower() == "ad"
    if not platform:
        die(f"social_mockup: creatives/{name}/creative.md names no platform in its frontmatter\n  Nothing was written for it.\n"
            f"  Try: head -20 creatives/{name}/creative.md")
    items = media(folder, fm, first_only=ad)
    business_name, handles, logo = who
    label = f'{LABELS.get(platform, platform)} {"ad" if ad else "post"}'
    slug = re.sub(r"^\d{4}-\d{2}-\d{2}-", "", name).replace("-", " ").strip()
    title = f"{slug[:1].upper() + slug[1:]} ({label})"
    w = words(fm)
    article = card(platform, ad, business_name, handles.get(platform), logo, w, items)
    doc = page(title, f"Mockup: {label}, not posted", article, platform)
    if len(doc) > MAX_BYTES:
        die(f"social_mockup: creatives/{name} would be a {len(doc) / 1048576:.1f} MB page, and a deliverable holds at most "
            f"{MAX_BYTES // 1048576} MB\n  List fewer files, or a shorter clip, in its creative.md.\n  Try: {ME} {name}")
    plain = "" if platform in THEME else ", a plain card (no layout of its own)"
    summary = f"{label}, {drawn(platform, items)}, {len(doc) / 1048576:.1f} MB{plain}"
    return os.path.join(folder, "mockup.html"), doc, title, summary, said(platform, ad, w)


def read_page(path):
    """The mockup already on disk, or None."""
    try:
        return read_text(path)
    except (OSError, Unreadable):
        return None


def write_mockups(folders):
    """Write each folder's mockup.html, unless it is already that page.
    [(folder name, dir, page path, title, [output lines])]."""
    who = business(root())
    built = []
    for name, folder in find_creatives(folders):
        path, doc, title, summary, lines = build(name, folder, who)
        unchanged = read_page(path) == doc
        if not unchanged:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(doc)
        first = f"creatives/{name}/mockup.html  {summary}" + (", unchanged" if unchanged else "")
        built.append((name, folder, path, title, [first, *lines]))
    return built


# ── sending ─────────────────────────────────────────────────────────────

def create_deliverables(pages, message):
    """Show the pages [(path, title)] as one group of deliverables. Their ids, in order."""
    if not os.path.isfile(BRIDGE):
        die(f"social_mockup: the platform's bridge is not on this computer ({BRIDGE}). The mockups were written and nothing was sent.\n"
            f"  --send works on the app's machine.\n  Try: ls {os.path.dirname(BRIDGE)}")
    items = [{"path": path, "title": title} for path, title in pages]
    r = subprocess.run([sys.executable, BRIDGE, "create-deliverables", "--file", "-", "--message", message, "--json"],
                       input=json.dumps(items), capture_output=True, text=True, timeout=600)
    try:
        result = json.loads(r.stdout or r.stderr or "{}")
    except ValueError:
        result = {}
    ids = [d.get("id") for d in result.get("deliverables") or []]
    if r.returncode != 0 or not result.get("ok") or len(ids) != len(items):
        reason = result.get("error") or (r.stderr or r.stdout).strip()[:400] or f"exit {r.returncode}"
        die(f"social_mockup: the deliverables were not created: {reason}\n  Nothing was marked sent.\n"
            f"  Try: {result.get('try') or again()}")
    return ids


def already_shown(built):
    """The mockups split in two: those still to show the owner, and a line
    for each one a deliverable already shows."""
    to_send, left = [], []
    for name, folder, path, title, lines in built:
        fm, _ = read_record(os.path.join(folder, "creative.md"))
        if fm.get("deliverable") and fm.get("status") in ("sent", "approved", "rejected", "posted"):
            left.append(f"  creatives/{name}/mockup.html  already shown as deliverable:{fm['deliverable']} ({fm.get('status')}), "
                        "left alone (--again shows a revision)")
        else:
            to_send.append((name, folder, path, title, lines))
    return to_send, left


def send(built, message, revision):
    """Show the mockups to the owner as deliverables and mark
    each creative.md sent. One already shown is left alone unless `revision`."""
    to_send, left, ids = built, [], []
    if not revision:
        to_send, left = already_shown(built)
    if to_send:
        ids = create_deliverables([(path, title) for _, _, path, title, _ in to_send], message)
        for (_, folder, *_), i in zip(to_send, ids):
            set_fields(os.path.join(folder, "creative.md"), {"status": "sent", "deliverable": i})
    print(f"social_mockup: {len(to_send)} shown in this chat as deliverables, marked sent" if to_send
          else "social_mockup: nothing new to show")
    for (*_, lines), i in zip(to_send, ids):
        print("  " + "\n    ".join([f"{lines[0]}, deliverable:{i}", *lines[1:]]))
    for line in left:
        print(line)
    print("\nNext: say in this chat what approval will do. The owner's answer arrives here "
          "(python3 ~/tools/taskandtool.py list-deliverables)" if to_send
          else "\nNext: python3 ~/tools/taskandtool.py list-deliverables shows what waits for the owner")


def main():
    ap = Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folders", nargs="+", help="creative folders (creatives/<folder> or just its name)")
    ap.add_argument("--send", metavar="MESSAGE", help="show them in this chat as deliverables, with this line for the owner")
    ap.add_argument("--again", action="store_true", help="with --send: show creatives already sent, as a revision")
    args = ap.parse_args()
    names = " ".join(os.path.basename(f.rstrip("/")) for f in args.folders)
    if args.again and args.send is None:
        die(f"social_mockup: --again goes with --send\n  Try: {ME} {names} --send \"<one line for the owner>\" --again", 2)
    if args.send is not None and not args.send.strip():
        die(f"social_mockup: --send needs a line for the owner\n  Try: {ME} {names} --send \"Two posts for Friday\"", 2)

    built = write_mockups(args.folders)
    if args.send is not None:
        send(built, args.send.strip(), args.again)
        return
    print(f"social_mockup: {len(built)} mockup{'s' if len(built) != 1 else ''} written")
    for *_, lines in built:
        print("  " + "\n    ".join(lines))
    print(f"\nNothing was sent. To show the owner: {ME} {names} --send \"<one line for the owner>\"")


if __name__ == "__main__":
    main()