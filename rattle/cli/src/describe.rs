use crate::{Input, LIMIT, invalid};

// A token is 'x' followed by UTF-8 in hex. Even an empty string is one
// field. This keeps whitespace and punctuation out of the wire grammar.
fn text(input: &mut Input<'_>) -> String {
    let token = input.next("text");
    if !token.is_ascii() || !token.starts_with("x") || token.len() % 2 != 1 {
        invalid("text");
    }
    let mut bytes = Vec::new();
    let mut pos = 1;
    while pos < token.len() {
        match u8::from_str_radix(&token[pos..pos + 2], 16) {
            Ok(b) => bytes.push(b),
            Err(_) => invalid("hex byte"),
        }
        pos += 2;
    }
    match String::from_utf8(bytes) {
        Ok(s) => s,
        Err(_) => invalid("UTF-8"),
    }
}

fn optional(input: &mut Input<'_>, before: &str, after: &str) {
    let s = text(input);
    if !s.is_empty() {
        print!("{before}{s}{after}");
    }
}

pub fn describe(input: &mut Input<'_>) {
    println!("{}", text(input));
    optional(input, "", "\n");
    let states = text(input);
    let mut used = !states.is_empty();
    if used {
        print!("States shown: {states}.");
    }
    let kinds = input.bounded("line kinds", LIMIT);
    for _ in 0..kinds {
        let style = text(input);
        let meaning = text(input);
        if used {
            print!(" ");
        }
        print!("{style} lines: {meaning}.");
        used = true;
    }
    if used {
        println!();
    }
    optional(input, "", "\n");
    println!("\nBlocks, left to right:");
    let n = input.bounded("blocks", LIMIT);
    if n == 0 {
        invalid("empty description");
    }
    let mut names = Vec::new();
    let mut blocks = Vec::new();
    for index in 0..n {
        let (x, y) = input.point();
        names.push(text(input));
        blocks.push((
            x.round_ties_even() as i64,
            y.round_ties_even() as i64,
            index,
            text(input),
        ));
    }
    // The original index breaks ties after rounding coordinates.
    blocks.sort_by_key(|b| (b.0, b.1, b.2));
    for block in &blocks {
        println!("- {}", block.3);
    }
    let groups = input.bounded("groups", LIMIT);
    if groups > 0 {
        println!("Groups:");
    }
    for _ in 0..groups {
        print!("- {}", text(input));
        optional(input, " (", ")");
        let size = input.bounded("members", LIMIT);
        for j in 0..size {
            let id = input.bounded("member", n - 1);
            let prefix = if j == 0 { ": " } else { ", " };
            print!("{}{}", prefix, names[id]);
        }
        println!();
    }
    let links = input.bounded("links", LIMIT * LIMIT);
    if links > 0 {
        println!("Lines:");
    }
    for _ in 0..links {
        let a = input.bounded("source", n - 1);
        let b = input.bounded("target", n - 1);
        print!("- {} -> {}", names[a], names[b]);
        optional(input, " (", ")");
        optional(input, ", labeled \"", "\"");
        optional(input, " (", " line)");
        println!();
    }
    optional(input, "Note: ", "\n");
}
