// Sum absolute changes between successive return intervals.
use std::io::{self, Read};
use std::process::ExitCode;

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
    let objects = number(fields.next()?)?;
    let hot = match fields.next()? {
        "uniform" => false,
        "hot" => true,
        _ => return None,
    };
    let seed = number(fields.next()?)?;
    if !(1..=1048576).contains(&n)
        || !(64..=524288).contains(&objects)
        || !objects.is_power_of_two()
        || fields.next().is_some()
    {
        return None;
    }
    Some((n as u32, objects as usize, hot, seed))
}

fn main() -> ExitCode {
    let Some((n, objects, hot, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    #[cfg(columns)]
    let (mut previous, mut last) = (vec![0u32; objects], vec![0u32; objects]);
    #[cfg(not(columns))]
    let mut records = vec![(0u32, 0u32); objects];
    let mut total = 0u64;
    for time in 1..=n {
        state = state
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        let limit = if hot && state >> 61 != 0 {
            objects / 64
        } else {
            objects
        };
        let key = (state >> 42) as usize & (limit - 1);
        #[cfg(columns)]
        let (older, newer) = (&mut previous[key], &mut last[key]);
        #[cfg(not(columns))]
        let (older, newer) = &mut records[key];
        if *older != 0 {
            let a = *newer - *older;
            let b = time - *newer;
            total += u64::from(a.abs_diff(b));
        }
        *older = *newer;
        *newer = time;
    }
    println!("{total}");
    ExitCode::SUCCESS
}
