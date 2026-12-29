// Accumulate the weighted inspection codes directly or replace each record ID first.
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
    let shuffled = match fields.next()? {
        "linear" => false,
        "shuffled" => true,
        _ => return None,
    };
    let seed = number(fields.next()?)?;
    if !(1..=2097152).contains(&n) || fields.next().is_some() {
        return None;
    }
    Some((n as usize, shuffled, seed))
}

fn draw(state: &mut u64) -> u32 {
    *state = state
        .wrapping_mul(6364136223846793005)
        .wrapping_add(1442695040888963407);
    (*state >> 32) as u32
}

fn main() -> ExitCode {
    let Some((n, shuffled, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let codes: Vec<u32> = (0..n).map(|_| draw(&mut state)).collect();
    let mut ids: Vec<u32> = (0..n as u32).collect();
    if shuffled {
        for size in (2..=n).rev() {
            let j = (u64::from(draw(&mut state)) * size as u64) >> 32;
            ids.swap(size - 1, j as usize);
        }
    }

    #[cfg(mapped)]
    for id in &mut ids {
        *id = codes[*id as usize];
    }
    let mut total = 0u64;
    for (i, id) in ids.into_iter().enumerate() {
        #[cfg(mapped)]
        let code = id;
        #[cfg(not(mapped))]
        let code = codes[id as usize];
        total = total.wrapping_add((i as u64 + 1) * u64::from(code));
    }
    println!("{total}");
    ExitCode::SUCCESS
}
