use crate::{Input, LIMIT, endpoint, invalid};

struct Band {
    sizes: Vec<(i64, i64)>,
    span: i64,
    height: i64,
}

fn align(space: i64, mode: usize) -> i64 {
    if mode == 0 {
        return 0;
    }
    if mode == 2 {
        return space;
    }
    if space % 2 != 0 {
        invalid("centering would require a half tick");
    }
    space / 2
}

fn emit(x: i64, y: i64, w: i64, h: i64) {
    endpoint(x);
    endpoint(y);
    endpoint(x + w);
    endpoint(y + h);
    println!("box {x} {y} {w} {h}");
}

// Within a column all widths match. Across rows, only rows with the
// same number of entries share widths. All band lengths are positive.
pub fn place(input: &mut Input<'_>, rows: bool) {
    let mode = input.bounded("alignment", 2);
    let gap = input.bounded("gap", 4294967295) as i64;
    let inner = input.bounded("inner gap", 4294967295) as i64;
    let count = input.bounded("band count", LIMIT);
    if count == 0 {
        invalid("empty layout");
    }
    let mut bands = Vec::new();
    let mut left = LIMIT;
    for _ in 0..count {
        let n = input.bounded("band length", left);
        if n == 0 {
            invalid("empty band");
        }
        left -= n;
        let mut sizes = Vec::new();
        for _ in 0..n {
            sizes.push((input.size("width"), input.size("height")));
        }
        bands.push(Band {
            sizes,
            span: 0,
            height: 0,
        });
    }

    let mut widest = 0i64;
    let mut tallest = 0i64;
    for i in 0..count {
        let n = bands[i].sizes.len();
        let mut span = if rows { inner * (n as i64 - 1) } else { 0 };
        let mut height = if rows { 0 } else { inner * (n as i64 - 1) };
        for j in 0..n {
            let (mut w, h) = bands[i].sizes[j];
            if rows {
                for band in &bands {
                    if band.sizes.len() == n {
                        w = w.max(band.sizes[j].0);
                    }
                }
                bands[i].sizes[j].0 = w;
                span += w;
                height = height.max(h);
            } else {
                span = span.max(w);
                height += h;
            }
        }
        widest = widest.max(span);
        tallest = tallest.max(height);
        bands[i].span = span;
        bands[i].height = height;
    }

    let mut cursor = 0;
    for band in &bands {
        if rows {
            let mut x = align(widest - band.span, 1);
            for &(w, h) in &band.sizes {
                emit(x, cursor + align(band.height - h, mode), w, h);
                x += w + inner;
            }
            cursor += band.height + gap;
        } else {
            let mut y = align(tallest - band.height, mode);
            for &(_, h) in &band.sizes {
                emit(cursor, y, band.span, h);
                y += h + inner;
            }
            cursor += band.span + gap;
        }
    }
}
