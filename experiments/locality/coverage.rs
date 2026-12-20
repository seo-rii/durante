// Count discrete slots covered by at least k half-open intervals.
use std::io::{self, Read};
use std::process::ExitCode;

fn number(token: &str) -> Option<u64> {
    if !token.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    token.parse().ok()
}

fn parameters() -> Option<(u32, u32, i32, u32, u64)> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).ok()?;
    let mut fields = input
        .split([' ', '\t', '\n', '\r', '\x0b', '\x0c'])
        .filter(|s| !s.is_empty());
    let n = number(fields.next()?)?;
    let horizon = number(fields.next()?)?;
    let k = number(fields.next()?)?;
    let mode = fields.next()?;
    let seed = number(fields.next()?)?;
    if !(1..=131072).contains(&n)
        || !(1..=1048576).contains(&horizon)
        || !(1..=n).contains(&k)
        || seed == 0
        || fields.next().is_some()
    {
        return None;
    }
    let span = match mode {
        "clustered" => (horizon + 3) / 4,
        "uniform" => horizon,
        _ => return None,
    };
    Some((n as u32, horizon as u32, k as i32, span as u32, seed))
}

fn main() -> ExitCode {
    let Some((n, horizon, threshold, span, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    #[cfg(sweep)]
    let mut events = Vec::with_capacity(2 * n as usize);
    #[cfg(not(sweep))]
    let mut changes = vec![0i32; horizon as usize + 1];
    for _ in 0..n {
        state ^= state >> 12;
        state ^= state << 25;
        state ^= state >> 27;
        let word = state.wrapping_mul(2685821657736338717);
        let start = (((word >> 32) * u64::from(span)) >> 32) as u32;
        let length = 1 + ((word >> 27) & 31) as u32;
        let end = (start + length).min(horizon);
        #[cfg(sweep)]
        {
            // A tied end sorts before a start. The intervening span is zero.
            events.push(2 * start + 1);
            events.push(2 * end);
        }
        #[cfg(not(sweep))]
        {
            changes[start as usize] += 1;
            changes[end as usize] -= 1;
        }
    }
    let mut active = 0i32;
    let mut answer = 0u32;
    #[cfg(sweep)]
    {
        events.sort_unstable();
        let mut previous = 0;
        for event in events {
            let time = event >> 1;
            if active >= threshold {
                answer += time - previous;
            }
            active += if event & 1 == 1 { 1 } else { -1 };
            previous = time;
        }
    }
    #[cfg(not(sweep))]
    for change in changes.into_iter().take(horizon as usize) {
        active += change;
        answer += u32::from(active >= threshold);
    }
    println!("{answer}");
    ExitCode::SUCCESS
}
