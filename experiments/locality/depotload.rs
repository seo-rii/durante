// Find the busiest depot directly or by combining each site's deliveries first.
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
    let depot_count = (n / 6).max(1);
    let width = if local { 4096 } else { n };
    let mut depots = vec![0u32; n];
    let mut sites = vec![0u32; n];
    for depot in &mut depots {
        *depot = draw(&mut state, depot_count);
    }
    for (block, items) in sites.chunks_mut(width).enumerate() {
        let first = block * width;
        let length = items.len();
        let hot = (length / 16).max(1);
        for (offset, site) in items.iter_mut().enumerate() {
            let bound = if (first + offset) % 3 == 2 {
                hot
            } else {
                length
            };
            *site = first as u32 + draw(&mut state, bound);
        }
    }

    let mut loads = vec![0u32; depot_count];
    #[cfg(grouped)]
    {
        let mut weights = vec![0u32; n];
        for (i, site) in sites.into_iter().enumerate() {
            weights[site as usize] += 1 + i as u32 % 16;
        }
        for (depot, weight) in depots.into_iter().zip(weights) {
            loads[depot as usize] += weight;
        }
    }
    #[cfg(not(grouped))]
    for (i, site) in sites.into_iter().enumerate() {
        loads[depots[site as usize] as usize] += 1 + i as u32 % 16;
    }
    let mut winner = 0;
    for depot in 1..depot_count {
        if loads[depot] > loads[winner] {
            winner = depot;
        }
    }
    let answer = u64::from(loads[winner]) * depot_count as u64 + winner as u64;
    println!("{answer}");
    ExitCode::SUCCESS
}
