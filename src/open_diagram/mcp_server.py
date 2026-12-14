"""open-diagram as an MCP server, so Claude Desktop, Claude Code, Cursor and other MCP apps can draw diagrams as one of
their own actions.

It runs on the user's own computer, started by the app over stdio; nothing is sent anywhere. It accepts JSON
descriptions and Mermaid flowcharts only (never Python, so a connected agent cannot run code), and it writes files
only inside one output folder.

    pip install open-diagram
    open-diagram mcp [--out FOLDER] [--icons FOLDER]
                                           # the app runs this; FOLDER defaults to $OPEN_DIAGRAM_OUT or ./open-diagram
                                           # `open-diagram-mcp` is the same command under its older name

Icons are read only from the built-in icon folder and from --icons folders ($OPEN_DIAGRAM_ICONS, separated by the
system's path separator), never from a path an agent writes.
"""
import argparse
import contextlib
import json
import os
import re
import sys

from . import __version__, catalog
from .mermaid import from_mermaid
from .render import png_error
from .spec import SpecError, default_icons, from_spec

MAX_SOURCE = 200_000

INSTRUCTIONS = """open-diagram draws architecture diagrams that check their own layout.
Workflow: call format_guide once; write the diagram as JSON (or Mermaid), or start from a template (call template
with no name to list them); call check and fix every problem it names until it reports 0; then call draw, look at the
picture, and compare its description with what the user asked for."""

GUIDE = """# open-diagram format guide

Write the diagram as JSON (below) or as a Mermaid flowchart. Call `check` until it reports 0 layout problems, then
`draw`. Every problem names the parts involved; fix each one, never ignore it.

## JSON: a worked example to copy

{
  "title": "How a search request is answered",
  "subtitle": "Optional one-line scope",
  "tag": "DRAFT",
  "steps": [[1, "Cache results"], [2, "Add spelling fixes"]],
  "steps_label": "Rollout",
  "columns": [
    [{"id": "app", "title": "Web app", "tiles": ["Search box", "Results page"], "cols": 1,
      "footer": "Owner: Web team"}],
    [{"id": "api", "title": "Search API", "step": 1,
      "tiles": ["Checks access", {"label": "Caches results", "status": "building"}], "cols": 1},
     {"id": "logs", "title": "Request log", "tiles": ["Daily totals"], "tone": "neutral"}],
    [{"id": "index", "title": "Search index", "status": "planned", "step": 2,
      "tiles": ["Product text", {"label": "Spelling fixes", "status": "planned"}], "cols": 1}]
  ],
  "groups": [{"label": "Platform", "members": ["api", "logs"], "sub": "Run by the platform team"}],
  "links": [
    {"from": "app", "to": "api"},
    {"from": "api", "to": "logs", "start": "bottom", "end": "top"},
    {"from": "api", "to": "index", "kind": "planned", "label": "new"},
    {"from": "app", "to": "index", "lane": "top", "label": "Direct for admins"}
  ]
}

## Other shapes
Use exactly one layout. "columns" (above) reads left to right. For a vertical diagram, use "rows" with one list
per level, top to bottom. Rows of equal length share column widths. Links run vertically between levels and
horizontally within a level. Use gap between rows and col_gap between neighbors. For a return path, set lane
to "left" or "right". "ring" puts panels around a circle, clockwise from
the top, for cycles: {"title": "...", "ring": [panels], "center": [panels in the middle], "gap": 84, "links": [...]}.
"panels" places each panel where you say: give every panel "x" and "y" (its top-left corner, in pixels).
In ring and panels layouts, links leave from the sides that face each other unless you set start and end.

## Keys
- Top level: title (required), one layout (columns, rows, ring with optional center and start_angle, or panels),
  subtitle, tag, note {title, lines}, steps [[number, text]], steps_label, gap, row_gap, col_gap, valign, groups, links,
  statuses {name: state}, theme, routing ("orthogonal" draws every line as straight runs that meet at right angles;
  "avoid" tries right-angle paths around intervening boxes. The default is "curved").
- Panel: title (required), id (used by links and groups; defaults to the title), sub, status, step, footer
  ("Owner: ..."; text before the colon is bold), tone (default, neutral, accent = soft yellow, dark = charcoal),
  width, x and y (panels layout only), tiles (strings or {label, sub, status}) with cols and label, or sections (each {"tiles": [...]},
  {"text": "..."}, {"card": {"title", "rows": [[name, value]], "intro"}}, {"graph": {"nodes", "links", "at"}},
  or {"row": [sections]}).
- Link: from, to (panel ids), kind (flow = solid, planned = dotted), label, start/end (left, right, top, bottom,
  or auto: the side facing the other panel), lane (top, bottom, left, or right), via_x / via_y, cross_ok,
  dash (solid, dashed or dotted; optional style override independent of deployment state), routing (curved,
  orthogonal, or avoid for this link only).
- Group: label, members (panel ids), sub.
- States: live (default look), building, trial, planned, retiring. Use them only when the user cares about state.

## Cloud resources and templates
For cloud architecture, call `template` with no name to list the templates, then `template` with a name to get one as
JSON; keep its shape, replace the labels, keep each resource's sub (the service name). To write one yourself, use
"resources" instead of a layout (or with "panels"): each {id, label, sub, icon, x, y} is a large icon with its label
under it, placed at x and y in pixels. "enclosures" draw boxes around resources: {id, label, members, sub, border
(solid, dashed, dotted), style (outline, or panel for a filled header), pad, fill, stroke, tone}; list them from the
inside out. An icon is a name such as "aws/s3"; the icons available are listed at the end of this guide. Links join
resource ids as they join panels.

## Mermaid
flowchart or graph, any direction; nodes with any bracket shape; chains and &; edge labels (-->|text| or
-- text -->); dotted edges (-.->) become planned; top-level subgraphs become shaded groups; A:::building or
class A,B planned sets a state; a front-matter title: line sets the title; curve: step (in front matter, or
%%{init: {"flowchart": {"curve": "step"}}}%%) draws right-angle lines.

## Fixing problems
Use the first line below whose words the message contains; the more specific lines come first.
- "sits on the title of group": give the link another start/end side or a lane, or move the group's panels.
- "group ... overlaps": add the panel to the group, or move it out of the group's area.
- "groups ... overlap": move one group's panels so the two areas no longer cross, or put one group wholly inside the other.
- "graph: the label ... touches" or "graph: the labels ... touch": spread the nodes in "at", or shorten the label.
- "graph: the line ... runs through": move a node so the straight line between the pair is clear.
- "overlap" or "px apart": raise gap, col_gap, or row_gap, or move a panel.
- "crosses": try "routing": "avoid", set a lane, change start/end, or move a panel.
- "label ... sits on": shorten the label or raise gap.
- "facing away": the link leaves or enters on the wrong side; set start and end to auto, or use a lane.
- "needs N px": shorten the words or give the panel more width.
- "smallest text": shorten the words; never shrink text below the theme's minimum.
Long curved links between distant panels are hard to follow: put the two panels side by side, or use a lane.
When the user asks for straight, square or right-angle lines, set "routing": "orthogonal" at the top level.
Yellow: the accent tone is yellow. When any panel uses it, step numbers turn charcoal so yellow keeps one meaning;
use accent for one kind of panel only and say what it means in a note.
Keep panel titles to two to four words and tiles to four words or fewer. Never invent owners, numbers or states.
"""

