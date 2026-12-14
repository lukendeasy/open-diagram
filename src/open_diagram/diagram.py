"""The diagram: place blocks, join them with lines, group them, then build with checks.

Every build runs the layout checks and lists every problem it finds in plain words, such as
"'Fulfilment' and 'Returns' are only 9 px apart (minimum 16)" or "line 'Website' -> 'Reports' crosses 'Checkout'".
The SVG and PNG are still written, so whoever is fixing the layout (a person or an AI agent) can look at them.
"""
from __future__ import annotations

import itertools
import math
import os
from collections import defaultdict
from dataclasses import dataclass, field, replace
from typing import Dict, List, Optional, Sequence, Tuple, Union

from . import render as _render
from .blocks import Block, BlockLike, Note, Panel, _panel_frame, as_block
from .fonts import cap_height, fmt, text_width
from .describe import _name, details, states
from .svg import Canvas, attr_text
from .theme import Theme

SIDES = {"left": (-1.0, 0.0), "right": (1.0, 0.0), "top": (0.0, -1.0), "bottom": (0.0, 1.0)}
ARROW = 7.0
STUB = 16.0
CORNER = 10.0
TRACK = 12.0
ROUTINGS = ("curved", "orthogonal", "avoid")
Point = Tuple[float, float]


class LayoutError(Exception):
    """Raised by Diagram.save() when the layout checks find problems. `problems` lists them."""

    def __init__(self, problems: Sequence[str], files: Sequence[str] = ()):
        self.problems = list(problems)
        msg = f"{len(self.problems)} layout problem(s):\n" + "\n".join(f"  - {p}" for p in self.problems)
        if files:
            msg += "\nThe drawing was still written, so you can look at it: " + ", ".join(files)
        super().__init__(msg)


class Placed:
    """A block at a position. Returned by every placing method; pass it to link(), group(), right_of() and below()."""

    def __init__(self, name: str, block: Block, x: float, y: float, w: float, h: float):
        self.name, self.block, self.x, self.y, self.w, self.h = name, block, x, y, w, h

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2

    def rect(self) -> Tuple[float, float, float, float]:
        return self.x, self.y, self.w, self.h

    def __repr__(self) -> str:
        return f"Placed({self.name!r}, x={self.x:.0f}, y={self.y:.0f}, w={self.w:.0f}, h={self.h:.0f})"


@dataclass
class Link:
    a: Placed
    b: Placed
    kind: str
    label: Optional[str]
    start: str
    end: str
    via_x: Optional[float]
    via_y: Optional[float]
    cross_ok: bool
    offsets: List[float] = field(default_factory=lambda: [0.0, 0.0])
    d: str = ""
    tip: Point = (0.0, 0.0)
    direction: Point = (0.0, 0.0)
    samples: List[Point] = field(default_factory=list)
    label_spots: List[Point] = field(default_factory=list)
    label_at: Point = (0.0, 0.0)
    want_start: str = ""
    want_end: str = ""
    start_pt: Point = (0.0, 0.0)
    dash: Optional[str] = None
    routing: Optional[str] = None
    points: List[Point] = field(default_factory=list)
    track: Optional[Tuple[int, float, float]] = None


@dataclass
class Group:
    label: str
    members: List[Placed]
    sub: Optional[str]
    pad: float
    rect: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    border: str = "dashed"
    fill: Optional[str] = None
    stroke: Optional[str] = None
    children: List[Group] = field(default_factory=list)
    enclosure: bool = False
    style: str = "outline"
    tone: str = "default"


@dataclass
class Report:
    svg: str
    width: float
    height: float
    min_text: Optional[float]
    problems: List[str]
    files: List[str] = field(default_factory=list)


