use std::path::{Path, PathBuf};

use indexmap::IndexMap;
use serde_json::{Value, json};

use super::{Diagram, Enclosed, EnclosureOpts, LinkSpec};
use crate::blocks::{Block, Graph, Panel, Resource, Tile, Tiles};
use crate::error::SaveError;
use crate::theme::{Theme, shade};
use crate::{
    LayoutError, from_mermaid, from_mermaid_with, from_spec, from_spec_with, load_spec, text_width,
    wrap,
};

fn bundled(path: &str) -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join(path)
}

/// A file at the root of the repository, which also holds the Python package: `examples/`, `docs/images/`, `templates/`.
fn workspace(path: &str) -> Option<PathBuf> {
    let file = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../..")
        .join(path);
    file.exists().then_some(file)
}

fn panel(title: &str) -> Block {
    let tiles = Tiles::new(vec![Tile::new("x")], None, None).unwrap_or_else(|err| panic!("{err}"));
    Panel::new(title).section(tiles.into()).into()
}

fn resource(label: &str) -> Resource {
    Resource::new(label, None, None, 64.0, 180.0, None, None).unwrap_or_else(|err| panic!("{err}"))
}

fn opts<'a>(border: &'a str, pad: f64, style: &'a str, tone: &'a str) -> EnclosureOpts<'a> {
    EnclosureOpts {
        sub: None,
        pad,
        border,
        fill: None,
        stroke: None,
        style,
        tone,
    }
}

fn failure(result: Result<Diagram, impl std::fmt::Display>, label: &str) -> String {
    match result {
        Ok(_) => panic!("{label}: expected an error"),
        Err(err) => err.to_string(),
    }
}

fn assert_clean(problems: &[String]) {
    assert_eq!(problems, &[] as &[String]);
}

fn scratch(name: &str) -> PathBuf {
    let path = std::env::temp_dir().join(format!(
        "open-diagram-{name}-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map_or(0, |elapsed| elapsed.as_nanos())
    ));
    std::fs::create_dir_all(&path).unwrap_or_else(|err| panic!("{err}"));
    path
}

#[test]
fn text_width_grows_and_kerning_narrows_av() {
    assert!(text_width("ab", 12.0, "regular") < text_width("abc", 12.0, "regular"));
    assert!(
        text_width("AV", 100.0, "regular")
            < text_width("A", 100.0, "regular") + text_width("V", 100.0, "regular")
    );
}

#[test]
fn wrap_respects_width_and_newlines() {
    for line in wrap(
        "one two three four five six seven",
        12.0,
        Some(70.0),
        "regular",
    ) {
        assert!(
            text_width(&line, 12.0, "regular") <= 70.0 || !line.contains(' '),
            "{line}"
        );
    }
    assert_eq!(
        wrap("first\nsecond", 12.0, None, "regular"),
        vec!["first".to_owned(), "second".to_owned()]
    );
}

