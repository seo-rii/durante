// Add the winning margin of the district that just reported.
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
    let districts = number(fields.next()?)?;
    let scattered = match fields.next()? {
        "sequential" => false,
        "scattered" => true,
        _ => return None,
    };
    let seed = number(fields.next()?)?;
    if !(1..=1048576).contains(&n)
        || !(1..=1048576).contains(&districts)
        || !districts.is_power_of_two()
        || fields.next().is_some()
    {
        return None;
    }
    Some((n as usize, districts as usize, scattered, seed))
}

fn main() -> ExitCode {
    let Some((n, districts, scattered, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    #[cfg(margin)]
    let mut margins = vec![0i32; districts];
    #[cfg(not(margin))]
    let mut counts = vec![(0i32, 0i32); districts];
    let mut total = 0u64;
    for i in 0..n {
        state = state
            .wrapping_mul(2862933555777941757)
            .wrapping_add(3037000493);
        let index = if scattered { (state >> 44) as usize } else { i };
        let district = index & (districts - 1);
        let a = ((state >> 36) & 31) as i32;
        let b = ((state >> 28) & 31) as i32;
        // No candidate can receive more than 31 * 2^20 votes.
        #[cfg(margin)]
        {
            let lead = &mut margins[district];
            *lead += a - b;
            total += u64::from(lead.unsigned_abs());
        }
        #[cfg(not(margin))]
        {
            let (first, second) = &mut counts[district];
            *first += a;
            *second += b;
            total += u64::from(first.abs_diff(*second));
        }
    }
    println!("{total}");
    ExitCode::SUCCESS
}
