// Track the selected robot in Cartesian or diagonal coordinates.
use std::io::{self, Read};
use std::process::ExitCode;

fn number(token: &str) -> Option<u64> {
    if !token.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    token.parse().ok()
}

fn parameters() -> Option<(usize, usize, bool, u64)> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).ok()?;
    let mut fields = input
        .split([' ', '\t', '\n', '\r', '\x0b', '\x0c'])
        .filter(|s| !s.is_empty());
    let n = number(fields.next()?)?;
    let robots = number(fields.next()?)?;
    let local = match fields.next()? {
        "local" => true,
        "random" => false,
        _ => return None,
    };
    let seed = number(fields.next()?)?;
    if !(1..=786432).contains(&n)
        || !(64..=1048576).contains(&robots)
        || !robots.is_power_of_two()
        || fields.next().is_some()
    {
        return None;
    }
    Some((n as usize, robots as usize, local, seed))
}

fn next_word(state: &mut u64) -> u64 {
    *state = state.wrapping_add(0x9e3779b97f4a7c15);
    let mut z = *state;
    z = (z ^ (z >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
    z ^ (z >> 31)
}

fn main() -> ExitCode {
    let Some((n, robots, local, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let mut positions = vec![(0i32, 0i32); robots];
    let mut block = 0;
    let mut total = 0u64;
    for tick in 0..n {
        let word = next_word(&mut state);
        let mut robot = (word >> 44) as usize & (robots - 1);
        if local {
            if tick % 64 == 0 {
                block = robot & !63;
            }
            robot = block | (robot & 63);
        }
        let dx = (word & 15) as i32 - ((word >> 4) & 15) as i32;
        let dy = ((word >> 8) & 15) as i32 - ((word >> 12) & 15) as i32;
        // Both coordinate systems stay within 30 times the number of ticks.
        let (a, b) = &mut positions[robot];
        #[cfg(diagonal)]
        {
            *a += dx + dy;
            *b += dx - dy;
            total += u64::from(a.unsigned_abs().max(b.unsigned_abs()));
        }
        #[cfg(not(diagonal))]
        {
            *a += dx;
            *b += dy;
            total += u64::from(a.unsigned_abs() + b.unsigned_abs());
        }
    }
    println!("{total}");
    ExitCode::SUCCESS
}