#[test]
fn overlapping_panels_are_named() {
    let mut crowded = Diagram::new("t");
    crowded
        .add(panel("Alpha"), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    crowded
        .add(panel("Beta"), 20.0, 20.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let problems = crowded
        .render()
        .unwrap_or_else(|err| panic!("{err}"))
        .problems;
    assert!(
        problems
            .iter()
            .any(|problem| problem.contains("'Alpha' and 'Beta' overlap")),
        "{problems:?}"
    );
}

#[test]
fn a_five_pixel_gap_is_named() {
    let mut gap = Diagram::new("t");
    let alpha = gap
        .add(panel("Alpha"), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    gap.right_of(&alpha, panel("Beta"), Some(5.0), "top", None, None)
        .unwrap_or_else(|err| panic!("{err}"));
    let problems = gap.render().unwrap_or_else(|err| panic!("{err}")).problems;
    assert!(
        problems
            .iter()
            .any(|problem| problem.contains("only 5 px apart")),
        "{problems:?}"
    );
}

#[test]
fn a_default_link_between_separated_panels_is_clean() {
    let mut clean = Diagram::new("t");
    let alpha = clean
        .add(panel("Alpha"), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let beta = clean
        .right_of(&alpha, panel("Beta"), None, "top", None, None)
        .unwrap_or_else(|err| panic!("{err}"));
    clean
        .link(&alpha, &beta, LinkSpec::default())
        .unwrap_or_else(|err| panic!("{err}"));
    assert_clean(
        &clean
            .render()
            .unwrap_or_else(|err| panic!("{err}"))
            .problems,
    );
}

#[test]
fn a_crossing_link_names_the_panel_until_cross_ok() {
    let mut crossing = Diagram::new("t");
    let alpha = crossing
        .add(panel("Alpha"), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let beta = crossing
        .right_of(&alpha, panel("Beta"), None, "center", None, None)
        .unwrap_or_else(|err| panic!("{err}"));
    let gamma = crossing
        .right_of(&beta, panel("Gamma"), None, "center", None, None)
        .unwrap_or_else(|err| panic!("{err}"));
    crossing
        .link(&alpha, &gamma, LinkSpec::default())
        .unwrap_or_else(|err| panic!("{err}"));
    let problems = crossing
        .render()
        .unwrap_or_else(|err| panic!("{err}"))
        .problems;
    assert!(
        problems
            .iter()
            .any(|problem| problem.contains("crosses 'Beta'")),
        "{problems:?}"
    );
    crossing.links[0].cross_ok = true;
    assert_clean(
        &crossing
            .render()
            .unwrap_or_else(|err| panic!("{err}"))
            .problems,
    );
}

#[test]
fn a_lane_above_the_row_is_clean() {
    let mut lane = Diagram::new("t");
    let alpha = lane
        .add(panel("Alpha"), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let beta = lane
        .right_of(&alpha, panel("Beta"), None, "center", None, None)
        .unwrap_or_else(|err| panic!("{err}"));
    let gamma = lane
        .right_of(&beta, panel("Gamma"), None, "center", None, None)
        .unwrap_or_else(|err| panic!("{err}"));
    lane.link(
        &alpha,
        &gamma,
        LinkSpec::default()
            .start("top")
            .end("top")
            .via_y(alpha.y - 40.0),
    )
    .unwrap_or_else(|err| panic!("{err}"));
    assert_clean(&lane.render().unwrap_or_else(|err| panic!("{err}")).problems);
}

#[test]
fn a_graph_label_names_the_node_it_touches() {
    let mut nodes = IndexMap::new();
    nodes.insert("a".to_owned(), "A".to_owned());
    nodes.insert("b".to_owned(), "B".to_owned());
    let mut at = IndexMap::new();
    at.insert("a".to_owned(), (0.0, 0.0));
    at.insert("b".to_owned(), (0.6, 0.0));
    let graph = Graph::new(
        nodes,
        vec![(
            "a".to_owned(),
            "b".to_owned(),
            Some("a very long label for a short line".to_owned()),
        )],
        at,
    )
    .unwrap_or_else(|err| panic!("{err}"));
    let mut map = Diagram::new("t");
    map.add(Panel::new("Map").section(graph.into()), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let problems = map.render().unwrap_or_else(|err| panic!("{err}")).problems;
    assert!(
        problems
            .iter()
            .any(|problem| problem.contains("touches the node")),
        "{problems:?}"
    );
}

#[test]
fn unknown_status_names_live() {
    let mut diagram = Diagram::new("t");
    let tile = Tile::new("x").status("nope");
    let body = Tiles::new(vec![tile], None, None).unwrap_or_else(|err| panic!("{err}"));
    diagram
        .add(Panel::new("Alpha").section(body.into()), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let err = diagram.render().expect_err("unknown status");
    assert!(err.to_string().contains("live"), "{err}");
}

#[test]
fn save_writes_the_svg_before_reporting_overlap() {
    let mut diagram = Diagram::new("t");
    diagram
        .add(panel("Alpha"), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    diagram
        .add(panel("Beta"), 10.0, 10.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let dir = scratch("save");
    let path = dir.join("out");
    let err = diagram
        .save(path.to_str().unwrap_or("out"), false, 2.0, true)
        .expect_err("layout");
    let SaveError::Layout(err) = err else {
        panic!("expected LayoutError");
    };
    assert!(path.with_extension("svg").is_file());
    assert!(err.to_string().contains("overlap"), "{err}");
    let _: LayoutError = err;
    std::fs::remove_dir_all(dir).unwrap_or_else(|err| panic!("{err}"));
}

#[test]
fn theme_colors_header_contrast_and_flat_measurement() {
    let mut theme = Theme::default();
    theme
        .tones
        .insert("default".to_owned(), "#123456".to_owned());
    theme.badge_fill = Some("#ABCDEF".to_owned());
    let mut diagram = Diagram::new("t").theme(theme);
    diagram
        .add(
            Panel::new("Alpha")
                .section(
                    Tiles::new(vec![Tile::new("x")], None, None)
                        .unwrap_or_else(|err| panic!("{err}"))
                        .into(),
                )
                .step(1),
            0.0,
            0.0,
        )
        .unwrap_or_else(|err| panic!("{err}"));
    let report = diagram.render().unwrap_or_else(|err| panic!("{err}"));
    assert!(report.problems.is_empty(), "{:?}", report.problems);
    assert!(report.svg.contains("#123456"));
    assert!(report.svg.contains("#ABCDEF"));

    let theme = Theme::default();
    assert_eq!(
        theme
            .header_colors("#2B3036")
            .unwrap_or_else(|err| panic!("{err}")),
        (
            theme.header_text_on_dark.clone(),
            theme.header_sub_on_dark.clone()
        )
    );
    assert_eq!(
        theme
            .header_colors("#E2E5E9")
            .unwrap_or_else(|err| panic!("{err}")),
        (theme.header_text.clone(), theme.header_sub)
    );

    let on = Theme::default();
    let off = Theme {
        lid: 0.0,
        depth: 0.0,
        ..Theme::default()
    };
    let tile = Tile::new("x");
    assert_eq!(tile.measure(&on).0 - tile.measure(&off).0, on.depth);
    let panel = Panel::new("A").section(
        Tiles::new(vec![Tile::new("x")], None, None)
            .unwrap_or_else(|err| panic!("{err}"))
            .into(),
    );
    let on_h = panel.measure(&on).unwrap_or_else(|err| panic!("{err}")).1;
    let off_h = panel.measure(&off).unwrap_or_else(|err| panic!("{err}")).1;
    assert_eq!(on_h - off_h, on.lid + on.depth);
}

#[test]
fn describe_and_statuses_follow_the_quickstart() {
    let mut diagram = crate::examples::quickstart().unwrap_or_else(|err| panic!("{err}"));
    let text = diagram.describe();
    for part in [
        "How a search request is answered",
        "Web app: Search box; Results page; Filters",
        "Caches results (being built)",
        "Search index [planned]",
        "Search API -> Search index",
        "(connection to build)",
        "labeled \"new\"",
    ] {
        assert!(text.contains(part), "{part} missing from {text}");
    }
    let svg = diagram.render().unwrap_or_else(|err| panic!("{err}")).svg;
    assert!(svg.contains("<desc>How a search request is answered"));

    let mut statuses = IndexMap::new();
    statuses.insert("Caches results".to_owned(), "live".to_owned());
    statuses.insert("Product text".to_owned(), "retiring".to_owned());
    diagram
        .set_statuses(&statuses)
        .unwrap_or_else(|err| panic!("{err}"));
    let text = diagram.describe();
    assert!(
        text.contains("Checks access; Caches results. Owner"),
        "{text}"
    );
    assert!(text.contains("Product text (retiring)"), "{text}");

    let mut missing = IndexMap::new();
    missing.insert("Nope".to_owned(), "live".to_owned());
    let err = diagram.set_statuses(&missing).expect_err("missing name");
    assert!(err.to_string().contains("'Nope'"), "{err}");
    let mut shipped = IndexMap::new();
    shipped.insert("Filters".to_owned(), "shipped".to_owned());
    let err = diagram.set_statuses(&shipped).expect_err("missing state");
    assert!(err.to_string().contains("'shipped'"), "{err}");
}

#[test]
fn spec_and_mermaid_errors_name_the_place() {
    let spec = json!({
        "title": "t",
        "columns": [[{"id": "a", "title": "Alpha", "tiles": ["x", {"label": "y", "status": "planned"}]}], [{"id": "b", "title": "Beta", "tiles": ["z"]}]],
        "links": [{"from": "a", "to": "b", "kind": "planned"}, {"from": "b", "to": "a", "lane": "bottom"}]
    });
    let mut diagram = from_spec(&spec).unwrap_or_else(|err| panic!("{err}"));
    assert_clean(
        &diagram
            .render()
            .unwrap_or_else(|err| panic!("{err}"))
            .problems,
    );
    assert_eq!(diagram.lines().len(), 2);
    assert!(diagram.describe().contains("y (planned)"));

    let bad = json!({"title": "t", "columns": [[{"id": "a", "title": "Alpha", "tiles": [{"label": "x", "colour": "red"}]}]]});
    let err = failure(from_spec(&bad), "colour");
    assert!(err.contains("columns[0][0].tiles[0]"), "{err}");
    assert!(err.contains("'colour'"), "{err}");
    let bad = json!({"title": "t", "columns": [[{"id": "a", "title": "Alpha", "tiles": ["x"]}]], "links": [{"from": "a", "to": "c"}]});
    let err = failure(from_spec(&bad), "missing id");
    assert!(err.contains("no panel with id 'c'"), "{err}");

    let email =
        load_spec(bundled("examples/email_delivery.json")).unwrap_or_else(|err| panic!("{err}"));
    assert_clean(&email.render_owned().problems);

    let text = "flowchart LR\n  a[Start] --> b{Decide}\n  b -->|yes| c[Do it]:::building\n  b -- no --> a\n  c -.-> d([Done])\n  a --> d\n  subgraph work [The work]\n    c\n  end\n";
    let flow = from_mermaid(text, Some("Flow"), None).unwrap_or_else(|err| panic!("{err}"));
    assert_eq!(flow.title, "Flow");
    assert_eq!(flow.lines().len(), 5);
    assert!(
        flow.lines()
            .into_iter()
            .any(|line| line.a == "Do it" && line.b == "Done" && line.kind == "planned")
    );
    let labels: Vec<_> = flow
        .lines()
        .into_iter()
        .filter_map(|line| line.label)
        .collect();
    assert!(labels.contains(&"yes".to_owned()) && labels.contains(&"no".to_owned()));
    assert_eq!(
        flow.groups
            .iter()
            .map(|group| group.label.as_str())
            .collect::<Vec<_>>(),
        vec!["The work"]
    );
    assert!(flow.describe().contains("Do it (being built)"));
    for direction in ["LR", "RL", "TD", "BT"] {
        let mut turned = from_mermaid(&text.replace("LR", direction), None, None)
            .unwrap_or_else(|err| panic!("{err}"));
        assert!(
            turned
                .render()
                .unwrap_or_else(|err| panic!("{err}"))
                .problems
                .is_empty(),
            "{direction}"
        );
    }
    let signup = load_spec_mermaid();
    assert_clean(&signup.problems);
    let words = from_mermaid("flowchart LR\n  click[Click it] --> style[Style it]:::building\n  style -.-> class[Done]\n", None, None).unwrap_or_else(|err| panic!("{err}"));
    let pairs: Vec<_> = words
        .lines()
        .into_iter()
        .map(|line| (line.a, line.b, line.kind))
        .collect();
    assert_eq!(
        pairs,
        vec![
            (
                "Click it".to_owned(),
                "Style it".to_owned(),
                "flow".to_owned()
            ),
            (
                "Style it".to_owned(),
                "Done".to_owned(),
                "planned".to_owned()
            )
        ]
    );
    assert!(words.describe().contains("Style it (being built)"));
    let mail = "flowchart TD\n a[Ask] --> b{Found?}\n b -->|yes| c[Send link]\n b -->|no| d[Same message]\n c --> e[Click]\n e -.->|expired| a\n subgraph mail [Email service]\n  c\n end\n";
    for direction in ["TD", "BT"] {
        let mut mail = from_mermaid(&mail.replace("TD", direction), None, None)
            .unwrap_or_else(|err| panic!("{err}"));
        assert_clean(&mail.render().unwrap_or_else(|err| panic!("{err}")).problems);
    }
    let err = failure(
        from_mermaid("flowchart LR\n  a[ok] --> ???", None, None),
        "line",
    );
    assert!(err.contains("line 2"), "{err}");
}

fn load_spec_mermaid() -> crate::Report {
    let mut diagram = crate::load_mermaid(bundled("examples/signup_flow.mmd"), None)
        .unwrap_or_else(|err| panic!("{err}"));
    diagram.render().unwrap_or_else(|err| panic!("{err}"))
}

trait RenderOwned {
    fn render_owned(self) -> crate::Report;
}

impl RenderOwned for Diagram {
    fn render_owned(mut self) -> crate::Report {
        self.render().unwrap_or_else(|err| panic!("{err}"))
    }
}

#[test]
fn group_titles_rings_and_facing_sides() {
    let mut diagram = Diagram::new("t");
    let a = diagram
        .add(panel("A"), 0.0, 60.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let b = diagram
        .add(panel("B"), 420.0, 100.0)
        .unwrap_or_else(|err| panic!("{err}"));
    diagram.group("Group title", std::slice::from_ref(&b), None, None);
    diagram
        .link(
            &a,
            &b,
            LinkSpec::default()
                .start("right")
                .end("left")
                .via_y(78.0)
                .label("a long label that reaches the group title"),
        )
        .unwrap_or_else(|err| panic!("{err}"));
    let problems = diagram
        .render()
        .unwrap_or_else(|err| panic!("{err}"))
        .problems;
    assert!(
        problems
            .iter()
            .any(|problem| problem.contains("sits on the title of group 'Group title'")),
        "{problems:?}"
    );

    let mut ring = Diagram::new("t");
    let blocks: Vec<Block> = (0..5)
        .map(|i| {
            let tiles =
                Tiles::new(vec![Tile::new("x")], None, None).unwrap_or_else(|err| panic!("{err}"));
            Panel::new(format!("Step {i}")).section(tiles.into()).into()
        })
        .collect();
    let center = vec![panel("Goal")];
    let (around, middle) = ring
        .ring(blocks, 0.0, 0.0, None, -90.0, center)
        .unwrap_or_else(|err| panic!("{err}"));
    assert_eq!((around.len(), middle.len()), (5, 1));
    for pair in around
        .iter()
        .zip(around.iter().cycle().skip(1))
        .take(around.len())
    {
        ring.link(
            pair.0,
            pair.1,
            LinkSpec::default().start("auto").end("auto"),
        )
        .unwrap_or_else(|err| panic!("{err}"));
    }
    assert_clean(&ring.render().unwrap_or_else(|err| panic!("{err}")).problems);

    let mut stacked = Diagram::new("t");
    let top = stacked
        .add(panel("Top"), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let below = stacked
        .below(&top, panel("Below"), None, "left", None, None)
        .unwrap_or_else(|err| panic!("{err}"));
    stacked
        .link(&top, &below, LinkSpec::default().start("auto").end("auto"))
        .unwrap_or_else(|err| panic!("{err}"));
    stacked.render().unwrap_or_else(|err| panic!("{err}"));
    let line = &stacked.lines()[0];
    assert_eq!((line.start.as_str(), line.end.as_str()), ("bottom", "top"));

    let mut away = Diagram::new("t");
    let left = away
        .add(panel("Left"), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let right = away
        .right_of(&left, panel("Right"), None, "top", None, None)
        .unwrap_or_else(|err| panic!("{err}"));
    away.link(&left, &right, LinkSpec::default().start("left").end("left"))
        .unwrap_or_else(|err| panic!("{err}"));
    let problems = away.render().unwrap_or_else(|err| panic!("{err}")).problems;
    assert!(
        problems.iter().any(|problem| problem
            .contains("leaves 'Left' from its left side, facing away from 'Right'")),
        "{problems:?}"
    );
}

#[test]
fn json_layouts_and_public_helpers() {
    let free = json!({"title": "t", "panels": [{"id": "a", "title": "A", "tiles": ["x"], "x": 0, "y": 0}, {"id": "b", "title": "B", "tiles": ["y"], "x": 320, "y": 160}], "links": [{"from": "a", "to": "b"}]});
    assert_clean(
        &from_spec(&free)
            .unwrap_or_else(|err| panic!("{err}"))
            .render_owned()
            .problems,
    );
    assert_clean(
        &load_spec(bundled("examples/release_cycle.json"))
            .unwrap_or_else(|err| panic!("{err}"))
            .render_owned()
            .problems,
    );
    let cases = [
        (
            json!({"title": "t", "panels": [{"title": "A", "tiles": ["x"], "x": 0}]}),
            "needs numbers for x and y",
        ),
        (
            json!({"title": "t", "columns": [[{"title": "A", "x": 1}]]}),
            "only work in the 'panels' layout",
        ),
        (
            json!({"title": "t", "columns": [[{"title": "A"}]], "ring": [{"title": "B"}]}),
            "exactly one layout",
        ),
        (json!({"title": "t"}), "exactly one layout"),
        (
            json!({"title": "t", "columns": [[{"title": "P", "sections": [{"graph": {"nodes": {"a": "A", "b": "B"}, "links": [["a", "b"]], "at": {"b": [1, 0]}}}]}]]}),
            "columns[0][0].sections[0].graph: Graph: no position given for a",
        ),
        (
            json!({"title": "t", "columns": [[{"title": "P", "sections": [{"graph": {"nodes": {"a": "A"}, "links": [["a", "z"]], "at": {"a": [0, 0]}}}]}]]}),
            "columns[0][0].sections[0].graph: Graph: link names unknown node 'z'",
        ),
        (
            json!({"title": "t", "columns": [[{"title": "P", "sections": [{"card": {"title": "C", "rows": [["only"]]}}]}]]}),
            "columns[0][0].sections[0].card.rows[0]: expected a pair",
        ),
    ];
    for (spec, words) in cases {
        let err = failure(from_spec(&spec), words);
        assert!(err.contains(words), "{words} missing from {err}");
    }
    assert_eq!(
        crate::panel_from_spec(&json!({"title": "A", "tiles": ["x"]}), "panel")
            .unwrap_or_else(|err| panic!("{err}"))
            .title,
        "A"
    );
    let short = crate::panel_from_spec(
        &json!({"title": "P", "sections": [{"card": {"title": "C", "rows": [["only"]]}}]}),
        "panel",
    );
    let err = failure(short.map(|_| Diagram::new("t")), "short card row");
    assert!(
        err.contains("panel.sections[0].card.rows[0]: expected a pair"),
        "{err}"
    );
}

#[derive(Clone, Copy)]
enum Flow {
    Lr,
    Rl,
    Td,
    Bt,
}

impl Flow {
    const fn label(self) -> &'static str {
        match self {
            Self::Lr => "LR",
            Self::Rl => "RL",
            Self::Td => "TD",
            Self::Bt => "BT",
        }
    }
}

#[test]
fn reversed_mermaid_directions_put_the_source_on_the_far_side() {
    let source = |direction| format!("flowchart {direction}\n  a[Start] --> b[End]\n");
    let mut pictures = Vec::new();
    for direction in [Flow::Lr, Flow::Rl, Flow::Td, Flow::Bt] {
        let label = direction.label();
        let mut diagram =
            from_mermaid(&source(label), None, None).unwrap_or_else(|err| panic!("{label}: {err}"));
        let report = diagram
            .render()
            .unwrap_or_else(|err| panic!("{label}: {err}"));
        assert!(report.problems.is_empty(), "{label}: {:?}", report.problems);
        let (sx, sy, ex, ey) = {
            let start = diagram
                .placed()
                .find(|panel| panel.name == "Start")
                .unwrap_or_else(|| panic!("{label}: Start"));
            let end = diagram
                .placed()
                .find(|panel| panel.name == "End")
                .unwrap_or_else(|| panic!("{label}: End"));
            (start.x, start.y, end.x, end.y)
        };
        let lines = diagram.lines();
        let line = &lines[0];
        match direction {
            Flow::Lr => {
                assert!(sx < ex, "{label}");
                assert_eq!((line.start.as_str(), line.end.as_str()), ("right", "left"));
            }
            Flow::Rl => {
                assert!(sx > ex, "{label}");
                assert_eq!((line.start.as_str(), line.end.as_str()), ("left", "right"));
            }
            Flow::Td => {
                assert!(sy < ey, "{label}");
                assert_eq!((line.start.as_str(), line.end.as_str()), ("bottom", "top"));
            }
            Flow::Bt => {
                assert!(sy > ey, "{label}");
                assert_eq!((line.start.as_str(), line.end.as_str()), ("top", "bottom"));
            }
        }
        pictures.push(report.svg);
    }
    assert_ne!(pictures[0], pictures[1], "RL matches LR");
    assert_ne!(pictures[2], pictures[3], "BT matches TD");
}

#[test]
fn reversed_group_keeps_the_head_gap_on_the_leading_side() {
    let source = |direction| {
        format!(
            "flowchart {direction}\n  a[Ask] --> b[Send]\n  subgraph mail [Email service]\n    b\n  end\n"
        )
    };
    let ends = |direction| {
        let mut diagram =
            from_mermaid(&source(direction), None, None).unwrap_or_else(|err| panic!("{err}"));
        let report = diagram
            .render()
            .unwrap_or_else(|err| panic!("{direction}: {err}"));
        assert!(
            report.problems.is_empty(),
            "{direction}: {:?}",
            report.problems
        );
        let ask = diagram
            .placed()
            .find(|panel| panel.name == "Ask")
            .unwrap_or_else(|| panic!("{direction}: Ask"));
        let send = diagram
            .placed()
            .find(|panel| panel.name == "Send")
            .unwrap_or_else(|| panic!("{direction}: Send"));
        (ask.y, ask.bottom(), send.y, send.bottom())
    };
    let (ask_y, ask_bottom, send_y, _) = ends("TD");
    let (ask_bt, _, send_bt, send_bottom) = ends("BT");
    let theme = Theme::default();
    let group_head = theme.pad + 8.0 + theme.line_h + 6.0;
    let plain = 64.0;
    let headed = plain + group_head + 24.0;
    let td_gap = send_y - ask_bottom;
    let bt_gap = ask_bt - send_bottom;
    assert!(ask_y < send_y, "TD draws Ask above Send");
    assert!(send_bt < ask_bt, "BT draws Send above Ask");
    assert!(
        (td_gap - headed).abs() < 1e-9,
        "TD gap {td_gap} expected {headed}"
    );
    assert!(
        (bt_gap - plain).abs() < 1e-9,
        "BT gap {bt_gap} expected {plain}"
    );
}

#[test]
fn yellow_step_badges_turn_dark_without_changing_the_theme() {
    let mut diagram = Diagram::new("t");
    let body = Tiles::new(vec![Tile::new("x")], None, None).unwrap_or_else(|err| panic!("{err}"));
    diagram
        .add(Panel::new("Plain").section(body.into()).step(1), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    assert_eq!(
        diagram
            .drawing_theme()
            .unwrap_or_else(|err| panic!("{err}"))
            .badge_fill,
        Theme::default().badge_fill
    );
    let body = Tiles::new(vec![Tile::new("y")], None, None).unwrap_or_else(|err| panic!("{err}"));
    diagram
        .add(
            Panel::new("Decision").section(body.into()).tone("accent"),
            300.0,
            0.0,
        )
        .unwrap_or_else(|err| panic!("{err}"));
    assert_eq!(
        diagram
            .drawing_theme()
            .unwrap_or_else(|err| panic!("{err}"))
            .badge_fill
            .as_deref(),
        Theme::default().tones.get("dark").map(String::as_str)
    );
    assert_eq!(diagram.theme.badge_fill, Theme::default().badge_fill);
}

#[test]
fn resources_embed_icons_and_reject_bad_inputs() {
    let dir = scratch("icon");
    let icon = dir.join("icon.svg");
    std::fs::write(&icon, "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 64 64\"><circle cx=\"32\" cy=\"32\" r=\"28\"/></svg>").unwrap_or_else(|err| panic!("{err}"));
    let mut diagram = Diagram::new("Resources");
    let left = diagram
        .add(
            Resource::new(
                "Long extractor label",
                Some(icon.to_string_lossy().into_owned()),
                Some("AWS Lambda".to_owned()),
                64.0,
                180.0,
                None,
                None,
            )
            .unwrap_or_else(|err| panic!("{err}")),
            0.0,
            0.0,
        )
        .unwrap_or_else(|err| panic!("{err}"));
    let right = diagram
        .right_of(
            &left,
            Resource::new(
                "Bucket",
                Some(icon.to_string_lossy().into_owned()),
                None,
                64.0,
                180.0,
                None,
                None,
            )
            .unwrap_or_else(|err| panic!("{err}")),
            None,
            "top",
            None,
            None,
        )
        .unwrap_or_else(|err| panic!("{err}"));
    diagram
        .link(&left, &right, LinkSpec::default())
        .unwrap_or_else(|err| panic!("{err}"));
    let report = diagram.render().unwrap_or_else(|err| panic!("{err}"));
    assert!(report.problems.is_empty(), "{:?}", report.problems);
    assert_eq!(report.svg.matches("<image").count(), 2);
    assert!(report.svg.contains("data:image/svg+xml;base64,"));
    assert!(report.svg.contains("width=\"64\""));
    let span = left.w + 64.0;
    let mid = span / 2.0;
    assert_eq!(
        crate::fmt(diagram.links[0].start_pt.0),
        crate::fmt(left.x + mid)
    );
    let text = diagram.describe();
    assert!(!text.contains("States shown: Live"), "{text}");
    assert!(text.contains("Long extractor label (AWS Lambda)"), "{text}");
    let missing = Resource::new(
        "Extractor",
        Some("missing-cloud-icon.svg".to_owned()),
        None,
        64.0,
        180.0,
        None,
        None,
    )
    .expect_err("missing");
    assert!(
        missing.to_string().contains("Extractor") && missing.to_string().contains("icon"),
        "{missing}"
    );
    for (size, width, border) in [
        (0.0, 180.0, None),
        (64.0, -1.0, None),
        (f64::NAN, 180.0, None),
    ] {
        assert!(Resource::new("Extractor", None, None, size, width, border, None).is_err());
    }
    assert!(
        Resource::new(
            "Extractor",
            None,
            None,
            64.0,
            180.0,
            Some("dahsed".to_owned()),
            None
        )
        .is_err()
    );
    std::fs::remove_dir_all(dir).unwrap_or_else(|err| panic!("{err}"));
}

#[test]
fn resource_borders_do_not_invent_state_and_lanes_miss_labels() {
    for style in [None, Some("solid"), Some("dashed"), Some("dotted")] {
        let mut diagram = Diagram::new("Framing");
        diagram
            .add(
                Resource::new(
                    "Compute",
                    None,
                    None,
                    64.0,
                    180.0,
                    style.map(str::to_owned),
                    None,
                )
                .unwrap_or_else(|err| panic!("{err}")),
                0.0,
                0.0,
            )
            .unwrap_or_else(|err| panic!("{err}"));
        let report = diagram.render().unwrap_or_else(|err| panic!("{err}"));
        assert!(report.problems.is_empty(), "{:?}", report.problems);
        assert!(!diagram.describe().contains("States shown:"));
        let dashed = matches!(style, Some("dashed" | "dotted"));
        assert_eq!(report.svg.contains("stroke-dasharray"), dashed, "{style:?}");
    }
    let mut etl = crate::examples::aws_etl().unwrap_or_else(|err| panic!("{err}"));
    etl.render().unwrap_or_else(|err| panic!("{err}"));
    let line = etl
        .links
        .iter()
        .find(|line| line.label.as_deref() == Some("after extraction"))
        .expect("lane");
    let node = &etl.nodes[line.a];
    let image_bottom = node.placed.y + etl.theme.pad + 64.0;
    assert!(line.samples.iter().all(|point| !(node.placed.x < point.0
        && point.0 < node.placed.right()
        && image_bottom < point.1
        && point.1 < node.placed.bottom())));
}

#[test]
fn enclosures_measure_nest_and_keep_unrelated_overlap() {
    for lid in [0.0, 14.0] {
        let theme = Theme {
            lid,
            ..Theme::default()
        };
        let mut diagram = Diagram::new("Containers").theme(theme);
        let bucket = diagram
            .add(resource("Bucket"), 0.0, 0.0)
            .unwrap_or_else(|err| panic!("{err}"));
        let mut inner_opts = opts("solid", 24.0, "panel", "accent");
        inner_opts.sub = Some("A measured subtitle".to_owned());
        let inner = diagram
            .enclosure(
                "An intentionally long resource section heading",
                &[Enclosed::Placed(bucket.clone())],
                inner_opts,
            )
            .unwrap_or_else(|err| panic!("{err}"));
        let mut outer_opts = opts("solid", 24.0, "panel", "default");
        outer_opts.fill = Some("#FFF9E8".to_owned());
        let outer = diagram
            .enclosure("Cloud account", &[Enclosed::Group(inner)], outer_opts)
            .unwrap_or_else(|err| panic!("{err}"));
        let report = diagram.render().unwrap_or_else(|err| panic!("{err}"));
        assert!(report.problems.is_empty(), "{lid} {:?}", report.problems);
        let (_x, y, _w, h) = diagram.group_title_box(inner.0);
        assert_eq!(h, lid + diagram.theme.header_h_sub);
        assert!(y + h + diagram.groups[inner.0].pad <= bucket.y);
        let (ox, _oy, ow, _oh) = diagram.groups[outer.0].rect;
        let (ix, _iy, iw, _ih) = diagram.group_title_box(inner.0);
        assert!(ix + iw <= ox + ow);
        assert!(diagram.groups[outer.0].rect.1 < diagram.groups[inner.0].rect.1);
        assert!(diagram.describe().contains("A measured subtitle"));
        let accent = diagram
            .theme
            .tone("accent")
            .unwrap_or_else(|err| panic!("{err}"));
        assert_eq!(report.svg.contains(&shade(&accent, 0.16)), lid != 0.0);
        assert!(!diagram.describe().contains("States shown:"));
    }

    for (border, dash) in [
        ("solid", None),
        ("dashed", Some("5 3.5")),
        ("dotted", Some("0.1 3.4")),
    ] {
        let mut diagram = Diagram::new("Frame");
        let node = diagram
            .add(resource("Compute"), 0.0, 0.0)
            .unwrap_or_else(|err| panic!("{err}"));
        diagram
            .enclosure(
                "Dark section",
                &[Enclosed::Placed(node)],
                opts(border, 24.0, "panel", "dark"),
            )
            .unwrap_or_else(|err| panic!("{err}"));
        let report = diagram.render().unwrap_or_else(|err| panic!("{err}"));
        assert!(report.problems.is_empty(), "{border} {:?}", report.problems);
        let at = report
            .svg
            .find("<title>Dark section</title>")
            .unwrap_or_else(|| panic!("{}", report.svg));
        let start = report.svg[..at].rfind("<path").unwrap_or(0);
        assert!(
            report.svg[start..at]
                .contains(&format!("fill=\"{}\"", diagram.theme.header_text_on_dark)),
            "{border}"
        );
        match dash {
            Some(dash) => assert!(
                report.svg.contains(&format!("stroke-dasharray=\"{dash}\"")),
                "{border}"
            ),
            None => assert!(
                !report.svg.contains("stroke-dasharray=\"5 3.5\"")
                    && !report.svg.contains("stroke-dasharray=\"0.1 3.4\"")
            ),
        }
    }
}

#[test]
fn nested_titles_fit_and_bad_members_are_rejected() {
    let mut diagram = Diagram::new("Nested");
    let left = diagram
        .add(resource("Extractor"), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let right = diagram
        .right_of(&left, resource("Database"), Some(160.0), "top", None, None)
        .unwrap_or_else(|err| panic!("{err}"));
    let mut inner_opts = opts("dotted", 24.0, "outline", "default");
    inner_opts.fill = Some("#F1F2F3".to_owned());
    let inner = diagram
        .enclosure("Private subnet", &[Enclosed::Placed(left)], inner_opts)
        .unwrap_or_else(|err| panic!("{err}"));
    let mut outer_opts = opts("dashed", 24.0, "outline", "default");
    outer_opts.fill = Some("#FAFBFC".to_owned());
    let outer = diagram
        .enclosure(
            "AWS account",
            &[Enclosed::Group(inner), Enclosed::Placed(right)],
            outer_opts,
        )
        .unwrap_or_else(|err| panic!("{err}"));
    let report = diagram.render().unwrap_or_else(|err| panic!("{err}"));
    assert!(report.problems.is_empty(), "{:?}", report.problems);
    assert!(
        report.svg.find("fill=\"#FAFBFC\"").unwrap_or(usize::MAX)
            < report.svg.find("fill=\"#F1F2F3\"").unwrap_or(0)
    );
    assert!(diagram.groups[outer.0].rect.0 < diagram.groups[inner.0].rect.0);
    assert!(diagram.groups[outer.0].rect.1 < diagram.groups[inner.0].rect.1);
    assert!(report.svg.contains("stroke-dasharray=\"0.1 3.4\""));
    assert!(report.svg.contains("stroke-dasharray=\"5 3.5\""));
    assert!(diagram.describe().contains("Private subnet"));
}

#[test]
fn a_long_enclosure_title_stays_inside_the_group() {
    let mut solid = Diagram::new("Enclosure");
    let node = solid
        .add(resource("S3"), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let group = solid
        .enclosure(
            "A deliberately long descriptive cloud account boundary",
            &[Enclosed::Placed(node)],
            opts("solid", 24.0, "outline", "default"),
        )
        .unwrap_or_else(|err| panic!("{err}"));
    let report = solid.render().unwrap_or_else(|err| panic!("{err}"));
    assert!(report.problems.is_empty(), "{:?}", report.problems);
    let (bx, _, bw, _) = solid.group_title_box(group.0);
    let (gx, _, gw, _) = solid.groups[group.0].rect;
    assert!(bx + bw <= gx + gw);
    assert!(!report.svg.contains("stroke-dasharray"));
}

#[test]
fn enclosures_reject_bad_members_borders_pads_and_tones() {
    let mut validation = Diagram::new("Validation");
    let err = validation
        .enclosure("Account", &[], opts("dashed", 24.0, "outline", "default"))
        .expect_err("empty");
    assert_ne!(err.to_string(), "");
    let mut other = Diagram::new("Other");
    let foreign = other
        .add(resource("Foreign"), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    assert!(
        validation
            .enclosure(
                "Account",
                &[Enclosed::Placed(foreign)],
                opts("dashed", 24.0, "outline", "default")
            )
            .is_err()
    );
    let node = validation
        .add(resource("Node"), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    assert!(
        validation
            .enclosure(
                "Account",
                &[Enclosed::Placed(node.clone())],
                opts("dahsed", 24.0, "outline", "default")
            )
            .is_err()
    );
    assert!(
        validation
            .enclosure(
                "Account",
                &[Enclosed::Placed(node.clone())],
                opts("dashed", -1.0, "outline", "default")
            )
            .is_err()
    );
    assert!(
        validation
            .enclosure(
                "Account",
                &[Enclosed::Placed(node.clone())],
                opts("dashed", f64::INFINITY, "outline", "default")
            )
            .is_err()
    );
    assert!(
        validation
            .enclosure(
                "Account",
                &[Enclosed::Placed(node.clone())],
                opts("dashed", 24.0, "pannel", "default")
            )
            .is_err()
    );
    assert!(
        validation
            .enclosure(
                "Account",
                &[Enclosed::Placed(node)],
                opts("dashed", 24.0, "outline", "missing-tone")
            )
            .is_err()
    );
}

#[test]
fn an_enclosure_names_the_node_it_overlaps() {
    let mut overlap = Diagram::new("Overlap");
    let a = overlap
        .add(resource("A"), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    overlap
        .add(resource("Unrelated"), a.right() + 18.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    overlap
        .enclosure(
            "Boundary",
            &[Enclosed::Placed(a)],
            opts("dashed", 50.0, "outline", "default"),
        )
        .unwrap_or_else(|err| panic!("{err}"));
    let problems = overlap
        .render()
        .unwrap_or_else(|err| panic!("{err}"))
        .problems;
    assert!(
        problems
            .iter()
            .any(|problem| problem.contains("overlaps 'Unrelated'")),
        "{problems:?}"
    );
}

#[test]
fn link_dashes_are_independent_of_planned_state() {
    let mut theme = Theme::default();
    theme
        .link_labels
        .insert("control".to_owned(), "Orchestration".to_owned());
    let mut diagram = Diagram::new("Control").theme(theme);
    let a = diagram
        .add(resource("MWAA"), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let b = diagram
        .right_of(&a, resource("Lambda"), None, "top", None, None)
        .unwrap_or_else(|err| panic!("{err}"));
    diagram
        .link(&a, &b, LinkSpec::default().kind("control").dash("dashed"))
        .unwrap_or_else(|err| panic!("{err}"));
    let report = diagram.render().unwrap_or_else(|err| panic!("{err}"));
    assert!(report.problems.is_empty(), "{:?}", report.problems);
    assert!(report.svg.contains("stroke-dasharray=\"5 3.5\""));
    let text = diagram.describe();
    assert!(
        text.to_ascii_lowercase().contains("orchestration"),
        "{text}"
    );
    assert!(!text.to_ascii_lowercase().contains("planned"), "{text}");
    assert!(text.contains("Dashed lines: orchestration"), "{text}");
    let err = diagram
        .link(&a, &b, LinkSpec::default().kind("control").dash("dahsed"))
        .expect_err("dash");
    assert!(err.to_string().contains("dash"), "{err}");

    let spec = json!({"title": "Dash", "columns": [[{"id": "a", "title": "A"}], [{"id": "b", "title": "B"}]], "links": [{"from": "a", "to": "b", "dash": "dashed"}]});
    let report = from_spec(&spec)
        .unwrap_or_else(|err| panic!("{err}"))
        .render_owned();
    assert!(report.problems.is_empty(), "{:?}", report.problems);
    assert!(report.svg.contains("stroke-dasharray=\"5 3.5\""));
    let mut bad = spec;
    bad["links"][0]["dash"] = json!("typo");
    let err = failure(from_spec(&bad), "typo");
    assert!(err.contains("links[0]") && err.contains("dash"), "{err}");

    let mut theme = Theme::default();
    theme
        .link_labels
        .insert("flow".to_owned(), "Data".to_owned());
    let mut mixed = Diagram::new("Mixed").theme(theme);
    let a = mixed
        .add(resource("A"), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let b = mixed
        .right_of(&a, resource("B"), None, "top", None, None)
        .unwrap_or_else(|err| panic!("{err}"));
    let c = mixed
        .right_of(&b, resource("C"), None, "top", None, None)
        .unwrap_or_else(|err| panic!("{err}"));
    mixed
        .link(&a, &b, LinkSpec::default())
        .unwrap_or_else(|err| panic!("{err}"));
    mixed
        .link(&b, &c, LinkSpec::default().dash("dashed"))
        .unwrap_or_else(|err| panic!("{err}"));
    let report = mixed.render().unwrap_or_else(|err| panic!("{err}"));
    assert!(report.problems.is_empty(), "{:?}", report.problems);
    assert!(report.svg.contains("<title>Data (solid)</title>"));
    assert!(report.svg.contains("<title>Data (dashed)</title>"));

    let mut clear = Diagram::new("Transparent");
    let bucket = clear
        .add(resource("Bucket"), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let mut inner = opts("dashed", 24.0, "outline", "default");
    inner.fill = Some("#EFEFEF".to_owned());
    let inner = clear
        .enclosure("Storage", &[Enclosed::Placed(bucket)], inner)
        .unwrap_or_else(|err| panic!("{err}"));
    let mut outer = opts("dashed", 24.0, "outline", "default");
    outer.fill = Some("none".to_owned());
    clear
        .enclosure("Account", &[Enclosed::Group(inner)], outer)
        .unwrap_or_else(|err| panic!("{err}"));
    let report = clear.render().unwrap_or_else(|err| panic!("{err}"));
    assert!(report.problems.is_empty(), "{:?}", report.problems);
    assert!(report.svg.contains("fill=\"none\" stroke="));
    assert!(report.svg.contains("fill=\"#EFEFEF\""));
}

#[test]
fn templates_match_the_standard_and_json_resources() {
    let mut etl = crate::examples::aws_etl().unwrap_or_else(|err| panic!("{err}"));
    etl.render().unwrap_or_else(|err| panic!("{err}"));
    assert_eq!(etl.groups.len(), 7);
    assert!(etl.groups.iter().all(|group| group.style == "panel"));
    assert_ne!(etl.theme.paper, "#FFFFFF");
    for line in &etl.links {
        for index in 0..etl.groups.len() {
            let (x, y, w, h) = etl.group_title_box(index);
            let hit = line
                .samples
                .iter()
                .any(|point| x < point.0 && point.0 < x + w && y < point.1 && point.1 < y + h);
            assert!(
                !hit,
                "{} -> {} crosses {}",
                etl.nodes[line.a].placed.name,
                etl.nodes[line.b].placed.name,
                etl.groups[index].label
            );
        }
    }
    let names: std::collections::BTreeSet<_> =
        etl.placed().map(|placed| placed.name.clone()).collect();
    assert_eq!(
        names,
        [
            "api",
            "athena",
            "catalog",
            "curated",
            "dashboards",
            "database",
            "glue",
            "mwaa",
            "raw",
            "saas"
        ]
        .into_iter()
        .map(str::to_owned)
        .collect()
    );
    let edges: std::collections::BTreeSet<_> = etl
        .links
        .iter()
        .map(|line| {
            (
                etl.nodes[line.a].placed.name.clone(),
                etl.nodes[line.b].placed.name.clone(),
            )
        })
        .collect();
    for key in ["api", "saas", "database"] {
        assert!(edges.contains(&(String::from("mwaa"), key.to_owned())));
        assert!(edges.contains(&(key.to_owned(), String::from("raw"))));
    }
    for border in ["solid", "dashed", "dotted"] {
        for group in &mut etl.groups {
            group.border = border.to_owned();
        }
        assert!(
            etl.render()
                .unwrap_or_else(|err| panic!("{err}"))
                .problems
                .is_empty(),
            "{border}"
        );
    }
}

#[test]
fn the_template_catalog_lists_the_files_on_disk() {
    let templates = crate::catalog::template_dir();
    let readme = templates.join("README.md");
    let rows = crate::catalog::table(Some(&readme)).unwrap_or_else(|err| panic!("{err}"));
    let files = std::fs::read_dir(&templates)
        .unwrap_or_else(|err| panic!("{err}"))
        .filter_map(|entry| {
            let path = entry.ok()?.path();
            let name = path.file_name()?.to_string_lossy().into_owned();
            matches!(
                path.extension().and_then(|ext| ext.to_str()),
                Some("json" | "mmd")
            )
            .then_some(name)
        })
        .collect::<std::collections::BTreeSet<_>>();
    let listed: std::collections::BTreeSet<_> = rows.iter().map(|(name, _)| name.clone()).collect();
    assert_eq!(listed, files);
    assert!(
        std::fs::read_dir(&templates)
            .unwrap_or_else(|err| panic!("{err}"))
            .flatten()
            .all(|entry| entry.path().extension().and_then(|ext| ext.to_str()) != Some("py"))
    );
    for (name, purpose) in &rows {
        assert!(
            name.chars()
                .all(|ch| ch.is_ascii_lowercase() || ch.is_ascii_digit() || ch == '_' || ch == '.'),
            "{name}"
        );
        let ext = Path::new(name)
            .extension()
            .and_then(|ext| ext.to_str())
            .unwrap_or("");
        assert!(
            ext.eq_ignore_ascii_case("json") || ext.eq_ignore_ascii_case("mmd"),
            "{name}"
        );
        assert!(!purpose.is_empty(), "{name}");
    }
    let credits = std::fs::read_to_string(templates.join("assets/README.md"))
        .unwrap_or_else(|err| panic!("{err}"));
    for entry in std::fs::read_dir(templates.join("assets"))
        .unwrap_or_else(|err| panic!("{err}"))
        .flatten()
    {
        if entry.path().is_dir() {
            let name = entry.file_name().to_string_lossy().into_owned();
            assert!(
                credits.replace('\r', "").contains(&format!("## {name}\n")),
                "{name}"
            );
        }
    }
    assert_eq!(
        templates
            .canonicalize()
            .unwrap_or_else(|err| panic!("{err}")),
        bundled("templates")
            .canonicalize()
            .unwrap_or_else(|err| panic!("{err}"))
    );
    for name in [
        "email_delivery.json",
        "release_cycle.json",
        "signup_flow.mmd",
    ] {
        if let Some(published) = workspace(&format!("examples/{name}")) {
            let left = std::fs::read(bundled(&format!("examples/{name}")))
                .unwrap_or_else(|err| panic!("{err}"));
            let right = std::fs::read(published).unwrap_or_else(|err| panic!("{err}"));
            assert_eq!(left, right, "{name}");
        }
    }
    let names = crate::catalog::names().unwrap_or_else(|err| panic!("{err}"));
    assert!(names.iter().any(|name| name == "azure_web_app"));
    assert!(
        crate::catalog::read("aws_etl")
            .unwrap_or_else(|err| panic!("{err}"))
            .trim_start()
            .starts_with('{')
    );
    assert!(crate::catalog::embedded("README.md").is_some());
    assert!(crate::catalog::embedded("assets/aws/s3.svg").is_some());
    assert!(crate::catalog::embedded("../Cargo.toml").is_none());
    let err = crate::catalog::path("nope").expect_err("missing template");
    assert!(
        err.contains("no template named 'nope'; templates: aws_etl"),
        "{err}"
    );
}

#[test]
fn page_template_matches_the_python_copy() {
    // The crate carries its own copy of page.html so `cargo package` includes it.
    let Some(shared) = workspace("src/open_diagram/page.html") else {
        return;
    };
    let shared = std::fs::read_to_string(shared).unwrap_or_else(|err| panic!("{err}"));
    assert!(
        crate::page::TEMPLATE == shared,
        "rust/crates/open-diagram/page.html differs from src/open_diagram/page.html; copy it"
    );
}

#[test]
fn page_names_each_part() {
    let mut d = Diagram::new("Shop <checkout>");
    let orders = Panel::new("Orders")
        .section(Tile::new("Cart").status("planned").into())
        .subtitle("Takes \"orders\"")
        .step(2)
        .status("building")
        .footer("Owner: shop team");
    let a = d
        .add(orders, 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let b = d
        .right_of(
            &a,
            Tile::new("Payments").subtitle("Card and bank"),
            None,
            "top",
            None,
            None,
        )
        .unwrap_or_else(|err| panic!("{err}"));
    d.link(&a, &b, LinkSpec::default().label("pay"))
        .unwrap_or_else(|err| panic!("{err}"));
    let page = d.render_html().unwrap_or_else(|err| panic!("{err}"));
    assert!(!page.contains("<!--od:"));
    assert!(page.contains("<title>Shop &lt;checkout&gt;</title>"));
    assert!(page.contains(
        "aria-label=\"Orders\" data-detail=\"Step 2, being built&#10;Takes &quot;orders&quot;&#10;Cart (planned)&#10;Owner: shop team\""
    ));
    assert!(
        page.contains("data-from=\"od-b1\" data-to=\"od-b2\" data-detail=\"Data flows today\"")
    );
    assert!(page.contains("<g class=\"od-label\" data-link=\"od-l1\">"));
    assert!(page.contains("data-filter=\"planned\" aria-pressed=\"false\">Planned</button>"));
    let plain = d.render().unwrap_or_else(|err| panic!("{err}")).svg;
    assert!(!plain.contains("od-"), "the plain SVG carries no tags");
}

#[test]
fn bundled_templates_match_the_python_copies() {
    // The crate carries its own copy of the JSON templates so `cargo package` includes them.
    // Inside the repository, each copy must equal the one the Python package ships in templates/.
    if workspace("templates").is_none() {
        return;
    }
    for entry in std::fs::read_dir(bundled("templates"))
        .unwrap_or_else(|err| panic!("{err}"))
        .flatten()
    {
        let path = entry.path();
        if path.extension().and_then(|ext| ext.to_str()) != Some("json") {
            continue;
        }
        let name = path.file_name().unwrap_or_default().to_string_lossy();
        let shared = workspace(&format!("templates/{name}"))
            .unwrap_or_else(|| panic!("templates/{name} is missing beside the Python package"));
        let left = std::fs::read(&path).unwrap_or_else(|err| panic!("{err}"));
        let right = std::fs::read(shared).unwrap_or_else(|err| panic!("{err}"));
        assert_eq!(left, right, "templates/{name}");
    }
}

#[test]
fn bundled_json_templates_render_inside_the_limits() {
    let templates = crate::catalog::template_dir();
    for entry in std::fs::read_dir(&templates)
        .unwrap_or_else(|err| panic!("{err}"))
        .flatten()
    {
        let path = entry.path();
        if path.extension().and_then(|ext| ext.to_str()) != Some("json") {
            continue;
        }
        let mut diagram = load_spec(&path).unwrap_or_else(|err| panic!("{err}"));
        let report = diagram.render().unwrap_or_else(|err| panic!("{err}"));
        assert!(
            report.problems.is_empty(),
            "{} {:?}",
            path.display(),
            report.problems
        );
        assert!(report.min_text.unwrap_or(0.0) >= 10.0);
        assert!(report.width <= 2000.0, "{}", report.width);
        assert!(report.height <= 1400.0, "{}", report.height);
        assert!(report.svg.contains("data:"));
        for node in &diagram.nodes {
            if let Block::Resource(resource) = &node.block
                && resource.icon.is_some()
            {
                assert!(
                    resource.sub.is_some(),
                    "{} needs its service name",
                    resource.label
                );
            }
        }
        if let Some(images) = workspace("docs/images") {
            let preview = images.join(format!(
                "{}.png",
                path.file_stem().unwrap_or_default().to_string_lossy()
            ));
            assert!(preview.is_file(), "{}", preview.display());
        }
    }
}

#[test]
fn json_resources_name_mistakes_and_refuse_paths_outside_icon_folders() {
    let spec = json!({
        "title": "Resources from JSON",
        "resources": [
            {"id": "fn", "label": "Worker", "sub": "AWS Lambda", "icon": "aws/lambda", "x": 0, "y": 0},
            {"id": "db", "label": "Records", "sub": "Amazon RDS", "icon": "aws/rds", "x": 300, "y": 0}
        ],
        "enclosures": [
            {"id": "data", "label": "Data subnet", "members": ["db"], "border": "dotted"},
            {"id": "net", "label": "Network", "members": ["fn", "data"], "border": "solid", "pad": 32}
        ],
        "links": [{"from": "fn", "to": "db", "label": "SQL", "dash": "dashed"}]
    });
    let mut diagram = from_spec(&spec).unwrap_or_else(|err| panic!("{err}"));
    let report = diagram.render().unwrap_or_else(|err| panic!("{err}"));
    assert!(report.problems.is_empty(), "{:?}", report.problems);
    assert_eq!(
        diagram
            .groups
            .iter()
            .map(|group| group.label.as_str())
            .collect::<Vec<_>>(),
        vec!["Data subnet", "Network"]
    );
    assert_eq!(report.svg.matches("<image").count(), 2);
    assert!(diagram.describe().contains("Worker (AWS Lambda)"));
}

#[test]
fn json_resources_name_the_mistake() {
    let spec = json!({
        "title": "Resources from JSON",
        "resources": [
            {"id": "fn", "label": "Worker", "sub": "AWS Lambda", "icon": "aws/lambda", "x": 0, "y": 0},
            {"id": "db", "label": "Records", "sub": "Amazon RDS", "icon": "aws/rds", "x": 300, "y": 0}
        ],
        "enclosures": [
            {"id": "data", "label": "Data subnet", "members": ["db"], "border": "dotted"},
            {"id": "net", "label": "Network", "members": ["fn", "data"], "border": "solid", "pad": 32}
        ],
        "links": [{"from": "fn", "to": "db", "label": "SQL", "dash": "dashed"}]
    });
    let cases: Vec<(Value, &str)> = vec![
        (
            json!({"title": "t", "resources": spec["resources"].clone(), "enclosures": [{"label": "Net", "members": ["fn", "data"]}, {"id": "data", "label": "D", "members": ["db"]}], "links": []}),
            "enclosures[0].members: enclosure 'data' is listed after this one",
        ),
        (
            json!({"title": "t", "resources": spec["resources"].clone(), "enclosures": [{"label": "Net", "members": ["ghost"]}], "links": []}),
            "no resource",
        ),
        (
            json!({"title": "t", "resources": [{"id": "a", "label": "A", "x": 0, "y": 0}, {"id": "a", "label": "B", "x": 200, "y": 0}]}),
            "resources[1].id: 'a' is already used",
        ),
        (
            json!({"title": "t", "resources": [{"label": "A", "x": 0}]}),
            "resources[0]: missing required key 'y'",
        ),
        (
            json!({"title": "t", "resources": spec["resources"].clone(), "columns": [[{"title": "P"}]]}),
            "not with 'columns'",
        ),
        (
            json!({"title": "t", "resources": spec["resources"].clone(), "enclosures": [{"label": "Net", "members": ["fn"], "border": "wavy"}]}),
            "border",
        ),
        (
            json!({"title": "t", "resources": [{"label": "A", "icon": "aws/nope", "x": 0, "y": 0}]}),
            "no icon named 'aws/nope'",
        ),
    ];
    for (spec, words) in cases {
        let err = failure(from_spec(&spec), words);
        assert!(err.contains(words), "{words} missing from {err}");
        if words.contains("aws/nope") {
            assert!(err.contains("aws/lambda"), "{err}");
        }
        if words == "no resource" {
            assert!(err.contains("'ghost'"), "{err}");
        }
        if words == "border" {
            assert!(err.contains("enclosures[0]"), "{err}");
        }
    }
}

#[test]
fn json_resources_refuse_icons_outside_the_folder() {
    let dir = scratch("outside");
    let secret = dir.join("secret.svg");
    std::fs::write(&secret, "<svg xmlns=\"http://www.w3.org/2000/svg\"/>")
        .unwrap_or_else(|err| panic!("{err}"));
    let folder = dir.join("icons");
    std::fs::create_dir_all(folder.join("own")).unwrap_or_else(|err| panic!("{err}"));
    std::fs::write(
        folder.join("own").join("box.svg"),
        "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 8 8\"/>",
    )
    .unwrap_or_else(|err| panic!("{err}"));
    for name in [
        secret.to_string_lossy().into_owned(),
        "../secret".to_owned(),
        "own/../../secret".to_owned(),
        "C:/secret".to_owned(),
        "own//box".to_owned(),
    ] {
        let spec =
            json!({"title": "t", "resources": [{"label": "A", "icon": name, "x": 0, "y": 0}]});
        assert!(
            from_spec_with(&spec, Some(std::slice::from_ref(&folder))).is_err(),
            "{name}"
        );
    }
    let spec = json!({"title": "t", "resources": [{"label": "A", "sub": "Mine", "icon": "own/box", "x": 0, "y": 0}]});
    assert_clean(
        &from_spec_with(&spec, Some(std::slice::from_ref(&folder)))
            .unwrap_or_else(|err| panic!("{err}"))
            .render_owned()
            .problems,
    );

    let beside = scratch("beside");
    std::fs::write(
        beside.join("mine.svg"),
        "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 8 8\"/>",
    )
    .unwrap_or_else(|err| panic!("{err}"));
    let file = beside.join("d.json");
    let body = serde_json::to_string(&json!({
        "title": "Tiles",
        "columns": [[{
            "title": "Store",
            "tiles": [
                {"label": "Bucket", "icon": "aws/s3"},
                {"label": "Mine", "icon": "mine"}
            ]
        }]]
    }))
    .unwrap_or_else(|err| panic!("{err}"));
    std::fs::write(&file, body).unwrap_or_else(|err| panic!("{err}"));
    let mut diagram = load_spec(&file).unwrap_or_else(|err| panic!("{err}"));
    let report = diagram.render().unwrap_or_else(|err| panic!("{err}"));
    assert!(report.problems.is_empty(), "{:?}", report.problems);
    assert_eq!(report.svg.matches("<image").count(), 2);
    std::fs::remove_dir_all(dir).unwrap_or_else(|err| panic!("{err}"));
    std::fs::remove_dir_all(beside).unwrap_or_else(|err| panic!("{err}"));
}

#[test]
fn missing_chrome_does_not_pretend_a_png_was_written() {
    let dir = scratch("png");
    let svg = dir.join("blank.svg");
    std::fs::write(
        &svg,
        "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"10\" height=\"10\"></svg>",
    )
    .unwrap_or_else(|err| panic!("{err}"));
    let png = dir.join("blank.png");
    assert_eq!(
        crate::svg_to_png(
            &svg,
            &png,
            10.0,
            10.0,
            2.0,
            Some(Path::new("missing-chrome-binary"))
        ),
        Err(crate::PngError::Failed)
    );
    assert!(!png.is_file());
    std::fs::write(&png, b"stale").unwrap_or_else(|err| panic!("{err}"));
    assert_eq!(
        crate::svg_to_png(&svg, &png, 10.0, 10.0, 2.0, Some(Path::new("git"))),
        Err(crate::PngError::Failed)
    );
    assert_eq!(
        std::fs::read(&png).unwrap_or_else(|err| panic!("{err}")),
        b"stale"
    );
    std::fs::remove_dir_all(dir).unwrap_or_else(|err| panic!("{err}"));
}

#[test]
fn chrome_screenshots_an_svg_when_a_browser_exists() {
    let Some(chrome) = crate::find_chrome() else {
        return;
    };
    let dir = scratch("chrome");
    let svg = dir.join("box.svg");
    std::fs::write(&svg, "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"20\" height=\"10\"><rect width=\"20\" height=\"10\" fill=\"#000\"/></svg>").unwrap_or_else(|err| panic!("{err}"));
    let png = dir.join("box.png");
    crate::svg_to_png(&svg, &png, 20.0, 10.0, 1.0, Some(&chrome))
        .unwrap_or_else(|err| panic!("chrome failed: {} ({err})", chrome.display()));
    let bytes = std::fs::read(&png).unwrap_or_else(|err| panic!("{err}"));
    assert!(bytes.starts_with(b"\x89PNG"), "not a png");
    std::fs::remove_dir_all(dir).unwrap_or_else(|err| panic!("{err}"));
}

fn assert_right_angles(line: &super::Link) {
    assert!(!line.d.contains('C'), "{}", line.d);
    for pair in line.points.windows(2) {
        let (Some(a), Some(b)) = (pair.first(), pair.get(1)) else {
            continue;
        };
        assert!(
            (a.0 - b.0).abs() < 0.01 || (a.1 - b.1).abs() < 0.01,
            "{:?}",
            line.points
        );
    }
}

fn tiles(title: &str, labels: &[&str]) -> Block {
    let items = labels.iter().copied().map(Tile::new).collect::<Vec<_>>();
    let body = Tiles::new(items, None, None).unwrap_or_else(|err| panic!("{err}"));
    Panel::new(title).section(body.into()).into()
}

#[test]
fn row_links_follow_branches_and_respect_explicit_sides() -> Result<(), crate::DiagramError> {
    let mut diagram = Diagram::new("Stages");
    let rows = diagram.rows(
        vec![
            vec![panel("Start")],
            vec![panel("A"), panel("B"), panel("C")],
            vec![panel("End")],
        ],
        (12.0, 30.0),
        Some(60.0),
        Some(40.0),
        "center",
    )?;
    let [top, middle, bottom] = rows.as_slice() else {
        panic!("expected three rows")
    };
    let ([a], [left, mid, right], [b]) = (top.as_slice(), middle.as_slice(), bottom.as_slice())
    else {
        panic!("expected one, three and one panels");
    };
    assert!((left.x - 12.0).abs() < 1e-9);
    assert!((a.y - 30.0).abs() < 1e-9);
    assert!((mid.x - left.right() - 40.0).abs() < 1e-9);
    assert!((mid.y - a.bottom() - 60.0).abs() < 1e-9);
    assert!((mid.cx() - a.cx()).abs() < 1e-9);
    for branch in middle {
        diagram.link(a, branch, LinkSpec::default())?;
        diagram.link(branch, b, LinkSpec::default())?;
    }
    let report = diagram.render()?;
    assert_clean(&report.problems);
    assert!(
        diagram
            .links
            .iter()
            .all(|l| l.start == "bottom" && l.end == "top")
    );
    assert_eq!(report.svg, diagram.render()?.svg);
    diagram.link(right, mid, LinkSpec::default())?;
    diagram.link(b, right, LinkSpec::default())?;
    diagram.link(
        b,
        a,
        LinkSpec::default().start("left").end("left").via_x(-50.0),
    )?;
    let sides: Vec<_> = diagram
        .links
        .iter()
        .skip(6)
        .map(|l| (l.start.as_str(), l.end.as_str()))
        .collect();
    assert_eq!(
        sides,
        [("left", "right"), ("top", "bottom"), ("left", "left")]
    );
    Ok(())
}

#[test]
fn json_rows_align_columns_and_leave_room_for_side_labels() -> Result<(), crate::SpecError> {
    let mut diagram = from_spec(&json!({
        "title": "Stages", "routing": "avoid", "col_gap": 90,
        "rows": [[{"title":"A"},{"title":"B","width":264}], [{"title":"C","width":250},{"title":"D"}]],
        "links": [{"from":"A","to":"C"},{"from":"B","to":"D"},{"from":"C","to":"D","label":"File"},
                  {"from":"D","to":"B","lane":"right","label":"Try the download again"},
                  {"from":"C","to":"A","lane":"left"}]
    }))?;
    assert_clean(&diagram.render()?.problems);
    let ps: Vec<_> = diagram.placed().collect();
    let [a, b, c, e] = ps.as_slice() else {
        panic!("expected four panels")
    };
    assert!((a.w - 250.0).abs() < 1e-9 && (e.w - 264.0).abs() < 1e-9);
    assert!((a.cx() - c.cx()).abs() < 1e-9 && (b.cx() - e.cx()).abs() < 1e-9);
    assert!(
        diagram
            .links
            .iter()
            .any(|l| l.via_x.is_some_and(|x| x > b.right()))
    );
    assert!(
        diagram
            .links
            .iter()
            .any(|l| l.via_x.is_some_and(|x| x < a.x))
    );
    for (input, place) in [
        (json!({"title":"T","rows":[[]]}), "rows[0]"),
        (
            json!({"title":"T","rows":[[{"title":"A","x":1}]]}),
            "rows[0][0]",
        ),
        (
            json!({"title":"T","rows":[],"columns":[]}),
            "exactly one layout",
        ),
        (
            json!({"title":"T","rows":[{"title":"A"}],"valign":"east"}),
            "valign:",
        ),
        (
            json!({"title":"T","rows":[{"title":"A"}],"col_gap":"small"}),
            "col_gap:",
        ),
    ] {
        assert!(failure(from_spec(&input), place).contains(place));
    }
    Ok(())
}

#[test]
fn rows_preserve_fractional_widths_from_generated_json() -> Result<(), Box<dyn std::error::Error>> {
    // Rounding this input to 248.65 changes the last digit of the tile width in the SVG.
    let spec = serde_json::from_str(
        r#"{"title":"T","rows":[[{"title":"A","tiles":["x","y"]}],[{"title":"B","width":248.64999999999998}]]}"#,
    )?;
    let mut diagram = from_spec(&spec)?;
    assert!(diagram.render()?.svg.contains(r#"width="104.32""#));
    Ok(())
}

#[test]
fn avoid_routes_the_hub_around_the_first_two_hosts() -> Result<(), crate::DiagramError> {
    let mut diagram = Diagram::new("Hub").routing("avoid")?;
    let hub = diagram.add(panel("Hub"), 0.0, 0.0)?;
    let a = diagram.right_of(&hub, panel("Host 1"), Some(50.0), "center", None, None)?;
    let b = diagram.right_of(&a, panel("Host 2"), Some(50.0), "center", None, None)?;
    let c = diagram.below(&a, panel("Host 3"), None, "left", None, None)?;
    let e = diagram.below(&b, panel("Host 4"), None, "left", None, None)?;
    for host in [&a, &b, &c, &e] {
        diagram.link(&hub, host, LinkSpec::default().start("auto").end("auto"))?;
    }
    let report = diagram.render()?;
    assert_clean(&report.problems);
    assert_eq!(report.svg, diagram.render()?.svg);
    let [_, upper, _, lower] = diagram.links.as_slice() else {
        panic!("expected four links")
    };
    assert!(upper.points.iter().any(|p| p.1 < a.y));
    assert!(lower.points.iter().any(|p| p.1 > c.bottom()));
    for (i, line) in diagram.links.iter().enumerate() {
        assert_right_angles(line);
        assert!(!line.cross_ok);
        for other in diagram.links.iter().skip(i + 1) {
            assert_eq!(super::crossings(&line.points, &other.points), 0);
        }
    }
    Ok(())
}

#[test]
fn avoid_handles_vertical_skips_and_respects_manual_routes() -> Result<(), crate::SpecError> {
    let mut diagram = from_spec(&json!({
        "title":"Stages", "rows":[{"title":"A"},[{"title":"B"}],{"title":"C"}],
        "links":[{"from":"A","to":"C","routing":"avoid","label":"Skip"}]
    }))?;
    let report = diagram.render()?;
    assert_clean(&report.problems);
    assert!(report.width < 640.0 && report.width < report.height);
    let ps: Vec<_> = diagram.placed().cloned().collect();
    let [a, b, c] = ps.as_slice() else {
        panic!("expected three panels")
    };
    let [skip] = diagram.links.as_slice() else {
        panic!("expected one link")
    };
    assert_right_angles(skip);
    assert!(skip.points.iter().any(|pt| pt.0 < b.x || pt.0 > b.right()));
    diagram.link(a, c, LinkSpec::default().via_x(b.cx()).routing("avoid"))?;
    assert!(
        diagram
            .render()?
            .problems
            .iter()
            .any(|p| p.contains("crosses 'B'"))
    );
    Ok(())
}

fn orthogonal(title: &str) -> Diagram {
    Diagram::new(title)
        .routing("orthogonal")
        .unwrap_or_else(|err| panic!("{err}"))
}

fn fan() -> Diagram {
    fan_of(5)
}

fn fan_of(spokes: usize) -> Diagram {
    let mut diagram = orthogonal("t");
    let hub = diagram
        .add(
            tiles("Hub", &["One", "Two", "Three", "Four", "Five"]),
            0.0,
            520.0,
        )
        .unwrap_or_else(|err| panic!("{err}"));
    let mut targets = Vec::new();
    for index in 0..spokes {
        let y = crate::num::mul(crate::num::count(index), 130.0);
        targets.push(
            diagram
                .add(panel(&format!("Target {index}")), 380.0, y)
                .unwrap_or_else(|err| panic!("{err}")),
        );
    }
    let sink = diagram
        .add(panel("Sink"), 760.0, 120.0)
        .unwrap_or_else(|err| panic!("{err}"));
    for target in &targets {
        diagram
            .link(&hub, target, LinkSpec::default())
            .unwrap_or_else(|err| panic!("{err}"));
        diagram
            .link(target, &sink, LinkSpec::default())
            .unwrap_or_else(|err| panic!("{err}"));
    }
    diagram
}

#[test]
fn orthogonal_lines_meet_at_right_angles() {
    let mut diagram = fan();
    let hub = diagram
        .placed()
        .find(|placed| placed.name == "Hub")
        .cloned()
        .unwrap_or_else(|| panic!("hub"));
    let last = diagram
        .placed()
        .find(|placed| placed.name == "Target 4")
        .cloned()
        .unwrap_or_else(|| panic!("target"));
    let top = diagram
        .add(panel("Top"), 1100.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    diagram
        .link(
            &last,
            &top,
            LinkSpec::default().start("right").end("bottom"),
        )
        .unwrap_or_else(|err| panic!("{err}"));
    diagram
        .link(
            &hub,
            &top,
            LinkSpec::default().start("bottom").end("bottom"),
        )
        .unwrap_or_else(|err| panic!("{err}"));
    diagram.render().unwrap_or_else(|err| panic!("{err}"));
    for line in &diagram.links {
        assert_right_angles(line);
    }
}

#[test]
fn facing_blocks_get_a_straight_orthogonal_line() {
    let mut diagram = orthogonal("t");
    let alpha = diagram
        .add(tiles("Alpha", &["x", "y", "z"]), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let beta = diagram
        .right_of(&alpha, panel("Beta"), None, "center", None, None)
        .unwrap_or_else(|err| panic!("{err}"));
    diagram
        .link(&alpha, &beta, LinkSpec::default())
        .unwrap_or_else(|err| panic!("{err}"));
    let report = diagram.render().unwrap_or_else(|err| panic!("{err}"));
    assert_clean(&report.problems);
    let line = diagram.links.first().unwrap_or_else(|| panic!("line"));
    assert_eq!(line.points.len(), 2, "{:?}", line.points);
    let (Some(start), Some(end)) = (line.points.first(), line.points.get(1)) else {
        panic!("{:?}", line.points);
    };
    assert!((start.1 - end.1).abs() < 1e-9);
}

#[test]
fn lines_sharing_a_gap_get_separate_tracks_and_do_not_cross() {
    let mut diagram = fan();
    let report = diagram.render().unwrap_or_else(|err| panic!("{err}"));
    assert_clean(&report.problems);
    let hub = diagram
        .nodes
        .iter()
        .find(|node| node.placed.name == "Hub")
        .map_or_else(|| panic!("hub"), |node| node.placed.id);
    let out: Vec<_> = diagram
        .links
        .iter()
        .filter(|line| line.a == hub && line.points.len() == 4)
        .collect();
    assert!(out.len() >= 3, "{}", out.len());
    let mut xs: Vec<i64> = out
        .iter()
        .filter_map(|line| {
            line.points
                .get(1)
                .map(|point| crate::py_round(point.0 * 1000.0))
        })
        .collect();
    xs.sort_unstable();
    xs.dedup();
    assert_eq!(xs.len(), out.len());
    let mut total = 0_i64;
    for left in 0..diagram.links.len() {
        for right in (left + 1)..diagram.links.len() {
            let (Some(path_left), Some(path_right)) =
                (diagram.links.get(left), diagram.links.get(right))
            else {
                continue;
            };
            total += super::crossings(&path_left.points, &path_right.points);
        }
    }
    assert_eq!(total, 0);
    assert_tracks_between_stubs(&diagram);
}

fn assert_tracks_between_stubs(diagram: &Diagram) {
    for line in diagram.links.iter().filter(|line| line.track.is_some()) {
        let (Some(first), Some(turn), Some(last)) =
            (line.points.first(), line.points.get(1), line.points.last())
        else {
            continue;
        };
        let (low, high) = (first.0.min(last.0), first.0.max(last.0));
        assert!(
            turn.0 >= low + 16.0 - 1e-9 && turn.0 <= high - 16.0 + 1e-9,
            "{:?}",
            line.points
        );
    }
}

#[test]
fn seven_lines_sharing_a_gap_do_not_cross() {
    let mut diagram = fan_of(7);
    let report = diagram.render().unwrap_or_else(|err| panic!("{err}"));
    assert_clean(&report.problems);
    let mut total = 0_i64;
    for (left, path_left) in diagram.links.iter().enumerate() {
        for path_right in diagram.links.iter().skip(left + 1) {
            total += super::crossings(&path_left.points, &path_right.points);
        }
    }
    assert_eq!(total, 0);
    assert_tracks_between_stubs(&diagram);
}

#[test]
fn more_than_six_lines_in_a_gap_are_reordered_to_avoid_crossings() {
    let mut diagram = fan_of(7);
    diagram.render().unwrap_or_else(|err| panic!("{err}"));
    let hub = diagram
        .nodes
        .iter()
        .find(|node| node.placed.name == "Hub")
        .map_or_else(|| panic!("hub"), |node| node.placed.id);
    let mut rows: Vec<_> = (0..diagram.links.len())
        .filter(|&index| {
            diagram
                .links
                .get(index)
                .is_some_and(|line| line.a == hub && line.track.is_some_and(|track| track.0 == 0))
        })
        .filter_map(|index| diagram.track_row(index, 0, 1))
        .collect();
    assert_eq!(rows.len(), 7);
    rows.reverse();
    let spots = super::track_spots(&rows, rows.first().map_or(1.0, |row| row.travel));
    let order: Vec<usize> = (0..rows.len()).collect();
    let (start, _) = super::order_cost(&rows, &spots, 0, &order).unwrap_or_else(|| panic!("cost"));
    assert!(start > 0, "the reversed order should cross");
    let best = super::least_crossings(&rows, &spots, 0).unwrap_or_else(|| panic!("order"));
    let mut total = 0_i64;
    for (left, (_, path_left)) in best.iter().enumerate() {
        for (_, path_right) in best.iter().skip(left + 1) {
            total += super::crossings(path_left, path_right);
        }
    }
    assert_eq!(total, 0);
}

#[test]
fn an_orthogonal_picture_is_the_same_every_time() {
    let mut first = fan();
    let mut second = fan();
    let left = first.render().unwrap_or_else(|err| panic!("{err}"));
    let right = second.render().unwrap_or_else(|err| panic!("{err}"));
    assert_eq!(left.svg, right.svg);
}

#[test]
fn one_link_can_use_a_different_routing() {
    let mut diagram = Diagram::new("t");
    let alpha = diagram
        .add(panel("Alpha"), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let beta = diagram
        .add(panel("Beta"), 300.0, 120.0)
        .unwrap_or_else(|err| panic!("{err}"));
    diagram
        .link(&alpha, &beta, LinkSpec::default())
        .unwrap_or_else(|err| panic!("{err}"));
    diagram
        .link(&alpha, &beta, LinkSpec::default().routing("orthogonal"))
        .unwrap_or_else(|err| panic!("{err}"));
    diagram.render().unwrap_or_else(|err| panic!("{err}"));
    assert!(diagram.links[0].d.contains('C'), "{}", diagram.links[0].d);
    assert_right_angles(&diagram.links[1]);
}

#[test]
fn orthogonal_crossings_are_still_reported() {
    let mut diagram = orthogonal("t");
    let alpha = diagram
        .add(panel("Alpha"), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let beta = diagram
        .right_of(&alpha, panel("Beta"), None, "center", None, None)
        .unwrap_or_else(|err| panic!("{err}"));
    let gamma = diagram
        .right_of(&beta, panel("Gamma"), None, "center", None, None)
        .unwrap_or_else(|err| panic!("{err}"));
    diagram
        .link(&alpha, &gamma, LinkSpec::default())
        .unwrap_or_else(|err| panic!("{err}"));
    let problems = diagram
        .render()
        .unwrap_or_else(|err| panic!("{err}"))
        .problems;
    assert!(
        problems
            .iter()
            .any(|problem| problem.contains("crosses 'Beta'")),
        "{problems:?}"
    );
}

#[test]
fn unknown_routing_is_refused() {
    let err = match Diagram::new("t").routing("zigzag") {
        Ok(_) => panic!("zigzag routing was accepted"),
        Err(err) => err.to_string(),
    };
    assert_eq!(
        err,
        "unknown routing 'zigzag'; use curved, orthogonal or avoid"
    );
    let mut diagram = Diagram::new("t");
    let alpha = diagram
        .add(panel("A"), 0.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let beta = diagram
        .add(panel("B"), 300.0, 0.0)
        .unwrap_or_else(|err| panic!("{err}"));
    let err = diagram
        .link(&alpha, &beta, LinkSpec::default().routing("zigzag"))
        .expect_err("link")
        .to_string();
    assert_eq!(
        err,
        "unknown routing 'zigzag'; use curved, orthogonal or avoid"
    );
}

#[test]
fn json_routing_is_orthogonal_unless_a_link_overrides_it() {
    let spec = json!({
        "title": "t",
        "routing": "orthogonal",
        "columns": [
            [{"id": "a", "title": "A", "tiles": ["x"]}],
            [{"id": "b", "title": "B", "tiles": ["y"]}, {"id": "c", "title": "C", "tiles": ["z"]}]
        ],
        "links": [
            {"from": "a", "to": "b"},
            {"from": "a", "to": "c", "routing": "curved"}
        ]
    });
    let mut diagram = from_spec(&spec).unwrap_or_else(|err| panic!("{err}"));
    diagram.render().unwrap_or_else(|err| panic!("{err}"));
    assert_right_angles(&diagram.links[0]);
    assert!(diagram.links[1].d.contains('C'), "{}", diagram.links[1].d);
    let mut bad = spec.clone();
    bad["routing"] = json!("zigzag");
    let err = match from_spec(&bad) {
        Ok(_) => panic!("zigzag routing was accepted"),
        Err(err) => err.to_string(),
    };
    assert!(err.starts_with("routing:"), "{err}");
    let mut link = spec;
    link["routing"] = json!("curved");
    link["links"] = json!([{"from": "a", "to": "b", "routing": "zigzag"}]);
    let err = match from_spec(&link) {
        Ok(_) => panic!("zigzag link routing was accepted"),
        Err(err) => err.to_string(),
    };
    assert!(err.starts_with("links[0]:"), "{err}");
}

#[test]
fn mermaid_step_curve_means_right_angles() {
    let chart = "flowchart TD\n  A --> B & C\n";
    let curved = from_mermaid(chart, None, None).unwrap_or_else(|err| panic!("{err}"));
    assert_eq!(curved.routing, "curved");
    let init = format!("%%{{init: {{\"flowchart\": {{\"curve\": \"stepBefore\"}}}}}}%%\n{chart}");
    let stepped = from_mermaid(&init, None, None).unwrap_or_else(|err| panic!("{err}"));
    assert_eq!(stepped.routing, "orthogonal");
    let front = format!("---\nconfig:\n  flowchart:\n    curve: step\n---\n{chart}");
    let matter = from_mermaid(&front, None, None).unwrap_or_else(|err| panic!("{err}"));
    assert_eq!(matter.routing, "orthogonal");
    let forced = from_mermaid_with(chart, None, None, Some("orthogonal"))
        .unwrap_or_else(|err| panic!("{err}"));
    assert_eq!(forced.routing_style(), "orthogonal");
    let spread = format!("%%{{init: {{\n  \"flowchart\": {{\"curve\": \"step\"}}\n}}}}%%\n{chart}");
    let mut spread = from_mermaid(&spread, None, None).unwrap_or_else(|err| panic!("{err}"));
    assert_eq!(spread.routing_style(), "orthogonal");
    assert_eq!(spread.placed().count(), 3);
    assert_clean(
        &spread
            .render()
            .unwrap_or_else(|err| panic!("{err}"))
            .problems,
    );
    let mut drawn = from_mermaid(&init, None, None).unwrap_or_else(|err| panic!("{err}"));
    let report = drawn.render().unwrap_or_else(|err| panic!("{err}"));
    assert_clean(&report.problems);
    for line in &drawn.links {
        assert_right_angles(line);
    }
}
