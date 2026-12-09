//! The interactive page: one HTML file holding a tagged SVG and the small script in `page.html`.
//!
//! The script moves and zooms the picture through its viewBox and reads every name and line it shows from the tags
//! `Diagram::render_tagged` writes, so the page needs no other data. The Python version fills the same template.

#![expect(
    clippy::redundant_pub_crate,
    reason = "sibling modules use these items; pub would fail unreachable_pub because they are not the external API"
)]

use std::fmt::Write as _;

use crate::diagram::Diagram;
use crate::svg::{attr_text, xml_escape};

/// The page template; a copy of `src/open_diagram/page.html`, kept equal by a test.
pub(crate) const TEMPLATE: &str = include_str!("../page.html");

/// One button per state the boxes show, after "All"; none when the boxes show fewer than two states.
fn filters(diagram: &Diagram) -> String {
    let theme = &diagram.theme;
    let used: Vec<String> = diagram
        .nodes
        .iter()
        .flat_map(|node| crate::describe::states(diagram, &node.block))
        .collect();
    let keys: Vec<&String> = theme
        .statuses
        .keys()
        .filter(|key| used.contains(key))
        .collect();
    if keys.len() < 2 {
        return String::new();
    }
    let mut buttons =
        String::from("<button type=\"button\" data-filter=\"\" aria-pressed=\"true\">All</button>");
    for key in keys {
        let label = theme.statuses.get(key).map_or("", |st| st.label.as_str());
        write!(
            buttons,
            "<button type=\"button\" data-filter=\"{}\" aria-pressed=\"false\">{}</button>",
            attr_text(key),
            xml_escape(label)
        )
        .unwrap_or(());
    }
    buttons
}

/// Fill the template with the diagram's title, its state buttons and the tagged SVG.
pub(crate) fn page(diagram: &Diagram, svg: &str) -> String {
    TEMPLATE
        .replace("<!--od:title-->", &xml_escape(&diagram.title))
        .replacen("<!--od:filters-->", &filters(diagram), 1)
        .replacen("<!--od:svg-->", svg.trim_end_matches('\n'), 1)
}
