#!/usr/bin/env python3
"""Build the animated SVG panels of the profile README into assets/.

Run from the repository root:

    python tools/build_assets.py

Every SVG is self-contained (no external fonts, images or scripts), so GitHub
shows it and nothing breaks when a third-party image service goes down. Text
sits glyph by glyph on a monospace grid, so the layout holds with whatever
monospace font the viewer has. The animations are CSS and SMIL. With
prefers-reduced-motion nothing moves and the text stays readable: the CSS
animations stop, and each SMIL-driven part gives way to a still one (motion()).
"""
from __future__ import annotations

import math
import random
from pathlib import Path
from xml.etree import ElementTree
from xml.sax.saxutils import escape

ASSETS = Path(__file__).resolve().parent.parent / "assets"

WIDTH = 1200
GRID = 0.6  # cell width of the monospace grid, as a share of the font size
FONT = ("'JetBrains Mono','Fira Code','Cascadia Code','SF Mono',Menlo,Consolas,"
        "'DejaVu Sans Mono','Liberation Mono','Courier New',monospace")

BG, BAR, EDGE, PANEL = "#0b0f14", "#11171f", "#1d2530", "#0c131a"
GREEN, CYAN, MAGENTA, BLUE, AMBER = "#39ff14", "#00e5ff", "#ff2bd6", "#4d8dff", "#ffb000"
TEXT, DIM, WHITE, HEAD = "#c9d1d9", "#8b949e", "#eaffe6", "#d9ffd0"

SVG_NS = "{http://www.w3.org/2000/svg}"
SMIL_TAGS = {"animate", "animateMotion", "animateTransform", "set"}
SHARED_TAGS = {"clipPath", "linearGradient", "radialGradient", "pattern", "mask", "filter"}  # used by reference

BASE_CSS = """
text{font-family:FONT;font-variant-ligatures:none}
.blink{animation:blink 1.06s steps(1,end) infinite}
@keyframes blink{50%{opacity:0}}
.pulse{animation:pulse 1.6s ease-in-out infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.25}}
.rise{animation:rise .45s ease-out both}
@keyframes rise{from{opacity:0;transform:translateX(-12px)}to{opacity:1;transform:none}}
.beam{animation:beam 7s linear infinite}
@keyframes beam{from{transform:translateY(-200px)}to{transform:translateY(720px)}}
.tw{animation:tw 3.4s ease-in-out infinite}
@keyframes tw{0%,100%{opacity:.05}50%{opacity:.8}}
.flow{stroke-dasharray:10 9;animation:flow 1.1s linear infinite}
@keyframes flow{to{stroke-dashoffset:-19}}
@media (prefers-reduced-motion:reduce){*{animation:none!important}.tw{opacity:.3}
.smil{display:none}.still{display:inline}}
""".replace("FONT", FONT)

FILTERS = (
    '<filter id="glow" x="-10%" y="-40%" width="120%" height="180%">'
    '<feGaussianBlur stdDeviation="5" result="b"/>'
    '<feMerge><feMergeNode in="b"/><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
    '<filter id="soft" x="-50%" y="-50%" width="200%" height="200%">'
    '<feGaussianBlur stdDeviation="3" result="b"/>'
    '<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
    '<pattern id="scan" width="4" height="4" patternUnits="userSpaceOnUse">'
    '<rect width="4" height="1.2" fill="#000" fill-opacity=".5"/></pattern>'
    '<linearGradient id="beam" x1="0" y1="0" x2="0" y2="1">'
    f'<stop offset="0" stop-color="{GREEN}" stop-opacity="0"/>'
    f'<stop offset=".5" stop-color="{GREEN}" stop-opacity=".08"/>'
    f'<stop offset="1" stop-color="{GREEN}" stop-opacity="0"/></linearGradient>'
    '<radialGradient id="vignette" cx="50%" cy="50%" r="72%">'
    '<stop offset=".6" stop-color="#000" stop-opacity="0"/>'
    '<stop offset="1" stop-color="#000" stop-opacity=".55"/></radialGradient>'
)

