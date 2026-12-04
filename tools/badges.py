#!/usr/bin/env python3
"""Print the <img> tag of one README badge, in the dark style of this profile.

    python tools/badges.py "Kali Linux" kalilinux
    python tools/badges.py "John the Ripper" hash
    python tools/badges.py OWASP owasp --message member
    python tools/badges.py --icons

The badges are shields.io static badges. The logo is a Simple Icons slug
(https://simpleicons.org), or the name of one of the small icons below for a
tool that Simple Icons does not carry. Such an icon travels inside the badge
URL as a base64 SVG, so the README needs no extra file for it.
"""
from __future__ import annotations

import argparse
import base64
from html import escape
from urllib.parse import quote

NEON, DARK = "39FF14", "0D1117"
STROKE = f'fill="none" stroke="#{NEON}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"'
FILL = f'fill="#{NEON}"'

# The body of a 24 x 24 SVG per icon name.
ICONS = {
    "linkedin": (f'<rect x="2" y="2" width="20" height="20" rx="4" {STROKE}/><g {FILL}>'
                 '<rect x="6.3" y="10" width="2.6" height="7.5"/><circle cx="7.6" cy="7" r="1.6"/>'
                 '<path d="M11.2 10h2.5v1.1c.5-.8 1.5-1.3 2.7-1.3 2.1 0 3 1.3 3 3.6v4.1h-2.6v-3.7c0-1.1-.4-1.8-1.3-1.8'
                 '-1 0-1.7.7-1.7 1.9v3.6h-2.6z"/></g>'),
    "window": (f'<g {STROKE}><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18"/></g>'
               f'<circle cx="6.5" cy="6.5" r="1" {FILL}/><circle cx="9.5" cy="6.5" r="1" {FILL}/>'),
    "db": (f'<g {STROKE}><ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/>'
           '<path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/></g>'),
    "code": f'<path d="M8 6l-6 6 6 6M16 6l6 6-6 6M14 3l-4 18" {STROKE}/>',
    "prompt": f'<path d="M4 6l6 6-6 6M12 19h8" {STROKE}/>',
    "check": f'<g {STROKE}><circle cx="12" cy="12" r="9"/><path d="M8 12.5l3 3 5-6"/></g>',
    "play": (f'<rect x="3" y="4" width="18" height="16" rx="2" {STROKE}/>'
             f'<path d="M10 8.5l6 3.5-6 3.5z" {FILL}/>'),
    "unit": (f'<rect x="2.5" y="6" width="19" height="12" rx="2" {STROKE}/>'
             f'<circle cx="8.5" cy="12" r="2.2" {FILL}/><path d="M13 9l4.5 3-4.5 3z" {FILL}/>'),
    "shield": (f'<g {STROKE}><path d="M12 3l8 3v6c0 4.5-3.2 8-8 9-4.8-1-8-4.5-8-9V6z"/>'
               '<path d="M9 12l2.5 2.5L15.5 10"/></g>'),
    "bricks": (f'<g {STROKE}><rect x="3" y="5" width="18" height="14" rx="1"/>'
               '<path d="M3 9.7h18M3 14.3h18M9 5v4.7M15 9.7v4.6M9 14.3V19"/></g>'),
    "bell": f'<g {STROKE}><path d="M6 16v-5a6 6 0 0 1 12 0v5l2 2H4z"/><path d="M10 20a2 2 0 0 0 4 0"/></g>',
    "lines": f'<path d="M4 6h16M4 10h10M4 14h16M4 18h8" {STROKE}/>',
    "hash": f'<path d="M9 3L7 21M17 3l-2 18M4 8h17M3 16h17" {STROKE}/>',
    "chip": (f'<g {STROKE}><rect x="7" y="7" width="10" height="10" rx="2"/>'
             '<path d="M10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4"/></g>'),
    "spark": f'<path d="M12 3l2.2 6.8L21 12l-6.8 2.2L12 21l-2.2-6.8L3 12l6.8-2.2z" {STROKE}/>',
    "doc": f'<g {STROKE}><path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4M10 12h6M10 16h6"/></g>',
    "link": (f'<g {STROKE}><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/>'
             '<path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/></g>'),
    "gate": f'<g {STROKE}><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 12.5l3 3 5-6"/></g>',
    "flag": f'<path d="M5 21V4M5 4h12l-2.5 4 2.5 4H5" {STROKE}/>',
    "people": (f'<g {STROKE}><circle cx="9" cy="8" r="3"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/>'
               '<circle cx="17" cy="9" r="2.5"/><path d="M16.5 14.2c2.6.5 4.5 2.8 4.5 5.8"/></g>'),
}


def logo_param(logo: str) -> str:
    """The logo part of a badge URL: an icon of ICONS inline, or a Simple Icons slug."""
    if logo in ICONS:
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{ICONS[logo]}</svg>'
        data = "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")
        return "&logo=" + quote(data, safe="")
    return f"&logo={quote(logo, safe='')}&logoColor={NEON}"


def shield_text(text: str) -> str:
    """A text as shields.io wants it in the path: - and _ doubled, a space as _."""
    return quote(text.replace("-", "--").replace("_", "__").replace(" ", "_"), safe="")


def attr(value: str) -> str:
    """A text as it stands inside a double-quoted HTML attribute, where & < > and " have to be escaped."""
    return escape(value, quote=False).replace('"', "&quot;")


def badge(label: str, logo: str | None = None, message: str | None = None) -> str:
    """The <img> of one badge: a dark label, or a dark label with a neon message."""
    if message is None:
        url = f"https://img.shields.io/badge/{shield_text(label)}-{DARK}?style=for-the-badge"
        alt = label
    else:
        url = (f"https://img.shields.io/badge/{shield_text(label)}-{shield_text(message)}-{NEON}"
               f"?style=for-the-badge&labelColor={DARK}")
        alt = f"{label}: {message}"
    if logo:
        url += logo_param(logo)
    # The URL holds only percent-encoded text; the alt text can hold a quote, which would end the attribute.
    return f'<img src="{url}" alt="{attr(alt)}">'


def linked(href: str, img: str) -> str:
    """A badge that is a link; img is the markup from badge() and goes in as it is."""
    return f'<a href="{attr(href)}">{img}</a>'


def main() -> None:
    parser = argparse.ArgumentParser(description="Print the <img> tag of one README badge.")
    parser.add_argument("label", nargs="?", help="the text on the badge")
    parser.add_argument("logo", nargs="?", help="a Simple Icons slug, or an icon name from --icons")
    parser.add_argument("--message", help="a second, neon part of the badge (for example: member)")
    parser.add_argument("--href", help="make the badge a link to this address")
    parser.add_argument("--icons", action="store_true", help="list the built-in icon names")
    args = parser.parse_args()
    if args.icons:
        print("\n".join(sorted(ICONS)))
        return
    if not args.label:
        parser.error("give the label of the badge")
    img = badge(args.label, args.logo, args.message)
    print(linked(args.href, img) if args.href else img)


if __name__ == "__main__":
    main()