class Diagram:
    """A whole picture: a header (title, tag, subtitle, key, note) above blocks, lines and groups.

    Positions are in pixels. Place blocks anywhere; the canvas grows to fit them, and the header is added above.
    routing: 'curved' (the default) or 'orthogonal', which draws every line as straight runs that meet at right
    angles. 'avoid' tries a clear lane around intervening blocks. link(routing=...) sets it for one line.
    """

    def __init__(self, title: str, subtitle: Optional[str] = None, tag: Optional[str] = None,
                 note: Optional[Note] = None, theme: Optional[Theme] = None, legend: bool = True,
                 steps: Sequence[Tuple[int, str]] = (), steps_label: str = "Steps", routing: str = "curved"):
        if routing not in ROUTINGS:
            raise ValueError(f"unknown routing {routing!r}; use curved, orthogonal or avoid")
        self.routing = routing
        self.title, self.subtitle, self.tag, self.note = title, subtitle, tag, note
        self.theme = theme or Theme()
        self.legend = legend
        self.steps = list(steps)
        self.steps_label = steps_label
        self.placed: List[Placed] = []
        self._rows: Dict[Placed, int] = {}
        self.links: List[Link] = []
        self.groups: List[Group] = []
        self._early: List[str] = []

    # ---------------------------------------------------------------------------------------------- placing

    def add(self, block: BlockLike, x: float = 0, y: float = 0, width: Optional[float] = None,
            name: Optional[str] = None) -> Placed:
        """Place a block with its top-left corner at (x, y). `width` stretches it; it never shrinks it."""
        block = as_block(block)
        w, h = block.measure(self.theme)
        label = name or getattr(block, "name", None) or getattr(block, "title", None) or f"block {len(self.placed) + 1}"
        if any(p.name == label for p in self.placed):
            label = f"{label} ({sum(1 for p in self.placed if p.name.startswith(label)) + 1})"
        if width is not None:
            if width + 0.5 < w:
                self._early.append(f"'{label}' needs {w:.0f} px wide but was given {width:.0f}; using {w:.0f}")
            w = max(w, width)
        placed = Placed(label, block, x, y, w, h)
        self.placed.append(placed)
        return placed

    def right_of(self, ref: Placed, block: BlockLike, gap: Optional[float] = None, align: str = "top",
                 width: Optional[float] = None, name: Optional[str] = None) -> Placed:
        """Place a block to the right of another. align: 'top', 'center' or 'bottom'."""
        block = as_block(block)
        w, h = block.measure(self.theme)
        gap = self.theme.col_gap if gap is None else gap
        y = {"top": ref.y, "center": ref.cy - h / 2, "bottom": ref.bottom - h}[align]
        return self.add(block, ref.right + gap, y, width, name)

    def below(self, ref: Placed, block: BlockLike, gap: Optional[float] = None, align: str = "left",
              width: Optional[float] = None, name: Optional[str] = None) -> Placed:
        """Place a block under another. align: 'left', 'center' or 'right'."""
        block = as_block(block)
        w, h = block.measure(self.theme)
        w = max(w, width or 0)
        gap = self.theme.row_gap if gap is None else gap
        x = {"left": ref.x, "center": ref.cx - w / 2, "right": ref.right - w}[align]
        return self.add(block, x, ref.bottom + gap, width, name)

    def stack(self, blocks: Sequence[BlockLike], x: float = 0, y: float = 0, gap: Optional[float] = None,
              same_width: bool = True) -> List[Placed]:
        """Place blocks in one column, top to bottom. With same_width, all take the widest block's width."""
        return self.columns([blocks], x, y, row_gap=gap, same_width=same_width)[0]

    def columns(self, cols: Sequence[Sequence[BlockLike]], x: float = 0, y: float = 0, gap: Optional[float] = None,
                row_gap: Optional[float] = None, valign: str = "center",
                same_width: bool = True) -> List[List[Placed]]:
        """Place columns of blocks left to right. valign: 'top', 'center' or 'bottom' against the tallest column."""
        t = self.theme
        gap = t.col_gap if gap is None else gap
        row_gap = t.row_gap if row_gap is None else row_gap
        blocks = [[as_block(b) for b in col] for col in cols]
        measured = [[(b, b.measure(t)) for b in col] for col in blocks]
        widths = [max(s[0] for _, s in col) for col in measured]
        heights = [sum(s[1] for _, s in col) + row_gap * (len(col) - 1) for col in measured]
        tallest = max(heights)
        out, cx = [], x
        for i, col in enumerate(measured):
            cy = y + {"top": 0, "center": (tallest - heights[i]) / 2, "bottom": tallest - heights[i]}[valign]
            placed = []
            for block, (w, h) in col:
                px = cx if same_width else cx + (widths[i] - w) / 2
                placed.append(self.add(block, px, cy, widths[i] if same_width else None))
                cy += h + row_gap
            out.append(placed)
            cx += widths[i] + gap
        return out

    def rows(self, rows: Sequence[Sequence[BlockLike]], x: float = 0, y: float = 0, gap: Optional[float] = None,
             col_gap: Optional[float] = None, valign: str = "center") -> List[List[Placed]]:
        """Place centered rows from top to bottom. gap separates rows, col_gap separates neighbors in a row.
        valign aligns blocks within each row. Links between rows use the top and bottom sides by default."""
        if not rows or any(not row for row in rows):
            raise ValueError("rows() needs at least one row and at least one block per row")
        if valign not in ("top", "center", "bottom"):
            raise ValueError("valign: use 'top', 'center' or 'bottom'")
        t = self.theme
        gap = t.col_gap if gap is None else gap
        col_gap = t.col_gap if col_gap is None else col_gap
        # Rows with the same number of blocks share column edges. A single hub stays centered.
        columns: Dict[int, List[float]] = {}
        measured = []
        for row in rows:
            widths = columns.setdefault(len(row), [0.0] * len(row))
            items = []
            for i, block in enumerate(map(as_block, row)):
                w, h = block.measure(t)
                widths[i] = max(widths[i], w)
                items.append((block, h))
            measured.append(items)
        spans = {n: sum(widths) + col_gap * (n - 1) for n, widths in columns.items()}
        widest = max(spans.values())
        out = []
        for row in measured:
            height = max(h for _, h in row)
            cx = x + (widest - spans[len(row)]) / 2
            placed = []
            row_id = len(self.placed)
            for (block, h), w in zip(row, columns[len(row)]):
                dy = {"top": 0, "center": (height - h) / 2, "bottom": height - h}[valign]
                item = self.add(block, cx, y + dy, width=w)
                self._rows[item] = row_id
                placed.append(item)
                cx += w + col_gap
            out.append(placed)
            y += height + gap
        return out

    def _default_sides(self, a: Placed, b: Placed) -> Tuple[str, str]:
        if a in self._rows and b in self._rows:
            if self._rows[a] == self._rows[b]:
                return ("right", "left") if a.cx <= b.cx else ("left", "right")
            return ("bottom", "top") if a.cy <= b.cy else ("top", "bottom")
        return "right", "left"

    def ring(self, blocks: Sequence[BlockLike], x: float = 0, y: float = 0, gap: Optional[float] = None,
             start_angle: float = -90.0, center: Sequence[BlockLike] = ()) -> Tuple[List[Placed], List[Placed]]:
        """Place blocks evenly around a ring, clockwise from start_angle in degrees (-90 is the top), with optional
        blocks stacked in the middle. The ring grows until every block keeps `gap` from every other.
        Returns (ring blocks, centre blocks). Join neighbours with link(a, b, start="auto", end="auto")."""
        t = self.theme
        gap = t.col_gap if gap is None else gap
        around = [as_block(b) for b in blocks]
        if len(around) < 2:
            raise ValueError("ring() needs at least two blocks")
        sizes = [b.measure(t) for b in around]
        middle = [as_block(b) for b in center]
        mid_sizes = [b.measure(t) for b in middle]
        mid_w = max((s[0] for s in mid_sizes), default=0.0)
        mid_h = sum(s[1] for s in mid_sizes) + t.row_gap * max(0, len(mid_sizes) - 1)
        n = len(around)
        angles = [math.radians(start_angle + 360.0 * i / n) for i in range(n)]
        stretch = min(1.8, max(1.0, (sum(s[0] for s in sizes) / n) / (sum(s[1] for s in sizes) / n)))

        def rects(r):
            return [(r * stretch * math.cos(a) - w / 2, r * math.sin(a) - h / 2, w, h)
                    for a, (w, h) in zip(angles, sizes)]

        mid_rect = (-mid_w / 2, -mid_h / 2, mid_w, mid_h) if middle else None
        r = 40.0
        while True:
            rs = rects(r)
            ok = all(_separation(rs[i], rs[j]) >= gap for i in range(n) for j in range(i + 1, n))
            if ok and mid_rect:
                ok = all(_separation(box, mid_rect) >= gap for box in rs)
            if ok:
                break
            r += 6.0
        everything = rs + ([mid_rect] if mid_rect else [])
        minx = min(b[0] for b in everything)
        miny = min(b[1] for b in everything)
        placed = [self.add(b, x + box[0] - minx, y + box[1] - miny) for b, box in zip(around, rs)]
        middle_placed = []
        if middle:
            cy = y + mid_rect[1] - miny
            for b, (w, h) in zip(middle, mid_sizes):
                middle_placed.append(self.add(b, x + mid_rect[0] - minx, cy, width=mid_w))
                cy += h + t.row_gap
        return placed, middle_placed

    def group(self, label: str, members: Sequence[Placed], sub: Optional[str] = None,
              pad: Optional[float] = None) -> Group:
        """Draw a shaded, dashed area with a label around some placed blocks."""
        g = Group(label, list(members), sub, self.theme.pad + 8 if pad is None else pad)
        self.groups.append(g)
        return g

    def enclosure(self, label: str, members: Sequence[Union[Placed, Group]], sub: Optional[str] = None,
                  pad: float = 24, border: str = "dashed", fill: Optional[str] = None,
                  stroke: Optional[str] = None, style: str = "outline", tone: str = "default") -> Group:
        """A cloud/account/network boundary around resources or previously created enclosures.

        border is solid, dashed or dotted, independently of resource or deployment state.
        Nested bounds include each child's full boundary and heading.
        style='panel' uses the original panel's sloped lid and a filled header in the chosen theme tone.
        """
        if border not in ("solid", "dashed", "dotted"):
            raise ValueError(f"enclosure {label!r}: border must be solid, dashed or dotted")
        if not isinstance(pad, (int, float)) or not math.isfinite(pad) or pad < 0:
            raise ValueError(f"enclosure {label!r}: pad must be a non-negative finite number")
        if style not in ("outline", "panel"):
            raise ValueError(f"enclosure {label!r}: style must be outline or panel")
        self.theme.tone(tone)
        nodes, children = [], []
        for member in members:
            if isinstance(member, Placed) and any(member is p for p in self.placed):
                found = [member]
            elif isinstance(member, Group) and any(member is g for g in self.groups):
                children.append(member)
                found = member.members
            else:
                raise ValueError(f"enclosure {label!r}: members must belong to this diagram")
            for node in found:
                if node not in nodes:
                    nodes.append(node)
        if not nodes:
            raise ValueError(f"enclosure {label!r}: needs at least one resource")
        g = Group(label, nodes, sub, pad, border=border, fill=fill, stroke=stroke,
                  children=children, enclosure=True, style=style, tone=tone)
        self.groups.append(g)
        return g

    def link(self, a: Placed, b: Placed, kind: str = "flow", label: Optional[str] = None, start: str = "default",
             end: str = "default", via_x: Optional[float] = None, via_y: Optional[float] = None,
             cross_ok: bool = False, dash: Optional[str] = None, routing: Optional[str] = None) -> Link:
        """Join two placed blocks with an arrow from a to b.

        kind: 'flow' (solid: data moves today) or 'planned' (dotted: a connection still to build).
        dash: optionally 'solid', 'dashed' or 'dotted', independently of kind. For control links, give the theme
            a separate kind such as 'control' and use dash='dashed'.
        start, end: the side of each block the line leaves and enters ('left', 'right', 'top', 'bottom'), or 'auto'
            for the side that faces the other block. The default is right to left, or bottom to top for a link
            to a lower row placed by rows().
        via_x / via_y: route the line with right angles through that x or y, for example a lane above everything.
        cross_ok: allow the line to pass behind other blocks without reporting it.
        routing: 'curved', 'orthogonal' or 'avoid' (right angles around blocks) for this line; None uses the
            diagram's routing. A line with via_x or via_y always has right angles.
        """
        for p in (a, b):
            if not isinstance(p, Placed):
                raise TypeError("link() takes the Placed values returned by add(), right_of(), below() or columns()")
        default_start, default_end = self._default_sides(a, b)
        if start == "default":
            start = default_start
        if end == "default":
            end = default_end
        for side in (start, end):
            if side not in SIDES and side != "auto":
                raise ValueError(f"unknown side {side!r}; use left, right, top, bottom or auto")
        if kind not in self.theme.link_labels:
            raise ValueError(f"unknown line kind {kind!r}; use one of {', '.join(self.theme.link_labels)}")
        if dash not in (None, "solid", "dashed", "dotted"):
            raise ValueError("link dash must be solid, dashed, dotted or None")
        if via_x is not None and via_y is not None:
            raise ValueError("give via_x or via_y, not both")
        if routing is not None and routing not in ROUTINGS:
            raise ValueError(f"unknown routing {routing!r}; use curved, orthogonal or avoid")
        line = Link(a, b, kind, label, start, end, via_x, via_y, cross_ok,
                    want_start=start, want_end=end, dash=dash, routing=routing)
        self.links.append(line)
        return line

    # --------------------------------------------------------------------------------------------- routing

    def _route(self) -> None:
        t = self.theme
        for line in self.links:
            if line.want_start:
                line.start = _facing(line.a, line.b) if line.want_start == "auto" else line.want_start
                line.end = _facing(line.b, line.a) if line.want_end == "auto" else line.want_end
        ends: Dict[Tuple[int, str], List[Tuple[Link, int]]] = defaultdict(list)
        alone: Dict[Tuple[int, int], bool] = {}
        for line in self.links:
            ends[(id(line.a), line.start)].append((line, 0))
            ends[(id(line.b), line.end)].append((line, 1))
        for (_, side), items in ends.items():
            first, which = items[0]
            owner = first.a if which == 0 else first.b

            def heading(item):
                line, e = item
                other = line.b if e == 0 else line.a
                if side in ("left", "right"):
                    at = line.via_y if line.via_y is not None else other.cy
                    center, distance = owner.cy, abs(other.cx - owner.cx)
                else:
                    at = line.via_x if line.via_x is not None else other.cx
                    center, distance = owner.cx, abs(other.cy - owner.cy)
                # Aim the longer of two aligned links toward the outside of the fan.
                if self._avoids(line):
                    return at, -distance if at <= center else distance
                return at, 0.0

            items.sort(key=heading)
            lo, hi = owner.block.ports(side, owner.w, owner.h, t)
            n = len(items)
            step = min((hi - lo) / n, 14.0) if n > 1 else 0.0
            mid = (lo + hi) / 2
            for i, (line, e) in enumerate(items):
                line.offsets[e] = mid + (i - (n - 1) / 2) * step
                alone[(id(line), e)] = n == 1
        for line in self.links:
            if self._square(line):
                self._straighten(line, alone[(id(line), 0)], alone[(id(line), 1)])
        for line in self.links:
            self._shape(line)
        self._spread()
        for line in self.links:
            if self._avoids(line):
                self._avoid_blocks(line)
        self._place_labels()

    def _square(self, line: Link) -> bool:
        """True for a line drawn with right angles that the diagram routes itself (no via_x or via_y)."""
        return line.via_x is None and line.via_y is None and (line.routing or self.routing) in ("orthogonal", "avoid")

    def _avoids(self, line: Link) -> bool:
        return line.via_x is None and line.via_y is None and (line.routing or self.routing) == "avoid"

    def _avoid_blocks(self, line: Link) -> None:
        """Try lanes along measured edges after track spreading, before choosing label positions."""
        obstacles = [p.rect() for p in self.placed if p is not line.a and p is not line.b]
        obstacles.extend(self._group_title_box(g) for g in self.groups)
        if not _blocked(line.points, obstacles):
            return

        p0, p3 = line.points[0], line.points[-1]
        a = _outside(line.a, p0, line.start, STUB)
        b = _outside(line.b, line.tip, line.end, STUB)
        if _blocked([p0, a], obstacles):
            a = _shorten(a, line.start)
        if _blocked([b, p3], obstacles):
            b = _shorten(b, line.end)
        if _blocked([p0, a], obstacles) or _blocked([b, p3], obstacles):
            return  # The chosen port itself is obstructed. Keep the original path and its diagnostics.
        boxes = obstacles + [line.a.rect(), line.b.rect()]
        others = [other.points for other in self.links if other is not line and other.points]
        best = None
        for middle in _lanes(a, b, boxes):
            if _blocked(middle, boxes):
                continue
            pts = _simplify([p0, *middle, p3])
            if _reverses(pts):
                continue
            cost = (sum(_crossings(pts, path) for path in others),
                    sum(math.dist(u, v) for u, v in zip(pts, pts[1:])))
            if best is None or cost < best[0]:
                best = cost, pts
        if best is not None:
            self._set_points(line, best[1])

    def _straighten(self, line: Link, free_a: bool, free_b: bool) -> None:
        """When two blocks face each other and share a stretch of their facing sides, move the line's ends level so
        it runs straight. Only an end that no other line uses on that side moves."""
        if not (free_a or free_b):
            return
        d0, d3 = SIDES[line.start], SIDES[line.end]
        if d0 != (-d3[0], -d3[1]):
            return
        a, b, t = line.a, line.b, self.theme
        k = 0 if d0[0] else 1
        if (_edge(b, line.end) - _edge(a, line.start)) * d0[k] <= 0:
            return
        base_a, base_b = (a.y, b.y) if k == 0 else (a.x, b.x)
        at_a, at_b = base_a + line.offsets[0], base_b + line.offsets[1]
        lo_a, hi_a = a.block.ports(line.start, a.w, a.h, t) if free_a else (line.offsets[0], line.offsets[0])
        lo_b, hi_b = b.block.ports(line.end, b.w, b.h, t) if free_b else (line.offsets[1], line.offsets[1])
        lo, hi = max(base_a + lo_a, base_b + lo_b), min(base_a + hi_a, base_b + hi_b)
        if lo > hi:
            return
        level = min(max((at_a + at_b) / 2, lo), hi)
        line.offsets[0], line.offsets[1] = level - base_a, level - base_b

    def _spread(self) -> None:
        """Right-angle lines whose middle runs fall in the same gap would draw on top of each other. Give each its
        own track, a few pixels apart, in the order that makes the fewest crossings."""
        for k in (0, 1):
            runs = sorted((l for l in self.links if l.track is not None and l.track[0] == k),
                          key=lambda l: l.points[1][k])
            clusters: List[List[Link]] = []
            for line in runs:
                if clusters and line.points[1][k] - clusters[-1][-1].points[1][k] < TRACK:
                    clusters[-1].append(line)
                else:
                    clusters.append([line])
            for cluster in clusters:
                j = 1 - k
                spans = sorted(cluster, key=lambda l: min(l.points[1][j], l.points[2][j]))
                parts: List[List[Link]] = []
                reach = -math.inf
                for line in spans:
                    lo, hi = sorted((line.points[1][j], line.points[2][j]))
                    if parts and lo < reach + 2:
                        parts[-1].append(line)
                        reach = max(reach, hi)
                    else:
                        parts.append([line])
                        reach = hi
                for part in parts:
                    if len(part) > 1:
                        self._tracks(part, k)

    def _tracks(self, part: List[Link], k: int) -> None:
        n = len(part)
        lo = max(l.track[1] for l in part)
        hi = min(l.track[2] for l in part)
        centre = sum(l.points[1][k] for l in part) / n
        if lo > hi:
            lo = hi = centre
        step = max(min(TRACK, (hi - lo) / (n - 1)), 4.0)
        half = step * (n - 1) / 2
        centre = min(max(centre, lo + half), hi - half) if hi - lo >= 2 * half else (lo + hi) / 2
        travel = SIDES[part[0].start][k] or 1.0
        spots = sorted((centre + (i - (n - 1) / 2) * step for i in range(n)), key=lambda v: v * travel)
        j = 1 - k

        def order_key(line):
            rising = (line.points[2][j] - line.points[1][j]) < 0
            return (0, line.points[0][j]) if rising else (1, -line.points[0][j])

        first = sorted(part, key=order_key)
        orders = itertools.permutations(first) if n <= 6 else [tuple(first)]
        best, best_cost = None, math.inf
        for order in orders:
            paths = [_with_track(line.points, k, spot) for line, spot in zip(order, spots)]
            cost = sum(_crossings(paths[i], paths[m]) for i in range(n) for m in range(i + 1, n))
            if cost < best_cost:
                best, best_cost = list(zip(order, paths)), cost
        for line, pts in best:
            self._set_points(line, _simplify(pts), line.track)

    def _place_labels(self) -> None:
        """Slide each line label along its line to the first spot clear of blocks, group titles, other lines and
        labels already placed. If no spot is clear, the label stays in the middle and the checks report it."""
        titles = [self._group_title_box(g) for g in self.groups]
        taken: List[Tuple[float, float, float, float]] = []
        for line in self.links:
            if not line.label:
                continue
            others = [s for other in self.links if other is not line for s in other.samples]

            def clear(spot):
                x, y, w, h = self._label_box(line, spot)
                if any(_separation((x, y, w, h), p.rect()) < 0 for p in self.placed):
                    return False
                if any(_separation((x, y, w, h), b) < 0 for b in titles + taken):
                    return False
                return not any(x - 2 < sx < x + w + 2 and y - 2 < sy < y + h + 2 for sx, sy in others)

            line.label_at = next((s for s in line.label_spots if clear(s)), line.label_spots[0])
            taken.append(self._label_box(line))

    def _shape(self, line: Link) -> None:
        p0 = _anchor(line.a, line.start, line.offsets[0], self.theme)
        tip = _anchor(line.b, line.end, line.offsets[1], self.theme)
        line.start_pt = p0
        d3 = SIDES[line.end]
        p3 = (tip[0] + d3[0] * ARROW, tip[1] + d3[1] * ARROW)
        line.tip, line.direction = tip, (-d3[0], -d3[1])
        line.track = None
        if self._square(line):
            pts, track = _elbow(line, p0, p3)
            self._set_points(line, pts, track)
            return
        if line.via_x is None and line.via_y is None:
            line.points = []
            along = abs(p3[0] - p0[0]) if line.start in ("left", "right") else abs(p3[1] - p0[1])
            k = max(28.0, along * 0.5)
            c1 = _outside(line.a, p0, line.start, k)
            c2 = _outside(line.b, p3, line.end, k)
            line.d = f"M{_p(p0)}C{_p(c1)} {_p(c2)} {_p(p3)}"
            line.samples = [_bezier(p0, c1, c2, p3, i / 80) for i in range(81)]
            line.label_spots = [_bezier(p0, c1, c2, p3, s) for s in (0.5, 0.42, 0.58, 0.34, 0.66, 0.26, 0.74)]
            line.label_at = line.label_spots[0]
            return
        s0 = _outside(line.a, p0, line.start, STUB)
        s3 = _outside(line.b, p3, line.end, STUB)
        if line.via_y is not None:
            middle = [(s0[0], line.via_y), (s3[0], line.via_y)]
        else:
            middle = [(line.via_x, s0[1]), (line.via_x, s3[1])]
        self._set_points(line, _simplify([p0, s0] + middle + [s3, p3]))

    def _set_points(self, line: Link, pts: List[Point], track: Optional[Tuple[int, float, float]] = None) -> None:
        """Draw a line through right-angle corners, and list the spots its label may take, longest runs first."""
        line.points, line.track = pts, track
        line.d = _rounded(pts, CORNER)
        line.samples = _sample(pts, 5.0)
        order = sorted(range(len(pts) - 1), key=lambda i: -math.dist(pts[i], pts[i + 1]))
        line.label_spots = []
        for i in order[:2]:
            a, b = pts[i], pts[i + 1]
            for f in (0.5, 0.35, 0.65, 0.2, 0.8):
                line.label_spots.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
        line.label_at = line.label_spots[0]

    def _group_title_box(self, g: Group) -> Tuple[float, float, float, float]:
        t = self.theme
        x, y, w, _ = g.rect
        if g.style == "panel":
            return x, y, w, t.lid + (t.header_h_sub if g.sub else t.header_h)
        tw = text_width(g.label, 12.5, "semibold")
        if g.sub:
            tw = max(tw, text_width(g.sub, t.small))
        return x + 10, y + 7, tw + 8, t.line_h * (2 if g.sub else 1) + 8

    def _label_box(self, line: Link, at: Optional[Point] = None) -> Tuple[float, float, float, float]:
        x, y = at or line.label_at
        w = text_width(line.label or "", self.theme.small, "medium") + 14
        return x - w / 2, y - 9, w, 18

    # ---------------------------------------------------------------------------------------------- checks

    def _check(self) -> List[str]:
        t = self.theme
        problems = list(self._early)
        for i, a in enumerate(self.placed):
            for b in self.placed[i + 1:]:
                gap = _separation(a.rect(), b.rect())
                if gap < 0:
                    problems.append(f"'{a.name}' and '{b.name}' overlap; move one (right_of() and below() keep a gap)")
                elif gap < t.min_gap:
                    problems.append(f"'{a.name}' and '{b.name}' are only {gap:.0f} px apart (minimum {t.min_gap:.0f})")
        for g in self.groups:
            for p in self.placed:
                if p not in g.members and _separation(g.rect, p.rect()) < 0:
                    problems.append(f"group '{g.label}' overlaps '{p.name}', which is not in it; "
                                    f"add it to the group or move it")
        for i, g in enumerate(self.groups):
            for h in self.groups[i + 1:]:
                if _separation(g.rect, h.rect) < 0 and not (_contains(g.rect, h.rect) or _contains(h.rect, g.rect)):
                    problems.append(f"groups '{g.label}' and '{h.label}' overlap")
        for line in self.links:
            name = f"line '{line.a.name}' -> '{line.b.name}'"
            if line.via_x is None and line.via_y is None:
                d0, d3 = SIDES[line.start], SIDES[line.end]
                vx, vy = line.tip[0] - line.start_pt[0], line.tip[1] - line.start_pt[1]
                fix = "use start='auto' and end='auto', other sides, or a lane (via_x/via_y)"
                if d0[0] * vx + d0[1] * vy < 1:
                    problems.append(f"{name} leaves '{line.a.name}' from its {line.start} side, facing away from "
                                    f"'{line.b.name}'; {fix}")
                elif d3[0] * -vx + d3[1] * -vy < 1:
                    problems.append(f"{name} enters '{line.b.name}' from its {line.end} side, facing away from "
                                    f"'{line.a.name}'; {fix}")
            if not line.cross_ok:
                for p in self.placed:
                    if p is line.a or p is line.b:
                        continue
                    x, y, w, h = p.rect()
                    if any(x + 2 < sx < x + w - 2 and y + 2 < sy < y + h - 2 for sx, sy in line.samples):
                        problems.append(f"{name} crosses '{p.name}'; route it with via_x/via_y, move a block, "
                                        f"or pass cross_ok=True")
            if line.label:
                box = self._label_box(line)
                for p in self.placed:
                    if _separation(box, p.rect()) < 0:
                        problems.append(f"the label '{line.label}' on {name} sits on '{p.name}'")
                for g in self.groups:
                    if _separation(box, self._group_title_box(g)) < 0:
                        problems.append(f"the label '{line.label}' on {name} sits on the title of group "
                                        f"'{g.label}'; move the label's line, or the group")
        return problems

    # ------------------------------------------------------------------------------------------------ build

    def render(self, tagged: bool = False) -> Tuple[str, Report]:
        """Build the SVG and run every check. Returns the SVG text and a Report; never raises for layout problems.

        tagged: wrap each block, line and group in a named <g> for the interactive page (see render_html()).
        """
        own = self.theme
        self.theme = self._drawing_theme()
        try:
            return self._render(tagged)
        finally:
            self.theme = own

    def render_html(self) -> str:
        """The diagram as one self-contained web page: drag to move, scroll or pinch to zoom, and point at or click
        a box or a line to light up what it connects to. The page needs no other files and no network."""
        from .page import page
        svg, _ = self.render(tagged=True)
        return page(self, svg)

    def save_html(self, path: str) -> str:
        """Write path.html (see render_html()), print where it went, and return its path."""
        base = path[:-5] if path.lower().endswith(".html") else (
            path[:-4] if path.lower().endswith((".svg", ".png")) else path)
        os.makedirs(os.path.dirname(os.path.abspath(base)), exist_ok=True)
        with open(base + ".html", "w", encoding="utf-8", newline="\n") as fh:
            fh.write(self.render_html())
        print(f"wrote {base}.html")
        return base + ".html"

    def _drawing_theme(self) -> Theme:
        """Yellow should mean one thing. When a panel uses the accent (yellow) header, step numbers switch to the
        dark tone so readers do not take a yellow circle for a yellow header's meaning."""
        t = self.theme
        accent = t.tones.get("accent")
        uses_accent = accent is not None and any(
            isinstance(p.block, Panel) and t.tone(p.block.tone) == accent for p in self.placed)
        uses_accent = uses_accent or (accent is not None and any(
            g.style == "panel" and t.tone(g.tone) == accent for g in self.groups))
        has_steps = bool(self.steps) or any(getattr(p.block, "step", None) is not None for p in self.placed)
        if uses_accent and has_steps and t.badge_fill is not None and t.badge_fill != t.tones.get("dark"):
            return replace(t, badge_fill=t.tones.get("dark", "#2B3036"), badge_text=t.header_text_on_dark)
        return t

    def _render(self, tagged: bool = False) -> Tuple[str, Report]:
        t = self.theme
        if not self.placed:
            raise ValueError("the diagram has no blocks; add some with add(), right_of(), below() or columns()")
        for g in self.groups:
            bounds = [p.rect() for p in g.members] + [child.rect for child in g.children]
            x0 = min(b[0] for b in bounds) - g.pad
            head_h = (t.lid + (t.header_h_sub if g.sub else t.header_h) if g.style == "panel"
                      else t.line_h * (2 if g.sub else 1) + 6)
            y0 = min(b[1] for b in bounds) - g.pad - head_h
            x1 = max(b[0] + b[2] for b in bounds) + g.pad
            y1 = max(b[1] + b[3] for b in bounds) + g.pad
            if g.style == "panel":
                title_w, _ = Panel(g.label, sub=g.sub, tone=g.tone).measure(t)
                x1 = max(x1, x0 + title_w)
            elif g.enclosure:
                title_w = max(text_width(g.label, 12.5, "semibold"), text_width(g.sub or "", t.small))
                x1 = max(x1, x0 + title_w + 28)
            g.rect = (x0, y0, x1 - x0, y1 - y0)
        self._route()
        problems = self._check()

        boxes = [p.rect() for p in self.placed] + [g.rect for g in self.groups]
        boxes += [self._label_box(l) for l in self.links if l.label]
        pts = [s for l in self.links for s in l.samples]
        minx = min([b[0] for b in boxes] + [p[0] for p in pts])
        miny = min([b[1] for b in boxes] + [p[1] for p in pts])
        maxx = max([b[0] + b[2] for b in boxes] + [p[0] for p in pts])
        maxy = max([b[1] + b[3] for b in boxes] + [p[1] for p in pts])

        m = t.margin
        head = self._header_plan(maxx - minx)
        width = head["width"]
        top = m + head["height"] + 32
        height = top + (maxy - miny) + m
        c = Canvas(math.ceil(width), math.ceil(height), tagged)
        self._draw_header(c, head)
        dx = m - minx + (width - 2 * m - (maxx - minx)) / 2 if head["centre"] else m - minx
        dy = top - miny
        c.open_group(dx, dy)
        # Parent fills must precede children. Keep the old group order for existing pictures.
        draw_groups = (sorted(self.groups, key=lambda g: g.rect[2] * g.rect[3], reverse=True)
                       if any(g.enclosure for g in self.groups) else self.groups)
        for g in draw_groups:
            c.tag('class="od-group"')
            x, y, w, h = g.rect
            if g.style == "panel":
                _panel_frame(c, x, y, w, h, t, t.tone(g.tone),
                             g.fill if g.fill is not None else t.panel_fill,
                             g.stroke if g.stroke is not None else t.panel_stroke,
                             dash=None if g.border == "solid" else g.border)
            else:
                c.rect(x, y, w, h, g.fill if g.fill is not None else t.group_fill,
                       g.stroke if g.stroke is not None else t.group_stroke, 1.1, t.radius + 4,
                       None if g.border == "solid" else g.border)
            c.untag()
        number = {id(p): i for i, p in enumerate(self.placed, 1)}
        for i, line in enumerate(self.links, 1):
            if tagged:
                detail = t.link_labels.get(line.kind, line.kind)
                c.tag(f'class="od-link" id="od-l{i}" data-from="od-b{number[id(line.a)]}" '
                      f'data-to="od-b{number[id(line.b)]}" data-detail="{attr_text(detail)}"')
            dotted = line.kind == "planned"
            dash = _link_dash(line)
            c.path(line.d, stroke=t.line, width=1.6 if dotted else 1.3, dash=dash)
            c.path(_arrowhead(line.tip, line.direction), fill=t.line)
            c.untag()
        for g in self.groups:
            # Titles go above the lines, on a backing, so a line passing through reads as passing behind.
            c.tag('class="od-group"')
            x, y, w, h = g.rect
            if g.style == "panel":
                tone = t.tone(g.tone)
                title_color, sub_color = t.header_colors(tone)
                y += t.lid
                hh = t.header_h_sub if g.sub else t.header_h
                c.rect(x, y, w, hh, tone)
                c.text_centered(g.label, x + t.pad + text_width(g.label, t.panel_title, "semibold") / 2,
                                y + (18 if g.sub else hh / 2), t.panel_title, "semibold", title_color)
                if g.sub:
                    c.text(g.sub, x + t.pad, y + 36 + cap_height(t.panel_sub) / 2,
                           t.panel_sub, "regular", sub_color)
                c.untag()
                continue
            bx, by, bw, bh = self._group_title_box(g)
            backing = t.paper if g.fill == "none" else (g.fill if g.fill is not None else t.group_fill)
            c.rect(bx, by, bw, bh, backing, None, radius=3)
            c.text(g.label, x + 14, y + 12 + cap_height(12.5, "semibold"), 12.5, "semibold", t.ink)
            if g.sub:
                c.text(g.sub, x + 14, y + 12 + t.line_h + cap_height(t.small), t.small, "regular", t.muted)
            c.untag()
        report = problems.append
        for i, p in enumerate(self.placed, 1):
            if tagged:
                box = " ".join(fmt(v) for v in (p.x + dx, p.y + dy, p.w, p.h))
                c.tag(f'class="od-block" id="od-b{i}" data-box="{box}" data-states="{" ".join(states(t, p.block))}" '
                      f'tabindex="0" role="button" aria-label="{attr_text(_name(p))}" '
                      f'data-detail="{attr_text(chr(10).join(details(t, p)))}"')
            p.block.draw(c, p.x, p.y, p.w, p.h, t, report)
            c.untag()
        for i, line in enumerate(self.links, 1):
            if line.label:
                c.tag(f'class="od-label" data-link="od-l{i}"')
                x, y, w, h = self._label_box(line)
                c.rect(x, y, w, h, t.paper, t.line, 0.8, h / 2)
                c.text_centered(line.label, x + w / 2, y + h / 2, t.small, "medium", t.ink)
                c.untag()
        c.close_group()
        if c.min_text is not None and c.min_text < t.min_text:
            problems.append(f"smallest text is {c.min_text:g} px; the theme's minimum is {t.min_text:g} px")
        svg = c.svg(self.title, t.paper, desc=self.describe())
        return svg, Report(svg, c.width, c.height, c.min_text, problems)

    def describe(self) -> str:
        """Plain-text description: blocks left to right, their tiles and states, groups, lines and the key.
        It is also written into the SVG as <desc>, for screen readers."""
        from .describe import describe
        return describe(self)

    def set_statuses(self, statuses: Dict[str, str]) -> None:
        """Set states by name, for example from a file the team updates: {"Fraud checks": "live"}.

        Names match panel titles, panel names and tile labels. "live" clears a state back to the default look.
        Raises ValueError naming any unknown state or any name that matches nothing.
        """
        bad = sorted({s for s in statuses.values() if s not in self.theme.statuses})
        if bad:
            raise ValueError(f"unknown state(s) {', '.join(map(repr, bad))}; this theme has: "
                             f"{', '.join(self.theme.statuses)}")
        found = set()

        def apply(block, *names):
            for n in names:
                if n is not None and n in statuses:
                    block.status = None if statuses[n] == "live" else statuses[n]
                    found.add(n)

        def visit(block):
            body = getattr(block, "body", None)
            items = getattr(block, "items", None)
            if body is not None:
                apply(block, getattr(block, "title", None), getattr(block, "name", None))
                for b in body:
                    visit(b)
            elif items is not None:
                for b in items:
                    visit(b)
            elif hasattr(block, "label") and hasattr(block, "status"):
                apply(block, block.label, getattr(block, "name", None))

        for p in self.placed:
            visit(p.block)
        missing = [n for n in statuses if n not in found]
        if missing:
            raise ValueError(f"no panel or tile is named {', '.join(map(repr, missing))}")

    def save(self, path: str, png: bool = True, scale: float = 2.0, strict: bool = True) -> Report:
        """Write path.svg (and path.png at `scale`), print a one-line summary, then raise LayoutError if the checks
        found problems and strict is True. The files are written either way."""
        base = path[:-4] if path.lower().endswith((".svg", ".png")) else path
        folder = os.path.dirname(os.path.abspath(base))
        os.makedirs(folder, exist_ok=True)
        svg, report = self.render()
        with open(base + ".svg", "w", encoding="utf-8", newline="\n") as fh:   # the same bytes on every system
            fh.write(svg)
        report.files.append(base + ".svg")
        if png:
            error = _render.png_error(base + ".svg", base + ".png", report.width, report.height, scale)
            if error is None:
                report.files.append(base + ".png")
            else:
                print(f"PNG skipped: {error}")
        print(f"wrote {', '.join(report.files)}: {report.width:g} x {report.height:g} px; "
              f"smallest text {report.min_text:g} px; {len(report.problems)} layout problem(s)")
        if report.problems and strict:
            raise LayoutError(report.problems, report.files)
        return report

    # ----------------------------------------------------------------------------------------------- header

    def _legend_items(self) -> List[Tuple[str, str, str]]:
        t = self.theme
        used = set().union(*(p.block.statuses() for p in self.placed))
        if "" in used and "live" in t.statuses:
            used.add("live")
        items = [("status", key, t.statuses[key].label) for key in t.statuses if key in used]
        for kind, label in t.link_labels.items():
            styles = list(dict.fromkeys(_link_dash(line) for line in self.links if line.kind == kind))
            for dash in styles:
                default = "dotted" if kind == "planned" else None
                style = dash or "solid"
                item_kind = "line" if dash == default else "line-" + style
                text = label if len(styles) == 1 else f"{label} ({style})"
                items.append((item_kind, kind, text))
        return items

    def _item_w(self, item) -> float:
        return (30 if item[0] == "status" else 34) + text_width(item[2], self.theme.legend) + 22

    def _header_plan(self, content_w: float) -> dict:
        t = self.theme
        m = t.margin
        tag_w = text_width(self.tag, 13, "bold") + 24 if self.tag else 0
        title_w = tag_w + (12 if tag_w else 0) + text_width(self.title, t.title, "bold")
        sub_w = text_width(self.subtitle, t.subtitle) if self.subtitle else 0
        note_w, note_h = self.note.measure(t) if self.note else (0, 0)
        min_w = 2 * m + max(title_w, sub_w) + (48 + note_w if self.note else 0)
        # A single stack can be much narrower than the usual 640 px canvas.
        if self._rows and self.legend:
            key_w = max((self._item_w(item) for item in self._legend_items()), default=0)
            if self.steps:
                steps_w = text_width(self.steps_label + ":", t.legend, "semibold") + 12
                steps_w += sum(42 + text_width(label, t.legend) for _, label in self.steps)
                key_w = max(key_w, steps_w)
            min_w = max(min_w, 2 * m + key_w + (48 + note_w if self.note else 0))
        width = max(content_w + 2 * m, min_w, 0 if self._rows else 640)
        room = width - 2 * m - (note_w + 40 if self.note else 0)
        rows: List[List[Tuple[str, str, str]]] = []
        if self.legend:
            row: List[Tuple[str, str, str]] = []
            used = 0.0
            for item in self._legend_items():
                w = self._item_w(item)
                if row and used + w > room:
                    rows.append(row)
                    row, used = [], 0.0
                row.append(item)
                used += w
            if row:
                rows.append(row)
        steps = bool(self.steps) and self.legend
        h = 34 + (24 if self.subtitle else 0) + (14 if rows or steps else 0) + 24 * len(rows) + (24 if steps else 0)
        return {"width": width, "height": max(h, note_h), "rows": rows, "steps": steps, "tag_w": tag_w,
                "note_w": note_w, "centre": content_w + 2 * m < width}

    def _draw_header(self, c: Canvas, plan: dict) -> None:
        t = self.theme
        m = t.margin
        x, cy = m, m + 15
        if self.tag:
            w = plan["tag_w"]
            c.rect(x, cy - 14, w, 28, t.paper, t.tag_color, 1.4, 14)
            c.text_centered(self.tag, x + w / 2, cy, 13, "bold", t.tag_color)
            x += w + 12
        c.text(self.title, x, cy + cap_height(t.title, "bold") / 2, t.title, "bold", t.ink)
        y = m + 34
        if self.subtitle:
            c.text(self.subtitle, m, y + 10 + cap_height(t.subtitle) / 2, t.subtitle, "regular", t.muted)
            y += 24
        if plan["rows"] or plan["steps"]:
            y += 14
        for row in plan["rows"]:
            lx, ly = m, y + 10
            for kind, key, label in row:
                if kind == "status":
                    st = t.statuses[key]
                    c.rect(lx, ly - 7, 22, 14, st.fill, st.stroke, 1.2, 3, st.dash)
                    lx += 30
                else:
                    dotted = key == "planned"
                    dash = ("dotted" if dotted else None) if kind == "line" else kind[len("line-"):]
                    dash = None if dash == "solid" else dash
                    c.line(lx, ly, lx + 22, ly, t.line, 1.6 if dotted else 1.3, dash)
                    c.path(_arrowhead((lx + 28, ly), (1.0, 0.0)), fill=t.line)
                    lx += 34
                lx += c.text(label, lx, ly + cap_height(t.legend) / 2, t.legend, "regular", t.ink) + 22
            y += 24
        if plan["steps"]:
            lx, ly = m, y + 10
            lx += c.text(self.steps_label + ":", lx, ly + cap_height(t.legend, "semibold") / 2, t.legend,
                         "semibold", t.ink) + 12
            tone = t.tone("default")
            for n, label in self.steps:
                c.circle(lx + 9, ly, 9, t.badge_fill or tone)
                c.text_centered(str(n), lx + 9, ly, 10.5, "bold", t.badge_text or t.paper)
                lx += 24 + c.text(label, lx + 24, ly + cap_height(t.legend) / 2, t.legend, "regular", t.ink) + 18
        if self.note:
            nw, nh = self.note.measure(t)
            self.note.draw(c, plan["width"] - m - nw, m, nw, nh, t, lambda s: None)


