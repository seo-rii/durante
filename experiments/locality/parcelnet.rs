// Cancel departures against arrivals at each depot.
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
    let depot_count = n.div_ceil(5);
    let width = if local { 2048 } else { n };
    let mut depots = vec![0u32; n];
    for depot in &mut depots {
        *depot = draw(&mut state, depot_count);
    }
    let mut parcels = vec![(0u32, 0u32); n];
    for (block, group) in parcels.chunks_mut(width).enumerate() {
        let start = (block * width) as u32;
        let len = group.len();
        for (origin, destination) in group {
            *origin = start + draw(&mut state, len);
            *destination = start + draw(&mut state, len);
        }
    }

    let mut balance = vec![0i32; depot_count];
    #[cfg(station)]
    {
        let mut net = vec![0i32; n];
        for (from, to) in parcels {
            net[from as usize] -= 1;
            net[to as usize] += 1;
        }
        for (depot, flow) in depots.into_iter().zip(net) {
            balance[depot as usize] += flow;
        }
    }
    #[cfg(not(station))]
    for (from, to) in parcels {
        balance[depots[from as usize] as usize] -= 1;
        balance[depots[to as usize] as usize] += 1;
    }

    let surplus: i32 = balance.into_iter().filter(|&b| b > 0).sum();
    println!("{surplus}");
    ExitCode::SUCCESS
}
