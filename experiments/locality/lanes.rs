// Sum travel and waiting times for departures assigned cyclically to routes.
use std::io::{self, Read};

struct Gate {
    travel: u32,
    opening: u32,
}

impl Gate {
    fn cross(&self, t: u32) -> u32 {
        (t + self.travel).max(self.opening)
    }
}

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
    let (n, width, stages, mut state) = (number()?, number()? as usize, number()?, number()?);
    if !(1..=2097152).contains(&n)
        || !(1..=1024).contains(&width)
        || n as usize % width != 0
        || stages > 8
        || fields.next().is_some()
    {
        return Err("invalid parameters");
    }

    let mut arrivals: Vec<_> = (0..n).collect();
    let mut gates = Vec::with_capacity(width);
    let mut next = || {
        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
        state
    };
    for _ in 0..stages {
        gates.clear();
        for _ in 0..width {
            gates.push(Gate {
                travel: next() >> 24,
                opening: ((u64::from(next()) * u64::from(n)) >> 32) as u32,
            });
        }
        #[cfg(sweep)]
        for group in arrivals.chunks_exact_mut(width) {
            for (time, gate) in group.iter_mut().zip(&gates) {
                *time = gate.cross(*time);
            }
        }
        #[cfg(not(sweep))]
        for (lane, gate) in gates.iter().enumerate() {
            for time in arrivals[lane..].iter_mut().step_by(width) {
                *time = gate.cross(*time);
            }
        }
    }

    let (mut total, mut weighted) = (0, 0);
    for (i, time) in arrivals.into_iter().enumerate() {
        let delay = u64::from(time - i as u32);
        total += delay;
        weighted += (i as u64 + 1) * delay;
    }
    println!("{total} {weighted}");
    Ok(())
}