# 5 x 7 pixel font for the big titles
PIXEL_FONT = {
    "A": (".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    "B": ("####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."),
    "C": (".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."),
    "D": ("####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."),
    "E": ("#####", "#....", "#....", "####.", "#....", "#....", "#####"),
    "F": ("#####", "#....", "#....", "####.", "#....", "#....", "#...."),
    "H": ("#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    "I": ("#####", "..#..", "..#..", "..#..", "..#..", "..#..", "#####"),
    "K": ("#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"),
    "L": ("#....", "#....", "#....", "#....", "#....", "#....", "#####"),
    "M": ("#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"),
    "N": ("#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"),
    "O": (".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "P": ("####.", "#...#", "#...#", "####.", "#....", "#....", "#...."),
    "T": ("#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."),
    "U": ("#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "Y": ("#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."),
    " ": (".....",) * 7,
}

RAIN_CHARS = "0101010101" + "0123456789ABCDEF" + "<>/{}[]$#*+=;:"

# The loop every panel comes back to
STAGES = ("Secure", "Plan", "Code", "Build", "Test", "Release", "Deploy", "Operate", "Monitor",
          "Automate", "Improve", "Repeat")


def cell(size: float) -> float:
    return size * GRID


def text(x: float, y: float, s: str, size: float, fill: str, weight: str | None = None,
         cw: float | None = None) -> str:
    """One <text> with every glyph on the grid that starts at x."""
    cw = cw or cell(size)
    xs = " ".join(f"{x + i * cw:.1f}" for i in range(len(s)))
    weight_attr = f' font-weight="{weight}"' if weight else ""
    return (f'<text x="{xs}" y="{y:.1f}" font-size="{size}" fill="{fill}"{weight_attr} '
            f'xml:space="preserve">{escape(s)}</text>')


def line(x: float, y: float, parts, size: float, cw: float | None = None) -> tuple[str, int]:
    """Coloured pieces of one line, each starting where the last one ended. Returns (markup, columns)."""
    cw = cw or cell(size)
    out, col = [], 0
    for s, fill, weight in parts:
        out.append(text(x + col * cw, y, s, size, fill, weight, cw))
        col += len(s)
    return "".join(out), col


def fits(s: str, size: float, room: float, what: str) -> None:
    """Stop the build when a grid text is wider than the room it has."""
    if len(s) * cell(size) > room:
        raise SystemExit(f"{what}: {s!r} needs {len(s) * cell(size):.0f} px, has {room:.0f}")


def pixels(word: str, p: float, gap: float = 2.0) -> tuple[str, float]:
    """The word in the pixel font, top left at (0, 0). Returns (rects, width)."""
    rects = []
    for i, ch in enumerate(word):
        for r, row in enumerate(PIXEL_FONT[ch]):
            for c, bit in enumerate(row):
                if bit == "#":
                    rects.append(f'<rect x="{(i * 6 + c) * p:.1f}" y="{r * p:.1f}" width="{p - gap:.1f}" '
                                 f'height="{p - gap:.1f}" rx="{p / 6:.1f}"/>')
    return "".join(rects), (len(word) * 6 - 1) * p - gap


def corner_title(word: str, y: float = 62, p: float = 5, fill: str = GREEN) -> str:
    """A small pixel title in the top right corner of a window."""
    rects, tw = pixels(word, p, 1.4)
    return f'<g transform="translate({WIDTH - 40 - tw:.1f},{y})" fill="{fill}" filter="url(#soft)">{rects}</g>'


def svg(height: int, title: str, desc: str, css: str, defs: str, body: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" '
            f'viewBox="0 0 {WIDTH} {height}"><title>{escape(title)}</title><desc>{escape(desc)}</desc>'
            f"<style><![CDATA[{BASE_CSS}{css}]]></style><defs>{FILTERS}{defs}</defs>{body}</svg>\n")


def motion(moving: str, still: str = "") -> str:
    """A part that SMIL moves, and the still part that stands in for it under prefers-reduced-motion.

    CSS cannot stop a SMIL animation, so the reduced-motion rule hides the moving part and shows the
    still one. The still part is hidden by an attribute, so it stays hidden where the style sheet is
    not read.
    """
    out = f'<g class="smil">{moving}</g>'
    if still:
        out += f'<g class="still" display="none">{still}</g>'
    return out


def check_motion(name: str, markup: str) -> None:
    """Stop the build when a SMIL animation would still show under prefers-reduced-motion.

    A SMIL element must sit in a motion() part, or in a clip path or gradient that only such parts use.
    It must animate its own parent: hiding a part does not stop an animation that points at another element.
    """
    root = ElementTree.fromstring(markup)
    parent = {child: node for node in root.iter() for child in node}

    def kind(node) -> str:
        return node.tag.removeprefix(SVG_NS)

    def ancestors(node):
        while node is not None:
            yield node
            node = parent.get(node)

    def hidden(node) -> bool:
        return any("smil" in step.get("class", "").split() for step in ancestors(node))

    def points_at(node, target: str) -> bool:
        values = list(node.attrib.values())
        if kind(node) == "style":
            values.append(node.text or "")
        return any(f"url(#{target})" in value or value == f"#{target}" for value in values)

    for node in root.iter():
        if kind(node) not in SMIL_TAGS:
            continue
        if any(key.endswith("href") for key in node.attrib):
            raise SystemExit(f"{name}: a <{kind(node)}> points at another element, so motion() cannot hide it")
        if hidden(node):
            continue
        shared = next((step.get("id") for step in ancestors(node) if kind(step) in SHARED_TAGS and step.get("id")),
                      None)
        if shared is None:
            raise SystemExit(f"{name}: a <{kind(node)}> outside motion() keeps moving under prefers-reduced-motion")
        loose = [kind(user) for user in root.iter() if points_at(user, shared) and not hidden(user)]
        if loose:
            raise SystemExit(f"{name}: #{shared} is animated and used outside motion() by {loose}")


def window(height: int, caption: str, clip_id: str) -> tuple[str, str, str, str]:
    """A terminal window: (defs, background, title bar, border to draw last)."""
    w = WIDTH
    box = f'gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="{w}" y2="{height}"'
    stops = (f'<stop offset="0" stop-color="{GREEN}"/><stop offset=".5" stop-color="{CYAN}"/>'
             f'<stop offset="1" stop-color="{MAGENTA}"/>')
    defs = (f'<clipPath id="{clip_id}"><rect x="2" y="2" width="{w - 4}" height="{height - 4}" rx="15"/></clipPath>'
            f'<linearGradient id="{clip_id}-neon" {box}>{stops}'
            f'<animateTransform attributeName="gradientTransform" type="rotate" from="0 {w / 2:.0f} {height / 2:.0f}" '
            f'to="360 {w / 2:.0f} {height / 2:.0f}" dur="11s" repeatCount="indefinite"/></linearGradient>'
            f'<linearGradient id="{clip_id}-neon-still" {box}>{stops}</linearGradient>')
    back = f'<rect x="1.5" y="1.5" width="{w - 3}" height="{height - 3}" rx="16" fill="{BG}"/>'
    bar = (f'<g clip-path="url(#{clip_id})"><rect width="{w}" height="44" fill="{BAR}"/>'
           f'<rect y="44" width="{w}" height="1" fill="{EDGE}"/></g>'
           '<circle cx="28" cy="22.5" r="7" fill="#ff5f56"/>'
           '<circle cx="50" cy="22.5" r="7" fill="#ffbd2e"/>'
           '<circle cx="72" cy="22.5" r="7" fill="#27c93f"/>'
           f'<text x="{w / 2:.0f}" y="28" font-size="15" fill="{DIM}" text-anchor="middle">{escape(caption)}</text>')

    def edge(gradient: str) -> str:
        return (f'<rect x="1.5" y="1.5" width="{w - 3}" height="{height - 3}" rx="16" fill="none" '
                f'stroke="url(#{gradient})" stroke-opacity=".62" stroke-width="2"/>')

    border = motion(edge(f"{clip_id}-neon"), edge(f"{clip_id}-neon-still"))
    return defs, back, bar, border


def crt(height: int, clip_id: str) -> str:
    """Scan lines and a dark edge over the whole window."""
    return (f'<g clip-path="url(#{clip_id})"><rect width="{WIDTH}" height="{height}" fill="url(#scan)" '
            f'opacity=".3"/><rect width="{WIDTH}" height="{height}" fill="url(#vignette)"/></g>')


def beam(clip_id: str) -> str:
    return (f'<g clip-path="url(#{clip_id})"><rect y="0" width="{WIDTH}" height="170" '
            'fill="url(#beam)" class="beam"/></g>')


def sparkles(rnd: random.Random, count: int, height: int, top: int = 56) -> str:
    """Small stars that fade in and out behind the content."""
    out = []
    for _ in range(count):
        x, y = rnd.uniform(16, WIDTH - 16), rnd.uniform(top, height - 14)
        out.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{rnd.choice((0.9, 1.1, 1.4, 1.8))}" '
                   f'fill="{rnd.choice((WHITE, WHITE, GREEN, CYAN))}" class="tw" '
                   f'style="animation-duration:{rnd.uniform(2.4, 5.4):.1f}s;'
                   f'animation-delay:{-rnd.uniform(0, 5):.1f}s"/>')
    return "".join(out)


def prompt(x: float, y: float, size: float, command: str, path: str = "~") -> str:
    """The two-line Kali prompt with a command after it."""
    first, _ = line(x, y, [("┌──(", GREEN, None), ("codemikemike㉿kali", BLUE, "700"),
                           (")-[", GREEN, None), (path, WHITE, "700"), ("]", GREEN, None)], size)
    second, _ = line(x, y + size * 1.45, [("└─", GREEN, None), ("$", BLUE, "700"),
                                          (" " + command, TEXT, None)], size)
    return first + second


def lock(cx: float, cy: float, colour: str = CYAN) -> str:
    """A padlock with its body centred a little below (cx, cy)."""
    return (f'<g class="pulse" filter="url(#soft)">'
            f'<path d="M{cx - 11},{cy - 2} v-9 a11,11 0 0 1 22,0 v9" fill="none" stroke="{colour}" stroke-width="4.5"/>'
            f'<rect x="{cx - 18}" y="{cy - 4}" width="36" height="27" rx="5" fill="{colour}"/></g>'
            f'<circle cx="{cx}" cy="{cy + 6}" r="4.5" fill="{BG}"/>'
            f'<rect x="{cx - 1.8}" y="{cy + 7}" width="3.6" height="9" fill="{BG}"/>')


def rain(rnd: random.Random, columns: int = 34, size: int = 15, step: int = 20) -> str:
    """Falling columns of characters, quiet enough to read text on top."""
    span = (WIDTH - 40) / columns
    out = []
    for c in range(columns):
        x = 20 + c * span + rnd.uniform(-4, 4)
        n = rnd.randint(8, 16)
        dur = rnd.uniform(7, 15)
        delay = -rnd.uniform(0, dur)
        glyphs = []
        for i in range(n):
            head = i == n - 1
            opacity = 0.95 if head else 0.1 + 0.75 * (i / (n - 1)) ** 1.5
            glyphs.append(f'<text x="{x:.1f}" y="{i * step}" font-size="{size}" fill="{HEAD if head else GREEN}" '
                          f'fill-opacity="{opacity:.2f}">{escape(rnd.choice(RAIN_CHARS))}</text>')
        out.append(f'<g class="drop" style="animation-duration:{dur:.2f}s;animation-delay:{delay:.2f}s">'
                   + "".join(glyphs) + "</g>")
    return '<g opacity=".22">' + "".join(out) + "</g>"


def typing(lines: list[str], x0: float, y: float, size: float, fill: str, prefix: str,
           t_type: float = 0.06, hold: float = 1.8, t_del: float = 0.03, gap: float = 0.4) -> tuple[str, str]:
    """Lines typed, held and erased one after the other, for ever. Returns (defs, markup).

    Under prefers-reduced-motion the first line stands fully typed.
    """
    cw = cell(size)
    starts, t = [], 0.0
    for s in lines:
        starts.append(t)
        t += len(s) * (t_type + t_del) + hold + gap
    period = t
    defs, marks, cursor = [], [], {0.0: x0}
    for idx, (s, start) in enumerate(zip(lines, starts)):
        n = len(s)
        width = {0.0: 0.0}
        for k in range(1, n + 1):
            width[round(start + k * t_type, 3)] = k * cw + 1
        erase = start + n * t_type + hold
        for k in range(1, n + 1):
            width[round(erase + k * t_del, 3)] = (n - k) * cw + (1 if k < n else 0)
        times = sorted(width)
        key_times = ";".join(f"{tm / period:.4f}" for tm in times)
        values = ";".join(f"{width[tm]:.1f}" for tm in times)
        base = n * cw + 1 if idx == 0 else 0
        clip = f"{prefix}{idx}"
        defs.append(f'<clipPath id="{clip}"><rect x="{x0 - 1:.1f}" y="{y - size:.1f}" width="{base:.1f}" '
                    f'height="{size * 1.5:.1f}"><animate attributeName="width" dur="{period:.2f}s" '
                    f'repeatCount="indefinite" calcMode="discrete" keyTimes="{key_times}" values="{values}"/>'
                    "</rect></clipPath>")
        marks.append(f'<g clip-path="url(#{clip})">{text(x0, y, s, size, fill)}</g>')
        for tm in times:
            if tm >= start:
                cursor[tm] = x0 + max(width[tm] - 1, 0)
    times = sorted(cursor)
    key_times = ";".join(f"{tm / period:.4f}" for tm in times)
    values = ";".join(f"{cursor[tm]:.1f}" for tm in times)

    def caret(child: str = "") -> str:
        return (f'<rect x="{x0 + len(lines[0]) * cw:.1f}" y="{y - size * 0.8:.1f}" width="{cw * 0.85:.1f}" '
                f'height="{size:.1f}" fill="{GREEN}" class="blink">{child}</rect>')

    marks.append(caret(f'<animate attributeName="x" dur="{period:.2f}s" repeatCount="indefinite" '
                       f'calcMode="discrete" keyTimes="{key_times}" values="{values}"/>'))
    still = text(x0, y, lines[0], size, fill) + caret()
    return "".join(defs), motion("".join(marks), still)


def powerline(x: float, y: float, h: float, size: float, segments) -> tuple[str, float]:
    """Status bar segments (label, background, foreground); the first one gets a pulsing dot.

    Returns (markup, right edge)."""
    cw = cell(size) * 1.12
    shapes, labels, pos = [], [], x
    for i, (label, bg, fg) in enumerate(segments):
        lead = 34 if i == 0 else 26
        w = lead + len(label) * cw + 14
        shapes.append(f'<path d="M{pos:.1f},{y} h{w:.1f} l14,{h / 2:.1f} l-14,{h / 2:.1f} h{-w:.1f} z" fill="{bg}"/>')
        if i == 0:
            labels.append(f'<circle cx="{pos + 18:.1f}" cy="{y + h / 2:.1f}" r="5" fill="{fg}" class="pulse"/>')
        labels.append(text(pos + lead, y + h / 2 + size * 0.36, label, size, fg, "700", cw))
        pos += w
    return "".join(reversed(shapes)) + "".join(labels), pos + 14


def build_header() -> str:
    h = 466
    rnd = random.Random(1337)
    win_defs, back, bar, border = window(h, "codemikemike@kali: ~/github", "hdr")
    p = 15
    rects, tw = pixels("CODEMIKEMIKE", p)
    tx, ty, th = (WIDTH - tw) / 2, 156, 7 * p - 2
    role_y, info_y, bar_y = 320, 366, 398
    roles = ["Hi, I'm Michael — aka codemikemike",
             "System Engineer · DevSecOps & Cybersecurity",
             "C · C++ · C# · Python · Bash",
             "OWASP member · CTF player @ Team Jutlandia",
             "Homelab: Proxmox · Debian · Kali Linux",
             "AI-assisted, agent-based engineering",
             "4th semester datamatiker @ UCL"]
    size = 28
    for role in roles:
        fits(role, size, WIDTH - 40 - (tx + 2 * cell(size)), "header role")
    type_defs, typed = typing(roles, tx + 2 * cell(size), role_y, size, WHITE, "role")
    info_parts = [("[+] ", GREEN, "700"), ("base ", DIM, None), ("Hjørring, DK", TEXT, None),
                  ("   [+] ", GREEN, "700"), ("focus ", DIM, None), ("DevSecOps · Cybersecurity", TEXT, None),
                  ("   [+] ", GREEN, "700"), ("mode ", DIM, None), ("build · break · fix", TEXT, None)]
    fits("".join(s for s, _, _ in info_parts), 16, WIDTH - 40 - tx, "header info")
    info, _ = line(tx, info_y, info_parts, 16)
    left, right, top, bottom, arm = tx - 20, tx + tw + 20, ty - 18, ty + th + 18, 26
    hud = "".join(
        f'<path d="M{x0},{y0 + dy} V{y0} H{x0 + dx}" fill="none" stroke="{CYAN}" stroke-width="2.5" stroke-opacity=".75"/>'
        for x0, y0, dx, dy in ((left, top, arm, arm), (right, top, -arm, arm), (left, bottom, arm, -arm),
                               (right, bottom, -arm, -arm)))
    hud += (text(left, top - 10, "▸ IDENT: codemikemike", 14, CYAN)
            + f'<text x="{right:.1f}" y="{top - 10:.1f}" font-size="14" fill="{GREEN}" text-anchor="end" '
              'font-weight="700" class="pulse">[ ACCESS GRANTED ]</text>')
    title = (f'<g filter="url(#glow)" class="boot">'
             f'<use href="#title" x="{tx:.1f}" y="{ty}" fill="{MAGENTA}" class="g1"/>'
             f'<use href="#title" x="{tx:.1f}" y="{ty}" fill="{CYAN}" class="g2"/>'
             f'<use href="#title" x="{tx:.1f}" y="{ty}" fill="{GREEN}" class="gm"/>'
             f'<g clip-path="url(#slice)"><use href="#title" x="{tx:.1f}" y="{ty}" fill="{HEAD}" class="g3"/></g>'
             "</g>")
    status, edge = powerline(40, bar_y, 36, 15, [("ONLINE", GREEN, "#06120a"),
                                                 ("SYSTEM ENGINEER", "#0f2a17", GREEN),
                                                 ("DEVSECOPS · CYBERSECURITY", "#0c2530", CYAN),
                                                 ("UCL · 4TH SEMESTER", "#2a0f28", "#ff8af0")])
    ssh = "ssh codemikemike@github.com"
    if edge + 20 > 1160 - len(ssh) * cell(15):
        raise SystemExit("header status bar runs into the ssh text")
    status += (f'<text x="1160" y="{bar_y + 23.5}" font-size="15" fill="{DIM}" text-anchor="end">'
               f"{ssh}</text>")
    css = """
.drop{animation:drop 10s linear infinite}
@keyframes drop{from{transform:translateY(-340px)}to{transform:translateY(480px)}}
.boot{animation:boot 1.4s steps(1,end) both}
@keyframes boot{0%{opacity:0}12%{opacity:1}18%{opacity:.15}26%{opacity:1}31%{opacity:.4}38%{opacity:1}}
.g1,.g2,.g3{opacity:0}
.g1{animation:g1 6s steps(1,end) infinite}
.g2{animation:g2 6s steps(1,end) infinite}
.g3{animation:g3 6s steps(1,end) infinite}
.gm{animation:gm 6s steps(1,end) infinite}
@keyframes g1{0%{opacity:0}38%{opacity:.85;transform:translate(-6px,1px)}39.5%{opacity:0;transform:none}84%{opacity:.9;transform:translate(-8px,2px)}86%{transform:translate(6px,-2px)}88%{transform:translate(-4px,0)}90%{opacity:0;transform:none}}
@keyframes g2{0%{opacity:0}38%{opacity:.85;transform:translate(6px,-1px)}39.5%{opacity:0;transform:none}84%{opacity:.9;transform:translate(8px,-2px)}86%{transform:translate(-6px,2px)}88%{transform:translate(4px,0)}90%{opacity:0;transform:none}}
@keyframes g3{0%{opacity:0}85%{opacity:1;transform:translate(18px,0)}87%{transform:translate(-14px,0)}89%{opacity:0;transform:none}}
@keyframes gm{0%{transform:none}84%{transform:translate(2px,0)}86%{transform:translate(-2px,0)}88%{transform:none}}
"""
    defs = (win_defs + f'<g id="title">{rects}</g>'
            f'<clipPath id="slice"><rect x="0" y="{ty + 2.6 * p:.1f}" width="{WIDTH}" height="{1.8 * p:.1f}"/></clipPath>'
            + type_defs)
    body = (back + f'<g clip-path="url(#hdr)">{rain(rnd)}</g>' + beam("hdr") + bar
            + prompt(40, 82, 19, "./whoami.sh --verbose", "~/github") + hud + title
            + text(tx, role_y, "> ", size, CYAN, "700") + typed + info + status + crt(h, "hdr") + border)
    return svg(h, "codemikemike", "Animated terminal: CODEMIKEMIKE in a glitching pixel font, typing who I am: "
               "Hi, I'm Michael, system engineer in DevSecOps and cybersecurity, C, C++, C#, Python and Bash, "
               "OWASP member, CTF player at Team Jutlandia, a homelab with Proxmox, Debian and Kali Linux, "
               "AI-assisted engineering, 4th semester datamatiker at UCL.", css, defs, body)


def lemniscate(cx: float, cy: float, a: float, y_scale: float, n: int = 240) -> str:
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        d = 1 + math.sin(t) ** 2
        pts.append(f"{cx + a * math.cos(t) / d:.1f},{cy + y_scale * a * math.sin(t) * math.cos(t) / d:.1f}")
    return "M" + " L".join(pts) + " Z"


def build_whoami() -> str:
    h = 652
    rnd = random.Random(404)
    win_defs, back, bar, border = window(h, "codemikemike@kali: ~ — neofetch", "who")
    cx, cy, a = 272, 344, 196
    loop = lemniscate(cx, cy, a, 1.3)
    art = (f'<path d="{loop}" fill="none" stroke="#0f2a17" stroke-width="24" stroke-linejoin="round"/>'
           f'<path d="{loop}" fill="none" stroke="{GREEN}" stroke-width="5" stroke-linejoin="round" class="loop" '
           'filter="url(#soft)"/>'
           + motion(f'<circle r="7" fill="{CYAN}" filter="url(#soft)"><animateMotion dur="5.5s" '
                    f'repeatCount="indefinite" path="{loop}"/></circle>'
                    f'<circle r="6" fill="{MAGENTA}" filter="url(#soft)"><animateMotion dur="5.5s" begin="-2.75s" '
                    f'repeatCount="indefinite" path="{loop}"/></circle>'))
    for label, x in (("DEV", cx - 0.62 * a), ("OPS", cx + 0.62 * a)):
        art += (f'<text x="{x:.1f}" y="{cy + 11}" font-size="32" font-weight="800" fill="{GREEN}" '
                f'text-anchor="middle" filter="url(#soft)">{label}</text>')
    art += (f'<circle cx="{cx}" cy="{cy}" r="40" fill="{BG}" stroke="{CYAN}" stroke-opacity=".6" stroke-width="2"/>'
            + lock(cx, cy)
            + f'<rect x="{cx - 28}" y="{cy + 49}" width="56" height="24" rx="6" fill="{BG}" stroke="{CYAN}" '
              'stroke-opacity=".5"/>'
            f'<text x="{cx}" y="{cy + 66}" font-size="17" font-weight="800" fill="{CYAN}" text-anchor="middle">SEC</text>')
    # the twelve stages, one at a time, under the loop
    step = 1.1
    period = step * len(STAGES)
    stage_y = cy + 182
    art += (f'<text x="{cx}" y="{stage_y - 34}" font-size="15" fill="{DIM}" text-anchor="middle">'
            "one loop · twelve stages</text>"
            f'<rect x="{cx - 118}" y="{stage_y - 24}" width="236" height="38" rx="19" fill="#0f1a14" '
            f'stroke="{GREEN}" stroke-opacity=".55"/>'
            f'<circle cx="{cx - 96}" cy="{stage_y - 5}" r="5" fill="{GREEN}" class="pulse"/>')
    for i, stage in enumerate(STAGES):
        art += (f'<text x="{cx + 8}" y="{stage_y + 2}" font-size="20" font-weight="800" fill="{GREEN}" '
                f'text-anchor="middle" letter-spacing="2" class="st st{i}" '
                f'style="animation-delay:{i * step:.1f}s">{stage.upper()}</text>')
    x0, size = 536, 20
    head, cols = line(x0, 150, [("michael", GREEN, "700"), ("@", TEXT, None), ("codemikemike", GREEN, "700")], 22)
    info = [f'<g class="rise" style="animation-delay:.3s">{head}'
            f'{text(x0, 178, "─" * cols, 22, DIM)}</g>']
    facts = [("Role", "System Engineer"), ("Focus", "DevSecOps · Cybersecurity"),
             ("OS", "Datamatiker · UCL · 4th semester"), ("Host", "Hjørring, Denmark"),
             ("Languages", "C · C++ · C# · Python"), ("Shell", "Bash · PowerShell"),
             ("Stack", ".NET 10 · Blazor · Docker · Linux"),
             ("Pipeline", "GitHub Actions · CodeQL · Trivy · ZAP"),
             ("Observe", "Prometheus · Grafana · Loki"), ("Homelab", "Proxmox · Debian · Kali Linux"),
             ("AI", "agents · prompts · skills · guardrails"),
             ("Groups", "OWASP · Team Jutlandia · Dansk IT"),
             ("Uptime", "Engineer Regiment → terminal")]
    for i, (key, value) in enumerate(facts):
        y = 212 + i * 29
        fits(f"{key:<11}{value}", size, WIDTH - 36 - x0, "whoami fact")
        row, _ = line(x0, y, [(f"{key:<11}", GREEN, "700"), (value, TEXT, None)], size)
        info.append(f'<g class="rise" style="animation-delay:{0.5 + i * 0.12:.2f}s">{row}</g>')
    palette = ("#1d1f21", "#ff5c57", GREEN, "#f3f99d", "#57c7ff", "#ff6ac1", CYAN, "#c9d1d9",
               "#3b3f46", "#ff8a80", "#a7ff8f", "#fffbb0", "#9ad9ff", "#ffa3dc", "#9af4ff", "#ffffff")
    blocks_y = 212 + len(facts) * 29 - 4
    blocks = "".join(f'<rect x="{x0 + (i % 8) * 38}" y="{blocks_y + (i // 8) * 24}" width="34" height="18" rx="3" '
                     f'fill="{c}"/>' for i, c in enumerate(palette))
    info.append(f'<g class="rise" style="animation-delay:{0.6 + len(facts) * 0.12:.2f}s">{blocks}</g>')
    css = (".loop{stroke-dasharray:16 14;animation:loop 1.2s linear infinite}"
           "@keyframes loop{to{stroke-dashoffset:-30}}"
           f".st{{opacity:0;animation:st {period:.1f}s steps(1,end) infinite}}"
           f"@keyframes st{{0%{{opacity:1}}{100 / len(STAGES):.2f}%{{opacity:0}}}}"
           "@media (prefers-reduced-motion:reduce){.st0{opacity:1}}")
    body = (back + f'<g clip-path="url(#who)">{sparkles(rnd, 46, h)}</g>' + beam("who") + bar
            + prompt(40, 82, 19, "neofetch") + art + "".join(info) + crt(h, "who") + border)
    return svg(h, "whoami", "neofetch-style card: a DevSecOps loop with a lock in the middle that steps through "
               "Secure, Plan, Code, Build, Test, Release, Deploy, Operate, Monitor, Automate, Improve, Repeat; "
               "and facts: system engineer, DevSecOps and cybersecurity, datamatiker at UCL in the 4th semester, "
               "Hjørring, C, C++, C# and Python, Bash and PowerShell, .NET 10, Blazor, Docker and Linux, "
               "GitHub Actions, CodeQL, Trivy and ZAP, Prometheus, Grafana and Loki, a homelab with Proxmox, "
               "Debian and Kali Linux, AI agents with guardrails, OWASP, Team Jutlandia and Dansk IT.",
               css, win_defs, body)


def polar(cx: float, cy: float, r: float, deg: float) -> tuple[float, float]:
    """A point on a circle; 0 degrees is 12 o'clock and the angle grows clockwise."""
    rad = math.radians(deg - 90)
    return cx + r * math.cos(rad), cy + r * math.sin(rad)


def wedge(cx: float, cy: float, r: float, a0: float, a1: float) -> str:
    x0, y0 = polar(cx, cy, r, a0)
    x1, y1 = polar(cx, cy, r, a1)
    return f"M{cx},{cy} L{x0:.1f},{y0:.1f} A{r},{r} 0 0 1 {x1:.1f},{y1:.1f} Z"


# Defence in depth: the nine layers and what guards each of them
LAYERS = [
    ("CODE & DEPENDENCIES", "CodeQL · SonarQube · Dependabot · secret scanning · Scorecard"),
    ("BUILD & SUPPLY CHAIN", "Trivy gate · SBOM + provenance · SHA and digest pinning"),
    ("DEPLOY", "all checks green · OIDC, no stored secrets · smoke test + rollback"),
    ("NETWORK EDGE", "tunnel + access proxy · TLS 1.2/1.3 · admin over VPN only"),
    ("HOST", "nftables default drop · CIS Level 1 · unattended upgrades"),
    ("CONTAINERS", "cap_drop ALL · no-new-privileges · read-only · non-root"),
    ("APPLICATION", "only the API reaches the database · throttling · headers"),
    ("DATA", "AES-GCM encryption · least-privilege roles · encrypted backups"),
    ("DETECT & RESPOND", "alerts on sign-in and SSH failures · health checks · runbooks"),
]


def build_defence() -> str:
    h = 612
    rnd = random.Random(2026)
    win_defs, back, bar, border = window(h, "codemikemike@kali: ~/defence — radar", "def")
    cx, cy, r = 292, 356, 184
    n = len(LAYERS)
    span, period = 360 / n, 13.5
    step = period / n
    radar = [f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#07130c" stroke="{GREEN}" stroke-opacity=".6" '
             'stroke-width="2"/>']
    for share in (0.25, 0.5, 0.75):
        radar.append(f'<circle cx="{cx}" cy="{cy}" r="{r * share:.0f}" fill="none" stroke="{GREEN}" '
                     'stroke-opacity=".2"/>')
    for deg in range(0, 360, 10):
        x0, y0 = polar(cx, cy, r - (10 if deg % 30 == 0 else 5), deg)
        x1, y1 = polar(cx, cy, r, deg)
        radar.append(f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" stroke="{GREEN}" '
                     'stroke-opacity=".5"/>')
    sectors, labels, blips = [], [], []
    for i in range(n):
        a0, a1 = i * span, (i + 1) * span
        delay = f"animation-delay:{i * step:.2f}s"
        x1, y1 = polar(cx, cy, r, a0)
        radar.append(f'<line x1="{cx}" y1="{cy}" x2="{x1:.1f}" y2="{y1:.1f}" stroke="{GREEN}" stroke-opacity=".2"/>')
        sectors.append(f'<path d="{wedge(cx, cy, r, a0, a1)}" fill="{GREEN}" fill-opacity=".14" class="hl" '
                       f'style="{delay}"/>')
        lx, ly = polar(cx, cy, r + 23, a0 + span / 2)
        number = f'x="{lx:.1f}" y="{ly + 5.5:.1f}" font-size="16" font-weight="700" text-anchor="middle"'
        labels.append(f'<text {number} fill="{DIM}">{i + 1:02d}</text>'
                      f'<text {number} fill="{GREEN}" class="hl" style="{delay}">{i + 1:02d}</text>')
        for _ in range(rnd.randint(2, 3)):
            ang, rad = rnd.uniform(a0 + 6, a1 - 6), rnd.uniform(0.32, 0.9) * r
            bx, by = polar(cx, cy, rad, ang)
            blips.append(f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="{rnd.choice((3, 3.6, 4.4))}" '
                         f'fill="{rnd.choice((GREEN, GREEN, CYAN, MAGENTA))}" class="blip" filter="url(#soft)" '
                         f'style="animation-delay:{ang / 360 * period:.2f}s"/>')
    trail = "".join(f'<path d="{wedge(cx, cy, r, -40 + j * 5, -35 + j * 5)}" fill="{GREEN}" '
                    f'fill-opacity="{0.36 * ((j + 1) / 8) ** 1.7:.3f}"/>' for j in range(8))
    hand = (f'{trail}<line x1="{cx}" y1="{cy}" x2="{cx}" y2="{cy - r}" stroke="{HEAD}" stroke-width="2.5" '
            'filter="url(#soft)"/>')
    sweep = motion(f'<g>{hand}<animateTransform attributeName="transform" type="rotate" '
                   f'from="0 {cx} {cy}" to="360 {cx} {cy}" dur="{period}s" repeatCount="indefinite"/></g>', hand)
    hub = (f'<circle cx="{cx}" cy="{cy}" r="38" fill="{BG}" stroke="{CYAN}" stroke-opacity=".7" stroke-width="2"/>'
           + lock(cx, cy - 4))
    note = (f'<text x="{cx}" y="{cy + r + 50}" font-size="15" fill="{DIM}" text-anchor="middle">'
            "one sweep = one pass through all nine layers</text>")
    x0, y0, pitch = 548, 152, 50
    room = WIDTH - 36 - (x0 + 50)
    rows = []
    for i, (name, controls) in enumerate(LAYERS):
        y = y0 + i * pitch
        fits(name, 17, room, "defence layer")
        fits(controls, 14, room, "defence controls")
        rows.append(f'<g class="hl" style="animation-delay:{i * step:.2f}s">'
                    f'<rect x="{x0 - 14}" y="{y - 25}" width="{WIDTH - 26 - (x0 - 14)}" height="48" rx="8" '
                    f'fill="{GREEN}" fill-opacity=".1"/>'
                    f'<rect x="{x0 - 14}" y="{y - 25}" width="4" height="48" rx="2" fill="{GREEN}"/></g>'
                    f'<rect x="{x0}" y="{y - 19}" width="36" height="26" rx="6" fill="#0f2a17" stroke="{GREEN}" '
                    'stroke-opacity=".6"/>'
                    + text(x0 + 9, y, f"{i + 1:02d}", 15, GREEN, "700")
                    + text(x0 + 50, y - 2, name, 17, WHITE, "700")
                    + text(x0 + 50, y + 18, controls, 14, TEXT))
    css = (f".hl{{opacity:0;animation:hl {period}s linear infinite}}"
           "@keyframes hl{0%{opacity:0}1.2%{opacity:1}10%{opacity:1}13.5%{opacity:0}100%{opacity:0}}"
           f".blip{{opacity:.16;animation:blip {period}s linear infinite}}"
           "@keyframes blip{0%{opacity:1}28%{opacity:.16}100%{opacity:.16}}")
    body = (back + f'<g clip-path="url(#def)">{sparkles(rnd, 30, h)}</g>' + beam("def") + bar
            + prompt(40, 82, 19, "./radar --layers 9 --sweep", "~/defence") + corner_title("DEFENCE IN DEPTH")
            + "".join(radar) + "".join(sectors) + "".join(blips) + sweep + hub + "".join(labels) + note
            + "".join(rows) + crt(h, "def") + border)
    return svg(h, "Defence in depth", "A radar sweeping nine layers of defence in depth, one row lighting up per "
               "sector: " + "; ".join(f"{i + 1} {name.lower()}: {controls}" for i, (name, controls)
                                      in enumerate(LAYERS)) + ".", css, win_defs, body)


def node(x: float, y: float, w: float, h: float, title: str, subs: list[str], accent: str) -> str:
    """A box in the lab diagram: an accent bar, a title and one or two lines under it."""
    fits(title, 16, w - 34, "lab node title")
    out = (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{PANEL}" stroke="{accent}" '
           f'stroke-opacity=".8" stroke-width="1.5"/>'
           f'<rect x="{x}" y="{y + 14}" width="4" height="{h - 28}" rx="2" fill="{accent}"/>'
           + text(x + 18, y + 31, title, 16, WHITE, "700"))
    for i, sub in enumerate(subs):
        fits(sub, 14, w - 34, "lab node line")
        out += text(x + 18, y + 54 + i * 21, sub, 14, TEXT if i == 0 else DIM)
    return out


def packets(path: str, colour: str, dur: float, count: int, r: float = 4.5) -> str:
    """Dots that travel along a path, evenly spread."""
    return "".join(f'<circle r="{r}" fill="{colour}" filter="url(#soft)"><animateMotion dur="{dur}s" '
                   f'begin="{-i * dur / count:.2f}s" repeatCount="indefinite" path="{path}"/></circle>'
                   for i in range(count))


def arrow(x: float, y: float, heading: str, colour: str) -> str:
    """A small arrowhead whose tip is at (x, y)."""
    dx, dy = {"right": (-9, 5), "left": (9, 5), "down": (5, -9), "up": (5, 9)}[heading]
    if heading in ("right", "left"):
        pts = f"{x + dx},{y - dy} {x},{y} {x + dx},{y + dy}"
    else:
        pts = f"{x - dx},{y + dy} {x},{y} {x + dx},{y + dy}"
    return f'<polygon points="{pts}" fill="{colour}"/>'


def build_homelab() -> str:
    h = 606
    rnd = random.Random(8006)
    win_defs, back, bar, border = window(h, "codemikemike@kali: ~/homelab — topology", "lab")
    px, py, pw, ph = 540, 136, 620, 374          # the hypervisor
    col1, col2, row1, row2, nw, nh = 564, 862, 186, 362, 274, 122
    mid1, mid2 = col1 + nw / 2, col2 + nw / 2
    links = {
        "traffic": (f"M230,210 H{col1}", GREEN, 3.4, 3),
        "metrics": (f"M{mid1},{row1 + nh} V{row2}", CYAN, 1.5, 2),
        "attack": (f"M{mid2},{row1 + nh} V{row2}", MAGENTA, 1.2, 2),
        "backup": (f"M{col1},284 H516 V446 H490", BLUE, 4.2, 2),
        "admin": (f"M135,492 V548 H{mid1} V{py + ph}", AMBER, 5.2, 2),
    }
    wires = "".join(f'<path d="{d}" fill="none" stroke="{colour}" stroke-opacity=".2" stroke-width="6" '
                    f'stroke-linejoin="round"/><path d="{d}" fill="none" stroke="{colour}" stroke-width="2" '
                    f'stroke-linejoin="round" class="flow"/>' for d, colour, _, _ in links.values())
    dots = motion("".join(packets(d, colour, dur, count) for d, colour, dur, count in links.values()))
    hypervisor = (f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="16" fill="#0a1117" stroke="{CYAN}" '
                  'stroke-opacity=".6" stroke-width="1.5" stroke-dasharray="9 7"/>'
                  + line(col1, py + 32, [("PROXMOX VE", CYAN, "700"),
                                         ("  hypervisor · VMs and LXC containers", DIM, None)], 15)[0])
    nodes = (node(40, 164, 190, 92, "INTERNET", ["visitors", "bots and scanners"], GREEN)
             + node(290, 164, 200, 92, "EDGE", ["nftables firewall", "reverse proxy · TLS"], GREEN)
             + node(40, 400, 190, 92, "ADMIN LAPTOP", ["VPN first", "key-only SSH"], AMBER)
             + node(290, 400, 200, 92, "BACKUP TARGET", ["encrypted copies", "restores read back"], BLUE)
             + node(col1, row1, nw, nh, "VM · DEBIAN SERVER", ["Docker Compose · systemd"], GREEN)
             + node(col2, row1, nw, nh, "VM · KALI LINUX", ["attack box · CTF tooling", "Burp Suite · Wireshark"],
                    MAGENTA)
             + node(col1, row2, nw, nh, "LXC · MONITORING", ["Prometheus · Grafana · Loki",
                                                             "Alertmanager · dashboards"], CYAN)
             + node(col2, row2, nw, nh, "LAB · TARGETS", ["throwaway stacks to break", "then harden and re-test"],
                    MAGENTA))
    chips, x = [], col1 + 18.0
    for chip in ("nginx", "web", "api", "db"):
        w = len(chip) * cell(14) + 22
        chips.append(f'<rect x="{x:.1f}" y="{row1 + 70}" width="{w:.1f}" height="28" rx="14" fill="#0f1a14" '
                     f'stroke="{GREEN}" stroke-opacity=".55"/>' + text(x + 11, row1 + 89, chip, 14, GREEN))
        x += w + 10
    arrows = (arrow(288, 210, "right", GREEN) + arrow(col1 - 2, 210, "right", GREEN)
              + arrow(mid1, row2 - 2, "down", CYAN) + arrow(mid2, row2 - 2, "down", MAGENTA)
              + arrow(492, 446, "left", BLUE) + arrow(mid1, py + ph + 2, "up", AMBER))
    notes = (text(mid1 + 14, row1 + nh + 31, "metrics · logs", 14, CYAN)
             + text(mid2 + 14, row1 + nh + 31, "scan · exploit", 14, MAGENTA)
             + f'<text x="506" y="352" font-size="14" fill="{BLUE}" text-anchor="end">backups</text>'
             + text(150, 536, "administration: VPN + key-only SSH", 14, AMBER))
    legend, x = [], 40.0
    for colour, label in ((GREEN, "visitor traffic"), (CYAN, "metrics and logs"), (BLUE, "backups"),
                          (MAGENTA, "pentest on my own targets"), (AMBER, "admin access")):
        legend.append(f'<circle cx="{x + 6:.1f}" cy="577" r="5.5" fill="{colour}" filter="url(#soft)"/>'
                      + text(x + 20, 582, label, 14, DIM))
        x += 20 + len(label) * cell(14) + 36
    if x > WIDTH - 20:
        raise SystemExit(f"homelab legend is too wide: {x:.0f}")
    body = (back + f'<g clip-path="url(#lab)">{sparkles(rnd, 34, h)}</g>' + beam("lab") + bar
            + prompt(40, 82, 19, "./topology --live", "~/homelab") + corner_title("HOMELAB")
            + hypervisor + wires + dots + nodes + "".join(chips) + arrows + notes + "".join(legend)
            + crt(h, "lab") + border)
    return svg(h, "Homelab", "My homelab as a live diagram: visitor traffic goes through an edge with an nftables "
               "firewall and a reverse proxy to a Debian server VM with Docker Compose on Proxmox VE; an LXC "
               "container with Prometheus, Grafana and Loki takes the metrics and logs; a Kali Linux VM attacks "
               "throwaway lab targets; encrypted backups go to a backup target; administration is over VPN with "
               "key-only SSH.", "", win_defs, body)


# name, relation, what it is, where it lives, accent colour
GROUPS = [
    ("OWASP", "MEMBER", "application security", "owasp.org", GREEN),
    ("TEAM JUTLANDIA", "CTF PLAYER", "capture-the-flag team", "jutlandia.club", MAGENTA),
    ("DANSK IT", "MEMBER", "the Danish IT society", "dit.dk", CYAN),
    ("CODING PIRATES VRÅ", "CO-FOUNDER", "coding club for kids", "codingpirates.dk", AMBER),
]


def build_community() -> str:
    h = 320
    rnd = random.Random(31337)
    win_defs, back, bar, border = window(h, "codemikemike@kali: ~ — groups", "grp")
    cw_, ch_, gap, cy0 = 262, 142, 22, 140
    x_start = (WIDTH - (len(GROUPS) * cw_ + (len(GROUPS) - 1) * gap)) / 2
    cards = []
    for i, (name, relation, what, site, accent) in enumerate(GROUPS):
        x = x_start + i * (cw_ + gap)
        size = min(22.0, (cw_ - 36) / (len(name) * GRID))
        fits(what, 14, cw_ - 36, "community card")
        chip = (f'<rect x="18" y="18" width="36" height="27" rx="6" fill="none" stroke="{accent}" stroke-width="1.6"/>'
                f'<path d="M18,31.5 h11 M43,31.5 h11 M29,18 v27 M43,18 v27 M29,26 h14 M29,37 h14" fill="none" '
                f'stroke="{accent}" stroke-width="1.2" stroke-opacity=".8"/>')
        cards.append(
            f'<g transform="translate({x:.1f},{cy0})">'
            f'<rect width="{cw_}" height="{ch_}" rx="14" fill="{PANEL}" stroke="{accent}" stroke-opacity=".85" '
            'stroke-width="1.5"/>'
            f'<g clip-path="url(#card)"><rect x="-60" y="-40" width="46" height="{ch_ + 80}" fill="#fff" '
            f'fill-opacity=".11" class="sh" style="animation-delay:{i * 0.7:.1f}s"/></g>'
            + chip
            + f'<text x="{cw_ - 18}" y="37" font-size="14" font-weight="700" fill="{accent}" text-anchor="end" '
              f'letter-spacing="1">{relation}</text>'
            + text(18, 84, name, round(size, 1), WHITE, "700")
            + text(18, 108, what, 14, TEXT)
            + text(18, 129, site, 14, DIM)
            + "</g>")
    defs = win_defs + f'<clipPath id="card"><rect width="{cw_}" height="{ch_}" rx="14"/></clipPath>'
    css = (".sh{animation:sh 6s ease-in-out infinite}"
           "@keyframes sh{0%,50%{transform:translateX(-80px) skewX(-20deg)}"
           "100%{transform:translateX(420px) skewX(-20deg)}}")
    body = (back + f'<g clip-path="url(#grp)">{sparkles(rnd, 26, h)}</g>' + beam("grp") + bar
            + prompt(40, 82, 19, "groups") + corner_title("COMMUNITY") + "".join(cards) + crt(h, "grp") + border)
    return svg(h, "Community", "Four membership cards: OWASP, member; Team Jutlandia, CTF player; Dansk IT, "
               "member; Coding Pirates Vrå, co-founder.", css, defs, body)


def build_nfhotel() -> str:
    h = 400
    win_defs, back, bar, border = window(h, "nf-hotel — ci/cd pipeline", "nfh")
    p = 10
    rects, tw = pixels("NF HOTEL", p)
    name = f'<g transform="translate(48,72)" fill="{GREEN}" filter="url(#glow)">{rects}</g>'
    pill_x = 48 + tw + 40
    live_text = "LIVE · nfhotel.devmatiker.com"
    pill_w = 52 + len(live_text) * cell(17)
    live = (f'<rect x="{pill_x:.1f}" y="87" width="{pill_w:.1f}" height="40" rx="20" fill="#0f1a14" '
            f'stroke="{GREEN}" stroke-opacity=".7"/>'
            f'<circle cx="{pill_x + 22:.1f}" cy="107" r="7" fill="{GREEN}" class="pulse" filter="url(#soft)"/>'
            + text(pill_x + 38, 113, live_text, 17, GREEN, "700"))
    tagline, _ = line(48, 184, [("Hotel management platform", WHITE, "700"), (" · 5-person team · my role: ", DIM, None),
                                ("Cyber Security & DevOps", GREEN, "700")], 19)
    stages = [("BUILD", ".NET 10 · Blazor"), ("TEST", "xUnit · Playwright"), ("SCAN", "CodeQL · Trivy · ZAP"),
              ("RELEASE", "GHCR · SBOM"), ("DEPLOY", "approved · rollback"), ("MONITOR", "Prometheus · Grafana")]
    bw, bh, gap, by = 164, 56, 22, 218
    total = len(stages) * bw + (len(stages) - 1) * gap
    x_start = (WIDTH - total) / 2
    period, first, step, reset = 7.0, 0.5, 0.7, 6.2
    boxes, css = [], []
    for i, (stage, tool) in enumerate(stages):
        x = x_start + i * (bw + gap)
        on = (first + i * step) / period * 100
        css.append(f".s{i}{{animation:s{i} {period}s linear infinite}}"
                   f"@keyframes s{i}{{0%,{on:.1f}%{{opacity:0}}{on + 2:.1f}%,{reset / period * 100:.1f}%"
                   f"{{opacity:1}}{reset / period * 100 + 3:.1f}%,100%{{opacity:0}}}}")
        boxes.append(f'<rect x="{x:.1f}" y="{by}" width="{bw}" height="{bh}" rx="10" fill="#0d1a13" '
                     'stroke="#1f5f2f" stroke-width="1.5"/>'
                     f'<g class="s{i}"><rect x="{x:.1f}" y="{by}" width="{bw}" height="{bh}" rx="10" '
                     f'fill="{GREEN}" fill-opacity=".1" stroke="{GREEN}" stroke-width="2" filter="url(#soft)"/>'
                     f'<text x="{x + bw - 14:.1f}" y="{by + 20}" font-size="15" fill="{GREEN}" '
                     'text-anchor="end">✓</text></g>'
                     f'<text x="{x + bw / 2:.1f}" y="{by + 35}" font-size="17" font-weight="800" fill="{WHITE}" '
                     f'text-anchor="middle" letter-spacing="1.5">{stage}</text>'
                     f'<text x="{x + bw / 2:.1f}" y="{by + bh + 27}" font-size="14" fill="{DIM}" '
                     f'text-anchor="middle">{escape(tool)}</text>')
    rail_y = by + bh
    centre_first = x_start + bw / 2
    centre_last = x_start + (len(stages) - 1) * (bw + gap) + bw / 2
    x_end = x_start + total
    key_times = ";".join(f"{t / period:.4f}" for t in (0, first, first + 5 * step, first + 5 * step + 0.6,
                                                       reset, reset + 0.01, period))
    values = ";".join(f"{v:.1f}" for v in (x_start, centre_first, centre_last, x_end, x_end, x_start, x_start))
    anim = f'dur="{period}s" repeatCount="indefinite" keyTimes="{key_times}" values="{values}"'

    def lit(grow: str = "", move: str = "") -> str:
        """The lit part of the rail and the dot at its end; without children it is the finished run."""
        return (f'<line x1="{x_start:.1f}" y1="{rail_y}" x2="{x_end:.1f}" y2="{rail_y}" stroke="{GREEN}" '
                f'stroke-width="3">{grow}</line>'
                f'<circle cx="{x_end:.1f}" cy="{rail_y}" r="6" fill="{CYAN}" filter="url(#soft)">{move}</circle>')

    rail = (f'<line x1="{x_start:.1f}" y1="{rail_y}" x2="{x_end:.1f}" y2="{rail_y}" stroke="#1f5f2f" stroke-width="2"/>'
            + motion(lit(f'<animate attributeName="x2" {anim}/>', f'<animate attributeName="cx" {anim}/>'), lit()))
    chips, x = [], 48.0
    for chip in ("Blazor", ".NET 10", "PostgreSQL", "Flutter", "Python · FastAPI", "Ollama", "Docker", "nginx",
                 "GitHub Actions"):
        w = len(chip) * cell(15) + 28
        chips.append(f'<rect x="{x:.1f}" y="338" width="{w:.1f}" height="32" rx="16" fill="#0f141a" stroke="#263241"/>'
                     + text(x + 14, 359, chip, 15, TEXT))
        x += w + 12
    if x > WIDTH - 40:
        raise SystemExit(f"nfhotel chips are too wide: {x:.0f}")
    body = (back + beam("nfh") + bar + name + live + tagline + "".join(boxes) + rail + "".join(chips)
            + crt(h, "nfh") + border)
    return svg(h, "NF Hotel", "NF Hotel, live: a hotel management platform built by a five-person team, my role "
               "Cyber Security and DevOps. Pipeline: build, test, scan, release, deploy, monitor.",
               "".join(css), win_defs, body)


def build_footer() -> str:
    h = 276
    rnd = random.Random(7)
    win_defs, back, bar, border = window(h, "codemikemike@kali: ~ — logout", "ftr")
    size = 19

    def command(y: float, cmd: str) -> str:
        return line(40, y, [("└─", GREEN, None), ("$", BLUE, "700"), (" " + cmd, TEXT, None)], size)[0]

    motto_size, step = 16, 0.55
    period = step * len(STAGES) + 1.6
    fits(" · ".join(STAGES), motto_size, WIDTH - 80, "footer motto")
    motto, x = [], 40.0
    for i, stage in enumerate(STAGES):
        motto.append(text(x, 115, stage, motto_size, TEXT)
                     + f'<g class="mo" style="animation-delay:{i * step:.2f}s" filter="url(#soft)">'
                     + text(x, 115, stage, motto_size, GREEN, "700") + "</g>")
        x += len(stage) * cell(motto_size)
        if i < len(STAGES) - 1:
            motto.append(text(x, 115, " · ", motto_size, DIM))
            x += 3 * cell(motto_size)
    rows = [command(86, "cat ~/.motto"), "".join(motto), command(153, "fortune"),
            line(40, 183, [("“First, solve the problem. Then, write the code.”", WHITE, None),
                           (" — John Johnson", DIM, None)], size)[0],
            command(221, "exit")]
    last, cols = line(40, 251, [("logout · connection to github.com closed. happy hacking", DIM, None)], size)
    rows.append(last + f'<rect x="{40 + (cols + 1) * cell(size):.1f}" y="{251 - size * 0.8:.1f}" '
                f'width="{cell(size) * 0.85:.1f}" height="{size}" fill="{GREEN}" class="blink"/>')
    shown = "".join(f'<g class="rise" style="animation-delay:{0.2 + i * 0.4:.2f}s">{r}</g>' for i, r in enumerate(rows))
    rects, tw = pixels("EOF", 9)
    eof = (f'<g transform="translate({WIDTH - 48 - tw:.1f},166)" fill="{GREEN}" filter="url(#glow)" '
           f'class="pulse">{rects}</g>')
    css = (f".mo{{opacity:0;animation:mo {period:.2f}s linear infinite}}"
           f"@keyframes mo{{0%{{opacity:0}}1.5%{{opacity:1}}{step / period * 100 + 3:.1f}%{{opacity:1}}"
           f"{step / period * 100 + 9:.1f}%{{opacity:0}}100%{{opacity:0}}}}")
    body = (back + f'<g clip-path="url(#ftr)">{sparkles(rnd, 22, h)}</g>' + beam("ftr") + bar + shown + eof
            + crt(h, "ftr") + border)
    return svg(h, "logout", "$ cat ~/.motto: Secure, Plan, Code, Build, Test, Release, Deploy, Operate, Monitor, "
               "Automate, Improve, Repeat. $ fortune: First, solve the problem. Then, write the code. "
               "(John Johnson). $ exit. Connection closed, happy hacking.", css, win_defs, body)


def build_divider() -> str:
    h = 20
    defs = (f'<linearGradient id="line" x1="0" x2="1"><stop offset="0" stop-color="{GREEN}" stop-opacity="0"/>'
            f'<stop offset=".5" stop-color="{GREEN}" stop-opacity=".6"/>'
            f'<stop offset="1" stop-color="{CYAN}" stop-opacity="0"/></linearGradient>'
            f'<linearGradient id="spark" x1="0" x2="1"><stop offset="0" stop-color="{HEAD}" stop-opacity="0"/>'
            f'<stop offset=".7" stop-color="{HEAD}" stop-opacity=".95"/>'
            f'<stop offset="1" stop-color="{HEAD}" stop-opacity="0"/></linearGradient>')
    css = ".run{animation:run 4.5s linear infinite}@keyframes run{from{transform:translateX(0)}to{transform:translateX(1400px)}}"
    body = (f'<rect y="9" width="{WIDTH}" height="2" fill="url(#line)"/>'
            '<rect x="-200" y="8" width="200" height="4" rx="2" fill="url(#spark)" class="run"/>'
            f'<path d="M600,3 l7,7 -7,7 -7,-7 z" fill="{BG}" stroke="{GREEN}" stroke-width="1.5"/>')
    return svg(h, "divider", "A thin neon line.", css, defs, body)


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    for name, build in (("header", build_header), ("whoami", build_whoami), ("defence", build_defence),
                        ("homelab", build_homelab), ("nfhotel", build_nfhotel), ("community", build_community),
                        ("footer", build_footer), ("divider", build_divider)):
        markup = build()
        check_motion(name, markup)
        out = ASSETS / f"{name}.svg"
        out.write_text(markup, encoding="utf-8", newline="\n")
        print(f"{out.relative_to(ASSETS.parent)}  {out.stat().st_size / 1024:.1f} KiB")


if __name__ == "__main__":
    main()