# ---------------------------------------------------------------------------------------------------- geometry

def _shorten(point: Point, side: str) -> Point:
    """Turn halfway across a minimum (16 px) gap if a full stub would hit the next block."""
    dx, dy = SIDES[side]
    return point[0] - dx * STUB / 2, point[1] - dy * STUB / 2


def _blocked(pts, boxes) -> bool:
    """Test whole axis-aligned segments, allowing room for the rounded corners."""
    for a, b in zip(pts, pts[1:]):
        left, right = sorted((a[0], b[0]))
        top, bottom = sorted((a[1], b[1]))
        for x, y, w, h in boxes:
            if right > x - 6 and left < x + w + 6 and bottom > y - 6 and top < y + h + 6:
                return True
    return False


def _lanes(a, b, boxes):
    # Fixed order breaks ties the same way in both renderers.
    for y in sorted({v for _, y, _, h in boxes for v in (y - TRACK, y + h + TRACK)}):
        yield [a, (a[0], y), (b[0], y), b]
    for x in sorted({v for x, _, w, _ in boxes for v in (x - TRACK, x + w + TRACK)}):
        yield [a, (x, a[1]), (x, b[1]), b]


def _reverses(pts: List[Point]) -> bool:
    return any((b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]) < 0
               for a, b, c in zip(pts, pts[1:], pts[2:]))


