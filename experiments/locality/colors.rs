// Count matching pairs across two lists of integer color codes.
use std::io::{self, Read};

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
    let (n, k, spacing, mut state) = (number()? as usize, number()?, number()?, number()?);
    if !(1..=262144).contains(&n)
        || !(1..=4096).contains(&k)
        || !(1..=1024).contains(&spacing)
        || fields.next().is_some()
    {
        return Err("invalid parameters");
    }

    let mut draw = || {
        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
        ((u64::from(state) * u64::from(k)) >> 32) as u32 * spacing
    };
    let mut pairs = 0u64;
    #[cfg(merge)]
    {
        let mut left: Vec<_> = (0..n).map(|_| draw()).collect();
        let mut right: Vec<_> = (0..n).map(|_| draw()).collect();
        left.sort_unstable();
        right.sort_unstable();
        let (mut i, mut j) = (0, 0);
        while i < n && j < n {
            let code = left[i].min(right[j]);
            let (a, b) = (i, j);
            while i < n && left[i] == code {
                i += 1;
            }
            while j < n && right[j] == code {
                j += 1;
            }
            pairs += (i - a) as u64 * (j - b) as u64;
        }
    }
    #[cfg(not(merge))]
    {
        // Keep the same capacity across both spacings.
        let mut counts = vec![0u32; k as usize * 1024];
        for _ in 0..n {
            counts[draw() as usize] += 1;
        }
        for _ in 0..n {
            pairs += u64::from(counts[draw() as usize]);
        }
    }
    println!("{pairs}");
    Ok(())
}
