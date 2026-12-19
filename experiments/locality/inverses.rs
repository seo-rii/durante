// Compute reciprocal checksums, preserving zero entries.
use std::io::{self, Read};

const PRIME: u64 = 754974721;

fn reciprocal(x: u64) -> u64 {
    // Each remainder is its corresponding coefficient times x modulo PRIME.
    let (mut a, mut b) = (PRIME as i64, x as i64);
    let (mut u, mut v) = (0i64, 1i64);
    while b != 0 {
        let q = a / b;
        (a, b) = (b, a % b);
        (u, v) = (v, u - q * v);
    }
    if u < 0 {
        u += PRIME as i64;
    }
    u as u64
}

fn main() -> io::Result<()> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input)?;
    let mut fields = input.split_ascii_whitespace();
    let mut number = || {
        fields
            .next()
            .filter(|s| s.as_bytes().iter().all(u8::is_ascii_digit))
            .and_then(|s| s.parse::<u32>().ok())
            .ok_or(io::ErrorKind::InvalidData)
    };
    let n = number()? as usize;
    let mode = number()?;
    let mut state = number()?;
    if n == 0 || n > 196608 || mode > 1 || fields.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let mut values = vec![0u64; n];
    for x in &mut values {
        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
        if state & 31 != 0 {
            *x = if mode == 0 {
                1 + ((state >> 5) & 3) as u64
            } else {
                1 + state as u64 % (PRIME - 1)
            };
        }
    }

    #[cfg(batch)]
    {
        let mut prefix = vec![0u64; n];
        let mut product = 1;
        for (p, &x) in prefix.iter_mut().zip(&values) {
            *p = product;
            if x != 0 {
                product = product * x % PRIME;
            }
        }
        let mut inv = reciprocal(product);
        for (x, &p) in values.iter_mut().zip(&prefix).rev() {
            if *x != 0 {
                let value = *x;
                *x = p * inv % PRIME;
                inv = inv * value % PRIME;
            }
        }
    }
    #[cfg(not(batch))]
    for x in &mut values {
        if *x != 0 {
            *x = reciprocal(*x);
        }
    }

    let (mut total, mut weighted) = (0u64, 0u64);
    for (i, &x) in values.iter().enumerate() {
        total += x;
        weighted += x * (i as u64 + 1);
    }
    println!("{total} {weighted}");
    Ok(())
}