def _facing(a: Placed, b: Placed) -> str:
    """The side of a that faces b: across the wider of the horizontal and vertical gaps between them."""
    gx = max(b.x - a.right, a.x - b.right)
    gy = max(b.y - a.bottom, a.y - b.bottom)
    if gx >= gy:
        return "right" if b.cx >= a.cx else "left"
    return "bottom" if b.cy >= a.cy else "top"


def _link_dash(line: Link) -> Optional[str]:
    if line.dash is None:
        return "dotted" if line.kind == "planned" else None
    return None if line.dash == "solid" else line.dash


def _elbow(line: Link, p0: Point, p3: Point) -> Tuple[List[Point], Optional[Tuple[int, float, float]]]:
    """Horizontal and vertical runs from p0, leaving along the start side, to p3, arriving against the end side.

    Also returns, for a path whose one middle run joins two ends facing each other, (axis, low, high): that run sits
    at a point along the axis (0 is x, 1 is y) and may slide between low and high."""
    d0, d3 = SIDES[line.start], SIDES[line.end]
    s0 = _outside(line.a, p0, line.start, STUB)
    s3 = _outside(line.b, p3, line.end, STUB)
    k = 0 if d0[0] else 1
    j = 1 - k

    def at(along: float, across: float) -> Point:
        return (along, across) if k == 0 else (across, along)

    if (d3[0] != 0) == (d0[0] != 0):
        if d0 == d3:
            far = max(s0[k] * d0[k], s3[k] * d0[k]) * d0[k]
            return _simplify([p0, at(far, p0[j]), at(far, p3[j]), p3]), None
        if (p3[k] - p0[k]) * d0[k] > 0:
            if abs(p0[j] - p3[j]) < 0.5:
                return [p0, p3], None
            if (s3[k] - s0[k]) * d0[k] >= 0:
                lo, hi = sorted((s0[k], s3[k]))
            else:
                lo = hi = (p0[k] + p3[k]) / 2
            mid = (lo + hi) / 2
            pts = _simplify([p0, at(mid, p0[j]), at(mid, p3[j]), p3])
            return pts, ((k, lo, hi) if len(pts) == 4 else None)
        mid = (p0[j] + p3[j]) / 2
        return _simplify([p0, s0, at(s0[k], mid), at(s3[k], mid), s3, p3]), None
    corner = at(p3[k], p0[j])
    if (corner[k] - s0[k]) * d0[k] >= 0 and (corner[j] - s3[j]) * d3[j] >= 0:
        return [p0, corner, p3], None
    return _simplify([p0, s0, at(s0[k], s3[j]), s3, p3]), None


