use crate::{Input, LIMIT, OFFSET, SCALE, endpoint, invalid};
use geometry::{Item, Rect, group_overlap, scan, unrelated};

type Bounds = (f64, f64, f64, f64);

fn rect(input: &mut Input<'_>) -> Rect {
    let x = input.integer("left");
    let y = input.integer("top");
    let l = endpoint(x);
    let t = endpoint(y);
    let r = endpoint(x + input.size("width"));
    let b = endpoint(y + input.size("height"));
    (l, t, r, b)
}

fn px(edge: u32) -> f64 {
    (edge as i64 - OFFSET) as f64 / SCALE as f64
}

fn bounds(r: Rect) -> Bounds {
    (px(r.0), px(r.1), px(r.2), px(r.3))
}

fn label(input: &mut Input<'_>) -> Bounds {
    let (x, y) = input.point();
    let (w, h) = input.point();
    if w <= 0.0 || h <= 0.0 {
        invalid("label size");
    }
    (x, y, x + w, y + h)
}

fn intersects(a: Bounds, b: Bounds) -> bool {
    a.0 < b.2 && b.0 < a.2 && a.1 < b.3 && b.1 < a.3
}

struct Group {
    area: Rect,
    title: Bounds,
}

pub fn check(input: &mut Input<'_>) {
    let minimum = input.bounded("minimum", 4294967295) as u32;
    let n = input.bounded("box count", LIMIT);
    if n == 0 {
        invalid("empty diagram");
    }
    let mut boxes = Vec::new();
    for i in 0..n {
        boxes.push((i, rect(input)));
    }
    let mut trace = Vec::new();
    scan(&boxes, minimum, &mut trace);
    for &(i, j, g, kind) in &trace {
        let distance = g as i64 - 4294967296;
        println!("pair {i} {j} {kind} {distance}");
    }

    let count = input.bounded("group count", LIMIT);
    let mut groups = Vec::new();
    for i in 0..count {
        let area = rect(input);
        let title = label(input);
        let mut member = vec![false; n];
        let size = input.bounded("member count", LIMIT);
        if size == 0 {
            invalid("empty group");
        }
        for _ in 0..size {
            member[input.bounded("member index", n - 1)] = true;
        }
        for &(j, r) in &boxes {
            if unrelated(member[j], area, r) {
                println!("unrelated {i} {j}");
            }
        }
        groups.push(Group { area, title });
    }
    for i in 0..count {
        for j in i + 1..count {
            if group_overlap(groups[i].area, groups[j].area) {
                println!("groups {i} {j}");
            }
        }
    }
    let links = input.bounded("link count", LIMIT * LIMIT);
    for i in 0..links {
        link(input, i, &boxes, &groups);
    }
}

// Routing and label placement come from the renderer. Check its actual
// samples, with the same two-pixel inset and the same explicit-route rule.
fn link(input: &mut Input<'_>, i: usize, boxes: &[Item], groups: &[Group]) {
    let a = input.bounded("source", boxes.len() - 1);
    let b = input.bounded("target", boxes.len() - 1);
    let via = input.bounded("explicit route", 1);
    let allowed = input.bounded("cross_ok", 1);
    let (sx, sy) = input.point();
    let (ex, ey) = input.point();
    let (x, y) = input.point();
    let (tx, ty) = input.point();
    let (dx, dy) = (tx - x, ty - y);
    if via == 0 {
        if sx * dx + sy * dy < 1.0 {
            println!("leaves {i} {a}");
        } else if ex * -dx + ey * -dy < 1.0 {
            println!("enters {i} {b}");
        }
    }
    let count = input.bounded("sample count", 1048576);
    let mut samples = Vec::new();
    for _ in 0..count {
        samples.push(input.point());
    }
    if allowed == 0 {
        for &(j, r) in boxes {
            if j == a || j == b {
                continue;
            }
            let (l, t, right, bottom) = bounds(r);
            for &(u, v) in &samples {
                if l + 2.0 < u && u < right - 2.0 && t + 2.0 < v && v < bottom - 2.0 {
                    println!("crosses {i} {j}");
                    break;
                }
            }
        }
    }
    if input.bounded("has label", 1) == 1 {
        let area = label(input);
        for &(j, r) in boxes {
            if intersects(area, bounds(r)) {
                println!("label {i} {j}");
            }
        }
        for (j, group) in groups.iter().enumerate() {
            if intersects(area, group.title) {
                println!("title {i} {j}");
            }
        }
    }
}
