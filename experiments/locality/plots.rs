// Find the best empty rectangle with its bottom on each successive row.
use std::io::{self, Read};

fn mix(x: u32) -> u32 {
    let x = (x ^ (x >> 16)).wrapping_mul(0x7feb352d);
    let x = (x ^ (x >> 15)).wrapping_mul(0x846ca68b);
    x ^ (x >> 16)
}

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
    let h = number()? as usize;
    let w = number()? as usize;
    let mode = number()?;
    let seed = number()?;
    if h == 0 || h > 2048 || w == 0 || w > 1024 || w % 2 != 0 || mode > 1 || fields.next().is_some()
    {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let mut empty = vec![false; w];
    let mut height = vec![0usize; w];
    #[cfg(bounds)]
    let (mut left, mut right) = (vec![0usize; w], vec![w; w]);
    #[cfg(not(bounds))]
    let mut stack = Vec::<(usize, usize)>::with_capacity(w);
    let (mut best, mut weighted) = (0, 0u64);
    for y in 0..h {
        let tiles = if y & 8 != 0 { 0xff00ff00 } else { 0x00ff00ff };
        for start in (0..w / 2).step_by(32) {
            let mut bits = if mode == 1 {
                mix(seed.wrapping_add((16 * y + start / 32) as u32))
            } else {
                tiles
            };
            for x in start..(start + 32).min(w / 2) {
                empty[x] = bits & 1 != 0;
                empty[x + w / 2] = !empty[x];
                bits >>= 1;
            }
        }

        let mut area = 0;
        #[cfg(bounds)]
        {
            let (mut lo, mut hi) = (0, w);
            for x in 0..w {
                if empty[x] {
                    height[x] += 1;
                    left[x] = left[x].max(lo);
                } else {
                    height[x] = 0;
                    left[x] = 0;
                    lo = x + 1;
                }
            }
            for x in (0..w).rev() {
                if empty[x] {
                    right[x] = right[x].min(hi);
                    area = area.max(height[x] * (right[x] - left[x]));
                } else {
                    right[x] = w;
                    hi = x;
                }
            }
        }
        #[cfg(not(bounds))]
        {
            for (bar, &free) in height.iter_mut().zip(&empty) {
                *bar = if free { *bar + 1 } else { 0 };
            }
            // The zero after the final column empties the stack.
            for (x, &bar) in height.iter().chain([0].iter()).enumerate() {
                let mut first = x;
                while let Some(&(start, high)) = stack.last() {
                    if high <= bar {
                        break;
                    }
                    area = area.max((x - start) * high);
                    first = start;
                    stack.pop();
                }
                if bar > 0 && stack.last().is_none_or(|&(_, high)| high < bar) {
                    stack.push((first, bar));
                }
            }
        }
        best = best.max(area);
        weighted += (y + 1) as u64 * area as u64;
    }
    println!("{best} {weighted}");
    Ok(())
}
