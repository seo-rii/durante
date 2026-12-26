// Place each value through a pair of permutations and sum weighted positions.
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
        "random" => false,
        "local" => true,
        _ => return None,
    };
    let seed = number(fields.next()?)?;
    if !(2..=1048576).contains(&n) || fields.next().is_some() {
        return None;
    }
    Some((n as usize, local, seed))
}

fn permutation(n: usize, width: usize, state: &mut u64) -> Vec<u32> {
    let mut values: Vec<u32> = (0..n as u32).collect();
    for chunk in values.chunks_mut(width) {
        for size in (2..=chunk.len()).rev() {
            *state = state
                .wrapping_mul(6364136223846793005)
                .wrapping_add(1442695040888963407);
            let j = ((*state >> 32) * size as u64) >> 32;
            chunk.swap(size - 1, j as usize);
        }
    }
    values
}

fn main() -> ExitCode {
    let Some((n, local, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let width = if local { 256 } else { n };
    let order = permutation(n, width, &mut state);
    let mut dest = permutation(n, width, &mut state);
    if order == dest {
        dest.swap(0, 1);
    }

    let mut placed = vec![0u32; n];
    #[cfg(inverse)]
    {
        let mut inverse = vec![0u32; n];
        for (i, &key) in order.iter().enumerate() {
            inverse[key as usize] = i as u32;
        }
        for (key, &pos) in dest.iter().enumerate() {
            placed[pos as usize] = inverse[key] + 1;
        }
    }
    #[cfg(not(inverse))]
    for (i, &key) in order.iter().enumerate() {
        placed[dest[key as usize] as usize] = i as u32 + 1;
    }
    let total: u64 = placed
        .iter()
        .enumerate()
        .map(|(pos, &value)| (pos as u64 + 1) * u64::from(value))
        .sum();
    println!("{total}");
    ExitCode::SUCCESS
}