def _with_track(pts: List[Point], k: int, spot: float) -> List[Point]:
    """The same path with its middle run moved to `spot` along axis k."""
    out = list(pts)
    for i in (1, 2):
        out[i] = (spot, out[i][1]) if k == 0 else (out[i][0], spot)
    return out


def _crossings(p: List[Point], q: List[Point]) -> int:
    """How often two right-angle paths cross; a stretch where they run along each other counts double."""
    return sum(_meets(a, b, c, d) for a, b in zip(p, p[1:]) for c, d in zip(q, q[1:]))


def _meets(a: Point, b: Point, c: Point, d: Point) -> int:
    flat1, flat2 = abs(a[1] - b[1]) < 0.01, abs(c[1] - d[1]) < 0.01
    if flat1 == flat2:
        k = 0 if flat1 else 1
        if abs(a[1 - k] - c[1 - k]) > 0.5:
            return 0
        lo = max(min(a[k], b[k]), min(c[k], d[k]))
        hi = min(max(a[k], b[k]), max(c[k], d[k]))
        return 2 if hi - lo > 1 else 0
    if not flat1:
        a, b, c, d = c, d, a, b
    x, y = c[0], a[1]
    return int(min(a[0], b[0]) + 0.5 < x < max(a[0], b[0]) - 0.5 and min(c[1], d[1]) + 0.5 < y < max(c[1], d[1]) - 0.5)


