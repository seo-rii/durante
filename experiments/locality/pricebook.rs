// Sum retail charges with either tier IDs or prices in the SKU table.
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
    let tier_count = (n / 4).max(1);
    let width = if local { 1024 } else { n };
    let mut prices = vec![0u32; tier_count];
    let mut catalog = vec![0u32; n];
    let mut purchases = vec![0u32; n];
    for price in &mut prices {
        *price = 1 + draw(&mut state, 1_000_000);
    }
    for tier in &mut catalog {
        *tier = draw(&mut state, tier_count);
    }
    for (block, items) in purchases.chunks_mut(width).enumerate() {
        let first = (block * width) as u32;
        let len = items.len();
        for sku in items {
            *sku = first + draw(&mut state, len);
        }
    }

    #[cfg(prepriced)]
    for tier in &mut catalog {
        *tier = prices[*tier as usize];
    }
    let mut total = 0u64;
    for sku in purchases {
        #[cfg(prepriced)]
        let price = catalog[sku as usize];
        #[cfg(not(prepriced))]
        let price = prices[catalog[sku as usize] as usize];
        total += u64::from(price);
    }
    println!("{total}");
    ExitCode::SUCCESS
}
