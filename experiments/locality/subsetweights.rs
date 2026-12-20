// Count distinct positive subset sums up to the given limit.
use std::io::{self, Read};
use std::process::ExitCode;

fn number(token: &str) -> Option<u64> {
    if !token.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    token.parse().ok()
}

fn parameters() -> Option<(usize, usize, bool, u64)> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).ok()?;
    let mut fields = input
        .split([' ', '\t', '\n', '\r', '\x0b', '\x0c'])
        .filter(|s| !s.is_empty());
    let n = number(fields.next()?)?;
    let limit = number(fields.next()?)?;
    let sparse = match fields.next()? {
        "dense" => false,
        "sparse" => true,
        _ => return None,
    };
    let seed = number(fields.next()?)?;
    if !(1..=256).contains(&n) || !(1..=131071).contains(&limit) || fields.next().is_some() {
        return None;
    }
    Some((n as usize, limit as usize, sparse, seed))
}

fn main() -> ExitCode {
    let Some((n, limit, sparse, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    #[cfg(packed)]
    let mut reachable = vec![0u64; limit / 64 + 1];
    #[cfg(not(packed))]
    let mut reachable = vec![0u8; limit + 1];
    reachable[0] = 1;
    for _ in 0..n {
        state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
        let weight = if sparse {
            ((state >> 59) as usize + 1) * 64
        } else {
            (state >> 53) as usize + 1
        };
        // Descending updates use this item at most once.
        #[cfg(packed)]
        {
            let whole = weight / 64;
            let shift = weight % 64;
            for dst in (whole..reachable.len()).rev() {
                let src = dst - whole;
                let mut bits = reachable[src] << shift;
                if shift != 0 && src != 0 {
                    bits |= reachable[src - 1] >> (64 - shift);
                }
                reachable[dst] |= bits;
            }
        }
        #[cfg(not(packed))]
        for sum in (weight..=limit).rev() {
            let prev = reachable[sum - weight];
            reachable[sum] |= prev;
        }
    }

    #[cfg(packed)]
    let answer = {
        // Ignore excess bits once, since shifts only move upward.
        reachable[limit / 64] &= u64::MAX >> (63 - limit % 64);
        reachable.iter().map(|word| word.count_ones()).sum::<u32>() - 1
    };
    #[cfg(not(packed))]
    let answer = reachable[1..].iter().map(|&b| u32::from(b)).sum::<u32>();
    println!("{answer}");
    ExitCode::SUCCESS
}