def _edge(p: Placed, side: str) -> float:
    return {"left": p.x, "right": p.right, "top": p.y, "bottom": p.bottom}[side]


def _outside(p: Placed, point: Point, side: str, minimum: float) -> Point:
    """Leave the full measured box before turning, even when attached to an inset resource icon."""
    dx, dy = SIDES[side]
    edge = _edge(p, side)
    inset = (edge - point[0]) * dx if dx else (edge - point[1]) * dy
    distance = max(minimum, inset + STUB)
    return point[0] + dx * distance, point[1] + dy * distance


def _anchor(p: Placed, side: str, offset: float, theme: Theme) -> Point:
    x, y = p.block.anchor(side, offset, p.w, p.h, theme)
    return p.x + x, p.y + y


def _p(pt: Point) -> str:
    return f"{fmt(pt[0])} {fmt(pt[1])}"


def _bezier(p0, p1, p2, p3, s) -> Point:
    u = 1 - s
    return (u ** 3 * p0[0] + 3 * u * u * s * p1[0] + 3 * u * s * s * p2[0] + s ** 3 * p3[0],
            u ** 3 * p0[1] + 3 * u * u * s * p1[1] + 3 * u * s * s * p2[1] + s ** 3 * p3[1])


def _simplify(pts: List[Point]) -> List[Point]:
    out: List[Point] = []
    for pt in pts:
        if out and math.dist(out[-1], pt) < 0.01:
            continue
        if len(out) >= 2:
            a, b = out[-2], out[-1]
            if abs((b[0] - a[0]) * (pt[1] - b[1]) - (b[1] - a[1]) * (pt[0] - b[0])) < 0.01 and \
                    (b[0] - a[0]) * (pt[0] - b[0]) + (b[1] - a[1]) * (pt[1] - b[1]) >= 0:
                out[-1] = pt
                continue
        out.append(pt)
    return out


