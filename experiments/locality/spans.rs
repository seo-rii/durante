// Count cells covered by one or more intervals and by two or more intervals.
use std::io::{self, Read};

fn main() -> Result<(), &'static str> {
    let mut input = String::new();
    io::stdin()
        .read_to_string(&mut input)
        .map_err(|_| "stdin")?;
    let mut fields = input.split_ascii_whitespace();
    let mut number = || {
        let s = fields.next().ok_or("missing number")?;
        if !s.bytes().all(|b| b.is_ascii_digit()) {
            return Err("invalid number");
        }
        s.parse::<u32>().map_err(|_| "invalid number")
    };
    let (n, scale, mut state) = (number()?, number()?, number()?);
    if !(1..=131072).contains(&n) || !(1..=64).contains(&scale) || fields.next().is_some() {
        return Err("invalid parameters");
    }

    #[cfg(sweep)]
    let mut events = Vec::with_capacity((2 * n) as usize);
    #[cfg(not(sweep))]
    let mut delta = vec![0i32; (n * scale + 1) as usize];
    let mut next = || {
        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
        state
    };
    for _ in 0..n {
        let left = ((u64::from(next()) * u64::from(n)) >> 32) as u32;
        let right = n.min(left + 1 + (next() >> 30));
        #[cfg(sweep)]
        {
            events.push((scale * left) << 1);
            events.push(((scale * right) << 1) | 1);
        }
        #[cfg(not(sweep))]
        {
            delta[(scale * left) as usize] += 1;
            delta[(scale * right) as usize] -= 1;
        }
    }

    let (mut covered, mut doubled, mut active) = (0u32, 0u32, 0i32);
    #[cfg(sweep)]
    {
        events.sort_unstable();
        let mut previous = 0;
        for event in events {
            let position = event >> 1;
            if active > 0 {
                covered += position - previous;
            }
            if active > 1 {
                doubled += position - previous;
            }
            active += if event & 1 == 1 { -1 } else { 1 };
            previous = position;
        }
    }
    #[cfg(not(sweep))]
    for step in delta {
        active += step;
        covered += u32::from(active > 0);
        doubled += u32::from(active > 1);
    }
    println!("{covered} {doubled}");
    Ok(())
}
