// Sum rectangle queries using an integral image or one prefix table per row.
use std::io::{self, Read};
use std::process::ExitCode;

fn number(token: &str) -> Option<u64> {
    if !token.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    token.parse().ok()
}

fn parameters() -> Option<(usize, usize, usize, u64)> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).ok()?;
    let mut fields = input
        .split([' ', '\t', '\n', '\r', '\x0b', '\x0c'])
        .filter(|s| !s.is_empty());
    let n = number(fields.next()?)?;
    let side = number(fields.next()?)?;
    let span = match fields.next()? {
        "central" => side.min(64),
        "global" => side,
        _ => return None,
    };
    let seed = number(fields.next()?)?;
    if !(1..=131072).contains(&n) || !(1..=1024).contains(&side) || fields.next().is_some() {
        return None;
    }
    Some((n as usize, side as usize, span as usize, seed))
}

fn next_word(state: &mut u64) -> u64 {
    *state = state
        .wrapping_mul(2862933555777941757)
        .wrapping_add(3037000493);
    *state
}

fn main() -> ExitCode {
    let Some((n, side, span, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let stride = side + 1;
    let mut prefix = vec![0u32; stride * stride];
    for y in 1..=side {
        let mut row = 0u32;
        for x in 1..=side {
            row += (next_word(&mut state) >> 56) as u32;
            let pos = y * stride + x;
            #[cfg(rows)]
            {
                prefix[pos] = row;
            }
            #[cfg(not(rows))]
            {
                prefix[pos] = row + prefix[pos - stride];
            }
        }
    }

    let offset = (side - span) / 2;
    let mut total = 0u64;
    for _ in 0..n {
        let word = next_word(&mut state);
        let h = side.min(1 + ((word >> 28) & 15) as usize);
        let w = side.min(1 + ((word >> 22) & 63) as usize);
        let top = offset + (((word >> 48) as usize * (span - h + 1)) >> 16);
        let left = offset + ((((word >> 32) & 65535) as usize * (span - w + 1)) >> 16);
        let bottom = top + h;
        let right = left + w;
        #[cfg(rows)]
        for y in top + 1..=bottom {
            total += u64::from(prefix[y * stride + right] - prefix[y * stride + left]);
        }
        #[cfg(not(rows))]
        {
            let lower = prefix[bottom * stride + right] - prefix[bottom * stride + left];
            let upper = prefix[top * stride + right] - prefix[top * stride + left];
            total += u64::from(lower - upper);
        }
    }
    println!("{total}");
    ExitCode::SUCCESS
}