def _rounded(pts: List[Point], radius: float) -> str:
    d = [f"M{_p(pts[0])}"]
    for i in range(1, len(pts) - 1):
        a, b, c = pts[i - 1], pts[i], pts[i + 1]
        r = min(radius, math.dist(a, b) / 2, math.dist(b, c) / 2)
        u = ((b[0] - a[0]) / math.dist(a, b), (b[1] - a[1]) / math.dist(a, b))
        v = ((c[0] - b[0]) / math.dist(b, c), (c[1] - b[1]) / math.dist(b, c))
        d.append(f"L{_p((b[0] - u[0] * r, b[1] - u[1] * r))}Q{_p(b)} {_p((b[0] + v[0] * r, b[1] + v[1] * r))}")
    d.append(f"L{_p(pts[-1])}")
    return "".join(d)


def _sample(pts: List[Point], step: float) -> List[Point]:
    out = []
    for a, b in zip(pts, pts[1:]):
        n = max(1, int(math.dist(a, b) / step))
        out += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n)]
    out.append(pts[-1])
    return out


def _arrowhead(tip: Point, direction: Point) -> str:
    dx, dy = direction
    bx, by = tip[0] - dx * ARROW, tip[1] - dy * ARROW
    px, py = -dy * 3.6, dx * 3.6
    return f"M{_p(tip)}L{_p((bx + px, by + py))}L{_p((bx - px, by - py))}Z"


def _separation(a, b) -> float:
    """Distance between two rectangles; negative when they overlap."""
    dx = max(b[0] - (a[0] + a[2]), a[0] - (b[0] + b[2]))
    dy = max(b[1] - (a[1] + a[3]), a[1] - (b[1] + b[3]))
    return max(dx, dy)


def _contains(outer, inner) -> bool:
    return (outer[0] <= inner[0] and outer[1] <= inner[1] and
            outer[0] + outer[2] >= inner[0] + inner[2] and outer[1] + outer[3] >= inner[1] + inner[3])