_NAME = re.compile(r"[^A-Za-z0-9_-]+")


def safe_name(name: str) -> str:
    """A file name with no folders in it, so every file lands inside the output folder."""
    return _NAME.sub("-", name or "").strip("-")[:80] or "diagram"


def default_out() -> str:
    env = os.environ.get("OPEN_DIAGRAM_OUT")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    cwd = os.getcwd()
    if cwd != os.path.sep and os.access(cwd, os.W_OK):
        return os.path.join(cwd, "open-diagram")
    return os.path.join(os.path.expanduser("~"), "open-diagram")    # apps that start servers in / or a read-only folder


def build(source: str, fmt: str = "auto", icons=None):
    """Turn JSON or Mermaid text into a Diagram. Raises ValueError (SpecError, MermaidError) naming the problem.
    icons: the folders JSON icon names are looked up in (default: the built-in folder only)."""
    if len(source) > MAX_SOURCE:
        raise ValueError(f"the diagram text is {len(source)} characters; the limit is {MAX_SOURCE}")
    text = source.strip()
    if fmt == "auto":
        fmt = "json" if text.startswith("{") else "mermaid"
    if fmt == "json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise SpecError(f"not valid JSON: {e}") from None
        return from_spec(data, icons=icons)
    if fmt == "mermaid":
        return from_mermaid(text)
    raise ValueError("format must be 'json', 'mermaid' or 'auto'")


def problems_text(report) -> str:
    lines = [f"{len(report.problems)} layout problem(s)"]
    lines += [f"- {p}" for p in report.problems]
    if report.problems:
        lines.append("Fix every problem above and run check again.")
    return "\n".join(lines)


def guide_text(icons=None) -> str:
    """The format guide, ending with the icon names an agent can use."""
    names = [n for folder in (icons or default_icons()) for n in catalog.icon_names(folder)]
    return GUIDE + "\nIcons available: " + (", ".join(names) if names else "none") + "\n"


def template_text(name: str = "") -> str:
    """With no name, every template and what it is for; with a name, that template's JSON."""
    if not name:
        rows = [f"- {os.path.splitext(f)[0]}: {purpose}" for f, purpose in catalog.table()]
        return "Templates (call template with a name to get one as JSON):\n" + "\n".join(rows)
    return catalog.read(name)


