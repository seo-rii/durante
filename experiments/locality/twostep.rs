// Sum squared displacements after two steps through a functional graph.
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
    let width = if local { 1024 } else { n };
    let mut successor = vec![0u32; n];
    let mut starts = vec![0u32; n];
    for (block, nodes) in successor.chunks_mut(width).enumerate() {
        let first = (block * width) as u32;
        let len = nodes.len();
        for target in nodes {
            *target = first + draw(&mut state, len);
        }
    }
    for x in &mut starts {
        *x = draw(&mut state, n);
    }

    #[cfg(table)]
    let second: Vec<u32> = successor.iter().map(|&v| successor[v as usize]).collect();
    let mut total = 0u64;
    for x in starts {
        #[cfg(table)]
        let y = second[x as usize];
        #[cfg(not(table))]
        let y = successor[successor[x as usize] as usize];
        let distance = u64::from(x.abs_diff(y));
        total += distance * distance;
    }
    println!("{total}");
    ExitCode::SUCCESS
}
