// Sum the maxima of all complete fixed-width windows.
#[cfg(not(blocks))]
use std::collections::VecDeque;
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
    let (n, width, mask, mut state) =
        (number()? as usize, number()? as usize, number()?, number()?);
    if !(1..=n).contains(&width) || n > 1048576 || fields.next().is_some() {
        return Err("invalid parameters");
    }

    let values: Vec<_> = (0..n as u32)
        .map(|i| {
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            (state & mask) | ((i << 12) & !mask)
        })
        .collect();
    let mut total = 0u64;
    #[cfg(blocks)]
    {
        let mut prefix = vec![0; n];
        let mut suffix = vec![0; n];
        for start in (0..n).step_by(width) {
            let end = (start + width).min(n);
            let (mut left, mut right) = (0, 0);
            for j in 0..end - start {
                left = left.max(values[start + j]);
                right = right.max(values[end - j - 1]);
                prefix[start + j] = left;
                suffix[end - j - 1] = right;
            }
        }
        for i in 0..=n - width {
            total += u64::from(suffix[i].max(prefix[i + width - 1]));
        }
    }
    #[cfg(not(blocks))]
    {
        let mut pending = VecDeque::<usize>::new();
        for i in 0..n {
            if pending.front().is_some_and(|&j| j + width <= i) {
                pending.pop_front();
            }
            while pending.back().is_some_and(|&j| values[j] <= values[i]) {
                pending.pop_back();
            }
            pending.push_back(i);
            if i + 1 >= width {
                total += u64::from(values[pending[0]]);
            }
        }
    }
    println!("{total}");
    Ok(())
}
