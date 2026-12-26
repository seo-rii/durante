// Count all-one squares by the position of their lower right corner.
use std::io::{self, Read};
use std::process::ExitCode;

fn number(token: &str) -> Option<u64> {
    if !token.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    token.parse().ok()
}

fn parameters() -> Option<(usize, usize, u64)> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).ok()?;
    let mut fields = input
        .split([' ', '\t', '\n', '\r', '\x0b', '\x0c'])
        .filter(|s| !s.is_empty());
    let n = number(fields.next()?)?;
    let mask = match fields.next()? {
        "bits" => 0,
        "runs" => 31,
        _ => return None,
    };
    let seed = number(fields.next()?)?;
    if !(1..=4096).contains(&n) || fields.next().is_some() {
        return None;
    }
    Some((n as usize, mask, seed))
}

fn main() -> ExitCode {
    let Some((n, mask, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let stride = if cfg!(table) { n + 1 } else { 0 };
    let mut dp = vec![0u32; n * stride + n + 1];
    let mut total = 0u64;
    for i in 0..n {
        let prev = i * stride;
        let curr = prev + stride;
        let mut diagonal = 0;
        for j in 1..=n {
            if (j - 1) & mask == 0 {
                state ^= state << 13;
                state ^= state >> 7;
                state ^= state << 17;
            }
            let above = dp[prev + j];
            let left = dp[curr + j - 1];
            let side = if state >> 63 == 0 {
                1 + above.min(left).min(diagonal)
            } else {
                0
            };
            dp[curr + j] = side;
            total += u64::from(side);
            diagonal = above;
        }
    }
    println!("{total}");
    ExitCode::SUCCESS
}
