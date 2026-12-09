"""The interactive page: one HTML file holding a tagged SVG and the small script in page.html.

The script moves and zooms the picture through its viewBox and reads every name and line it shows from the tags
Diagram.render(tagged=True) writes, so the page needs no other data. The Rust version fills the same template.
"""
from __future__ import annotations

import os
from xml.sax.saxutils import escape

from .describe import states
from .svg import attr_text

TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "page.html")


def template() -> str:
    with open(TEMPLATE, encoding="utf-8", newline="") as fh:
        return fh.read()


def filters(diagram) -> str:
    """One button per state the boxes show, after "All"; none when the boxes show fewer than two states."""
    t = diagram.theme
    used = {k for p in diagram.placed for k in states(t, p.block)}
    keys = [k for k in t.statuses if k in used]
    if len(keys) < 2:
        return ""
    buttons = ['<button type="button" data-filter="" aria-pressed="true">All</button>']
    buttons += [f'<button type="button" data-filter="{attr_text(k)}" aria-pressed="false">'
                f'{escape(t.statuses[k].label)}</button>' for k in keys]
    return "".join(buttons)


def page(diagram, svg: str) -> str:
    """Fill the template with the diagram's title, its state buttons and the tagged SVG."""
    return (template().replace("<!--od:title-->", escape(diagram.title))
            .replace("<!--od:filters-->", filters(diagram), 1)
            .replace("<!--od:svg-->", svg.rstrip("\n"), 1))
