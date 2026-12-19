// Restore rectangle coverage from signed corner increments.
use std::io::{self, Read};

fn main() -> io::Result<()> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input)?;
    let mut fields = input.split_ascii_whitespace();
    let mut number = || {
        fields
            .next()
            .filter(|s| s.as_bytes().iter().all(u8::is_ascii_digit))
            .and_then(|s| s.parse::<u32>().ok())
            .ok_or(io::ErrorKind::InvalidData)
    };
    let n = number()? as usize;
    let k = number()?;
    let pad = number()? as usize;
    let mut state = number()?;
    if n == 0 || n > 2048 || k > 1024 || pad > 1 || fields.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }

    // Keep a zero row above the canvas. Padding never holds a corner.
    let stride = n + pad;
    let mut grid = vec![0i32; (n + 1) * stride];
    let mut coordinate = || {
        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
        (state >> 16) as usize % n
    };
    let mut add = |y: usize, x: usize, delta: i32| {
        if y < n && x < n {
            grid[(y + 1) * stride + x] += delta;
        }
    };
    for _ in 0..k {
        let (a, b) = (coordinate(), coordinate());
        let (c, d) = (coordinate(), coordinate());
        let (y0, y1) = (a.min(b), a.max(b));
        let (x0, x1) = (c.min(d), c.max(d));
        add(y0, x0, 1);
        add(y0, x1 + 1, -1);
        add(y1 + 1, x0, -1);
        add(y1 + 1, x1 + 1, 1);
    }

    for y in 1..=n {
        let mut row = 0;
        for x in 0..n {
            let i = y * stride + x;
            row += grid[i];
            #[cfg(fused)]
            {
                grid[i] = row + grid[i - stride];
            }
            #[cfg(not(fused))]
            {
                grid[i] = row;
            }
        }
    }
    #[cfg(not(fused))]
    for x in 0..n {
        let mut column = 0;
        for y in 1..=n {
            let i = y * stride + x;
            column += grid[i];
            grid[i] = column;
        }
    }

    let (mut squares, mut weighted) = (0u64, 0u64);
    for y in 0..n {
        for x in 0..n {
            let value = grid[(y + 1) * stride + x] as u64;
            squares += value * value;
            weighted += value * (1 + y * n + x) as u64;
        }
    }
    println!("{squares} {weighted}");
    Ok(())
}
