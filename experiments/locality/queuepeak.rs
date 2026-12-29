// Find the largest backlog after service in a sequence of queue changes.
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
    let width = match fields.next()? {
        "burst" => 64,
        "mixed" => 1,
        _ => return None,
    };
    let seed = number(fields.next()?)?;
    if !(1..=2097152).contains(&n) || fields.next().is_some() {
        return None;
    }
    Some((n as usize, width, seed))
}

fn draw(state: &mut u64, bound: u64) -> i32 {
    *state = state
        .wrapping_mul(6364136223846793005)
        .wrapping_add(1442695040888963407);
    (((*state >> 32) * bound) >> 32) as i32
}

fn main() -> ExitCode {
    let Some((n, width, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let mut changes = vec![0i32; n];
    for block in changes.chunks_mut(width) {
        let bias = if draw(&mut state, 2) == 1 { 32 } else { -32 };
        for change in block {
            let arrivals = draw(&mut state, 32);
            let capacity = draw(&mut state, 32);
            *change = arrivals - capacity + bias;
        }
    }

    let mut best = 0;
    #[cfg(prefix)]
    {
        let mut total = 0;
        let mut lowest = 0;
        for change in changes {
            total += change;
            lowest = lowest.min(total);
            best = best.max(total - lowest);
        }
    }
    #[cfg(not(prefix))]
    {
        let mut waiting = 0;
        for change in changes {
            waiting = (waiting + change).max(0);
            best = best.max(waiting);
        }
    }
    println!("{best}");
    ExitCode::SUCCESS
}
