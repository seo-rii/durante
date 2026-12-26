// Find the minimum length of a segment whose sum reaches 7*n+1.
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
    let bursts = match fields.next()? {
        "random" => false,
        "bursts" => true,
        _ => return None,
    };
    let seed = number(fields.next()?)?;
    if !(1..=524288).contains(&n) || fields.next().is_some() {
        return None;
    }
    Some((n as usize, bursts, seed))
}

fn generate(n: usize, bursts: bool, mut state: u64) -> Vec<u32> {
    let mut values = vec![0; n];
    for (i, value) in values.iter_mut().enumerate() {
        state = state
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        *value = if !bursts {
            1 + (state >> 54) as u32
        } else if (i + 1) % 64 == 0 {
            1024 + (state >> 54) as u32
        } else {
            1 + (state >> 61) as u32
        };
    }
    values
}

fn shortest(values: &[u32]) -> usize {
    let n = values.len();
    let target = 7 * n as u64 + 1;
    let mut best = n + 1;
    #[cfg(prefix)]
    {
        let mut prefix = vec![0u64; n + 1];
        for (i, &value) in values.iter().enumerate() {
            prefix[i + 1] = prefix[i] + u64::from(value);
        }
        for left in 0..n {
            let needed = prefix[left] + target;
            let rest = &prefix[left + 1..];
            let offset = rest.partition_point(|&sum| sum < needed);
            if offset < rest.len() {
                best = best.min(offset + 1);
            }
        }
    }
    #[cfg(not(prefix))]
    {
        let (mut left, mut sum) = (0, 0u64);
        for (right, &value) in values.iter().enumerate() {
            sum += u64::from(value);
            while sum >= target {
                best = best.min(right + 1 - left);
                sum -= u64::from(values[left]);
                left += 1;
            }
        }
    }
    if best > n {
        return 0;
    }
    best
}

fn main() -> ExitCode {
    let Some((n, bursts, seed)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let values = generate(n, bursts, seed);
    println!("{}", shortest(&values));
    ExitCode::SUCCESS
}
