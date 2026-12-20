// Find the minimum total distance of a perfect matching on a line.
use std::io::{self, Read};
use std::process::ExitCode;

fn parameters() -> Option<(usize, u32, u32)> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).ok()?;
    let mut fields = input
        .split(|c: char| c.is_ascii_whitespace() || c == '\x0b')
        .filter(|s| !s.is_empty());
    let mut number = || {
        let s = fields.next()?;
        if !s.bytes().all(|b| b.is_ascii_digit()) {
            return None;
        }
        s.parse::<u32>().ok()
    };
    let (n, span, seed) = (number()?, number()?, number()?);
    if !(1..=262144).contains(&n)
        || !(1..=1 << 21).contains(&span)
        || seed == 0
        || fields.next().is_some()
    {
        return None;
    }
    Some((n as usize, span, seed))
}

fn main() -> ExitCode {
    let Some((n, span, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let mut position = || {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        ((u64::from(state) * u64::from(span)) >> 32) as u32
    };
    #[cfg(histogram)]
    let total = {
        let mut changes = vec![0i32; span as usize];
        for _ in 0..n {
            changes[position() as usize] += 1;
        }
        for _ in 0..n {
            changes[position() as usize] -= 1;
        }
        let mut balance = 0i32;
        let mut sum = 0u64;
        for change in changes {
            balance += change;
            sum += u64::from(balance.unsigned_abs());
        }
        sum
    };
    #[cfg(not(histogram))]
    let total = {
        let mut left: Vec<_> = (0..n).map(|_| position()).collect();
        let mut right: Vec<_> = (0..n).map(|_| position()).collect();
        left.sort_unstable();
        right.sort_unstable();
        left.iter()
            .zip(right)
            .map(|(&x, y)| u64::from(x.abs_diff(y)))
            .sum::<u64>()
    };
    println!("{total}");
    ExitCode::SUCCESS
}
