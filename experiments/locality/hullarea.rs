// Twice the convex hull area of grid points or points on y = x^2.
use std::io::{self, Read};

type Point = (i64, i64);

// Both products have magnitude below 2^48.
fn cross(a: Point, b: Point, c: Point) -> i64 {
    (b.0 - a.0) * (c.1 - a.1) - (b.1 - a.1) * (c.0 - a.0)
}

fn append(hull: &mut Vec<Point>, p: Point, start: usize) {
    while hull.len() >= start + 2 && cross(hull[hull.len() - 2], hull[hull.len() - 1], p) <= 0 {
        hull.pop();
    }
    hull.push(p);
}

fn main() -> Result<(), &'static str> {
    let mut input = String::new();
    io::stdin()
        .read_to_string(&mut input)
        .map_err(|_| "stdin")?;
    let mut fields = input.split_ascii_whitespace();
    let mut number = || {
        let s = fields.next().ok_or("missing number")?;
        if !s.bytes().all(|b| b.is_ascii_digit()) {
            return Err("invalid number");
        }
        s.parse::<u32>().map_err(|_| "invalid number")
    };
    let (n, shape, mut state) = (number()? as usize, number()?, number()?);
    if !(1..=65536).contains(&n) || shape > 1 || fields.next().is_some() {
        return Err("invalid parameters");
    }

    let mut points: Vec<_> = (0..n)
        .map(|_| {
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            let x = i64::from(state >> 16);
            if shape == 1 {
                (x, x * x)
            } else {
                (x / 256, x % 256)
            }
        })
        .collect();
    #[cfg(graham)]
    {
        // All rays from the leftmost, then lowest pivot lie in one half-plane.
        let pivot = *points.iter().min().unwrap();
        points.sort_unstable_by(|&a, &b| 0.cmp(&cross(pivot, a, b)).then_with(|| a.cmp(&b)));
    }
    #[cfg(not(graham))]
    points.sort_unstable();
    points.dedup();

    let mut hull = Vec::with_capacity(n + 1);
    for &p in &points {
        append(&mut hull, p, 0);
    }
    #[cfg(not(graham))]
    {
        let upper = hull.len() - 1;
        for &p in points.iter().rev().skip(1) {
            append(&mut hull, p, upper);
        }
    }
    let area: i64 = hull.windows(2).map(|w| cross(hull[0], w[0], w[1])).sum();
    println!("{area}");
    Ok(())
}
