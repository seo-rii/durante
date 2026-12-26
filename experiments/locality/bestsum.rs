// Find the largest sum of a nonempty contiguous slice.
use std::io::{self, Read};
use std::process::ExitCode;

fn number(token: &str) -> Option<u64> {
    if !token.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    token.parse().ok()
}

fn parameters() -> Option<(usize, bool, u64)> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).ok()?;
    let mut fields = input
        .split([' ', '\t', '\n', '\r', '\x0b', '\x0c'])
        .filter(|s| !s.is_empty());
    let n = number(fields.next()?)?;
    let runs = match fields.next()? {
        "mixed" => false,
        "runs" => true,
        _ => return None,
    };
    let seed = number(fields.next()?)?;
    if !(1..=4194304).contains(&n) || fields.next().is_some() {
        return None;
    }
    Some((n as usize, runs, seed))
}

fn generate(n: usize, runs: bool, mut state: u64) -> Vec<i32> {
    let mut values = vec![0; n];
    let mut negative = false;
    for (i, value) in values.iter_mut().enumerate() {
        state = state.wrapping_mul(6364136223846793005);
        if !runs || i % 64 == 0 {
            negative = state >> 63 != 0;
        }
        let magnitude = (1 << 30) - ((state >> 33) & 0x3fffffff) as i32;
        *value = if negative { -magnitude } else { magnitude };
    }
    values
}

#[cfg(prefix)]
fn best_sum(values: &[i32]) -> i64 {
    let mut best = i64::from(values[0]);
    let (mut prefix, mut least) = (0i64, 0i64);
    for &value in values {
        prefix += i64::from(value);
        best = best.max(prefix - least);
        least = least.min(prefix);
    }
    best
}

#[cfg(not(prefix))]
fn best_sum(values: &[i32]) -> i64 {
    let mut best = i64::from(values[0]);
    let mut ending = 0i64;
    for &value in values {
        ending = ending.max(0) + i64::from(value);
        best = best.max(ending);
    }
    best
}

fn main() -> ExitCode {
    let Some((n, runs, seed)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let values = generate(n, runs, seed);
    println!("{}", best_sum(&values));
    ExitCode::SUCCESS
}
