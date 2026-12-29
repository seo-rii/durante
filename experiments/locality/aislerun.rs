// Measure the longest uninterrupted stretch of shelves with nonzero status.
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
    let local = match fields.next()? {
        "global" => false,
        "local" => true,
        _ => return None,
    };
    let seed = number(fields.next()?)?;
    if !(1..=2097152).contains(&n) || fields.next().is_some() {
        return None;
    }
    Some((n as usize, local, seed))
}

fn draw(state: &mut u64, bound: usize) -> u32 {
    *state = state
        .wrapping_mul(6364136223846793005)
        .wrapping_add(1442695040888963407);
    (((*state >> 32) * bound as u64) >> 32) as u32
}

fn main() -> ExitCode {
    let Some((n, local, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let mut statuses = vec![0u8; n.div_ceil(9)];
    let mut classes = vec![0u32; n];
    for status in &mut statuses {
        *status = draw(&mut state, 8) as u8;
    }
    for product in &mut classes {
        *product = draw(&mut state, statuses.len());
    }
    let mut visits: Vec<u32> = (0..n as u32).collect();
    for block in visits.chunks_mut(if local { 320 } else { n }) {
        for i in (1..block.len()).rev() {
            block.swap(i, draw(&mut state, i + 1) as usize);
        }
    }

    #[cfg(mapped)]
    let mapped: Vec<u8> = classes.iter().map(|&p| statuses[p as usize]).collect();
    let mut current = 0u32;
    let mut best = 0u32;
    for shelf in visits {
        #[cfg(mapped)]
        let status = mapped[shelf as usize];
        #[cfg(not(mapped))]
        let status = statuses[classes[shelf as usize] as usize];
        current = if status != 0 { current + 1 } else { 0 };
        best = best.max(current);
    }
    println!("{best}");
    ExitCode::SUCCESS
}