def draw_files(source: str, fmt: str, name: str, out_dir: str, png: bool = True, icons=None,
               html: bool = False) -> dict:
    """Build the diagram, write NAME.svg (and NAME.png, and with html NAME.html) inside out_dir, and return what an
    agent needs to see."""
    with contextlib.redirect_stdout(sys.stderr):         # stdout carries the MCP conversation; never print there
        d = build(source, fmt, icons)
        svg, report = d.render()
        os.makedirs(out_dir, exist_ok=True)
        base = os.path.join(out_dir, safe_name(name))
        with open(base + ".svg", "w", encoding="utf-8", newline="\n") as fh:   # the same bytes on every system
            fh.write(svg)
        files = [base + ".svg"]
        png_path = error = None
        if png:
            error = png_error(base + ".svg", base + ".png", report.width, report.height, 2.0)
            if error is None:
                png_path = base + ".png"
                files.append(png_path)
        if html:
            with open(base + ".html", "w", encoding="utf-8", newline="\n") as fh:
                fh.write(d.render_html())
            files.append(base + ".html")
    text = [problems_text(report), "", "Files:"] + [f"- {f}" for f in files]
    if error:
        text.append(f"PNG skipped: {error}. The SVG is written.")
    text += [f"Size: {report.width:g} x {report.height:g} px; smallest text {report.min_text:g} px", "",
             "What the picture says:", d.describe()]
    return {"text": "\n".join(text), "png": png_path, "files": files, "problems": list(report.problems)}


def create_server(out_dir: str, icons=None):
    """Build the MCP server. Imports the MCP toolkit here, so the rest of open-diagram never needs it."""
    from mcp.server import MCPServer
    from mcp.server.mcpserver import Image
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import ToolAnnotations

    server = MCPServer("open-diagram", version=__version__, instructions=INSTRUCTIONS,
                       website_url="https://open-diagram.dev")
    read_only = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

    def fail(e):
        raise ToolError(str(e)) from None

    @server.tool(annotations=read_only, structured_output=False)
    def format_guide() -> str:
        """How to write a diagram for open-diagram: a JSON example to copy, every key, Mermaid support, and how to
        fix each kind of layout problem. Read it once before the first diagram."""
        return guide_text(icons)

    @server.tool(annotations=read_only, structured_output=False)
    def template(name: str = "") -> str:
        """List the diagram templates (no name), or return one template as JSON to start from (with its name).
        Keep its shape, replace its labels, then call check and draw."""
        try:
            return template_text(name)
        except ValueError as e:
            fail(e)

    @server.tool(annotations=read_only, structured_output=False)
    def check(source: str, format: str = "auto") -> str:
        """Build a diagram in memory and list its layout problems, without writing files. source is the diagram as
        JSON or Mermaid text; format is 'json', 'mermaid' or 'auto'. Fix every problem it names and check again
        until it reports 0, then call draw."""
        try:
            with contextlib.redirect_stdout(sys.stderr):
                _, report = build(source, format, icons).render()
        except ValueError as e:
            fail(e)
        return problems_text(report)

    @server.tool(annotations=read_only, structured_output=False)
    def describe(source: str, format: str = "auto") -> str:
        """Return what a diagram says in plain words: each block, its tiles and states, the groups, every line and
        its label, and the key. Compare it with the user's request."""
        try:
            with contextlib.redirect_stdout(sys.stderr):
                return build(source, format, icons).describe()
        except ValueError as e:
            fail(e)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False),
                 structured_output=False)
    def draw(source: str, format: str = "auto", name: str = "diagram", picture: bool = True,
             html: bool = False) -> list:
        """Draw a diagram from JSON or Mermaid text. Writes NAME.svg and NAME.png into the output folder and returns
        the layout problems, the file paths, a plain-words description and (with picture=true) the picture itself.
        With html=true it also writes NAME.html, an interactive page: drag to move, zoom, and point at or click a box
        or a line to light up what it connects to. Look at the picture before answering, and fix any problem it
        reports."""
        try:
            result = draw_files(source, format, name, out_dir, png=True, icons=icons, html=html)
        except ValueError as e:
            fail(e)
        content = [result["text"]]
        if picture and result["png"]:
            with open(result["png"], "rb") as fh:
                content.append(Image(data=fh.read(), format="png"))
        return content

    return server


def main(argv=None, prog: str = "open-diagram-mcp") -> None:
    ap = argparse.ArgumentParser(prog=prog,
                                 description="Run open-diagram as an MCP server over stdio (started by an MCP app).")
    ap.add_argument("--out", help="folder for SVG and PNG files (default: $OPEN_DIAGRAM_OUT, else ./open-diagram)")
    ap.add_argument("--icons", action="append", metavar="FOLDER",
                    help="a folder of icons diagrams may use (default: $OPEN_DIAGRAM_ICONS); the built-in icons are "
                         "always available")
    ap.add_argument("--version", action="version", version=f"open-diagram {__version__}")
    a = ap.parse_args(argv)
    out = os.path.abspath(os.path.expanduser(a.out)) if a.out else default_out()
    extra = a.icons or [p for p in os.environ.get("OPEN_DIAGRAM_ICONS", "").split(os.pathsep) if p]
    icons = [os.path.abspath(os.path.expanduser(p)) for p in extra] + default_icons()
    try:
        server = create_server(out, icons)
    except ImportError:
        sys.stderr.write("the MCP toolkit that open-diagram installs is missing or broken; reinstall it with: "
                         "pip install --force-reinstall open-diagram\n")
        sys.exit(1)
    server.run("stdio")


if __name__ == "__main__":
    main()
