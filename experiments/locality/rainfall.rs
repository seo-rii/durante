// Integrate the previous intensity only when the same station reports again.
use std::io::{self, Read};
use std::process::ExitCode;

#[cfg(not(split))]
#[repr(C)]
#[derive(Clone, Default)]
struct Reading {
    time: u32,
    intensity: u32,
}

fn number(token: &str) -> Option<u64> {
    if !token.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    token.parse().ok()
}

fn parameters() -> Option<(u32, usize, bool, u64)> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).ok()?;
    let mut fields = input
        .split([' ', '\t', '\n', '\r', '\x0b', '\x0c'])
        .filter(|s| !s.is_empty());
    let n = number(fields.next()?)?;
    let stations = number(fields.next()?)?;
    let random_order = match fields.next()? {
        "cyclic" => false,
        "random" => true,
        _ => return None,
    };
    let seed = number(fields.next()?)?;
    if !(1..=1572864).contains(&n) || !(1..=1048576).contains(&stations) || fields.next().is_some()
    {
        return None;
    }
    Some((n as u32, stations as usize, random_order, seed))
}

fn main() -> ExitCode {
    let Some((n, stations, random_order, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    #[cfg(not(split))]
    let mut readings = vec![Reading::default(); stations];
    #[cfg(split)]
    let mut times = vec![0u32; stations];
    #[cfg(split)]
    let mut intensities = vec![0u32; stations];

    let mut cursor = 0;
    let mut total = 0u64;
    for i in 1..=n {
        state = state
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        let station = if random_order {
            (((state >> 32) * stations as u64) >> 32) as usize
        } else {
            cursor
        };
        cursor += 1;
        if cursor == stations {
            cursor = 0;
        }
        #[cfg(not(split))]
        let Reading { time, intensity } = &mut readings[station];
        #[cfg(split)]
        let (time, intensity) = (&mut times[station], &mut intensities[station]);
        // The total is below n^2 * 2^20. Widen before multiplying.
        total += u64::from(*intensity) * u64::from(i - *time);
        *time = i;
        *intensity = ((state >> 12) & 0xfffff) as u32;
    }
    println!("{total}");
    ExitCode::SUCCESS
}
