// Count transitions using device IDs or precomputed endpoint zones.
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
    let devices = n.div_ceil(3);
    let mut zones = vec![0u32; devices];
    let mut endpoints = vec![0u32; n];
    let mut visits = vec![0u32; n];
    for zone in &mut zones {
        *zone = draw(&mut state, 4);
    }
    for device in &mut endpoints {
        *device = draw(&mut state, devices);
    }
    visits[0] = draw(&mut state, n);
    if local {
        let width = n.min(257);
        for i in 1..n {
            let step = draw(&mut state, width) as usize;
            visits[i] = ((visits[i - 1] as usize + n + step - width / 2) % n) as u32;
        }
    } else {
        for visit in &mut visits[1..] {
            *visit = draw(&mut state, n);
        }
    }

    #[cfg(mapped)]
    for device in &mut endpoints {
        *device = zones[*device as usize];
    }
    #[cfg(mapped)]
    let zone = |v: u32| endpoints[v as usize];
    #[cfg(not(mapped))]
    let zone = |v: u32| zones[endpoints[v as usize] as usize];

    let mut previous = zone(visits[0]);
    let mut changes = 0u32;
    for &v in &visits[1..] {
        let current = zone(v);
        changes += u32::from(current != previous);
        previous = current;
    }
    println!("{changes}");
    ExitCode::SUCCESS
}
