// Multiply two dense square matrices. Only the right operand can have padding.
use std::io::{self, Read};

fn entry(offset: usize, seed: u32) -> u32 {
    let x = seed.wrapping_add(offset as u32).wrapping_mul(0x9e3779b9);
    let x = (x ^ (x >> 16)).wrapping_mul(0x85ebca6b);
    x ^ (x >> 13)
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
    let pad = number()? as usize;
    let seed = number()?;
    if n == 0 || n > 512 || pad > 1 || fields.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let stride = n + pad;
    let mut a = vec![0u32; n * n];
    let mut b = vec![0u32; n * stride];
    let mut c = vec![0u32; n * n];
    for i in 0..n {
        for j in 0..n {
            a[i * n + j] = entry(i * n + j, seed);
            b[i * stride + j] = entry(n * n + i * n + j, seed);
        }
    }

    for (left, out) in a.chunks_exact(n).zip(c.chunks_exact_mut(n)) {
        #[cfg(row)]
        for (&scale, right) in left.iter().zip(b.chunks_exact(stride)) {
            for (cell, &v) in out.iter_mut().zip(right) {
                *cell = cell.wrapping_add(scale.wrapping_mul(v));
            }
        }
        #[cfg(not(row))]
        for (j, cell) in out.iter_mut().enumerate() {
            let mut sum = 0u32;
            for (&v, right) in left.iter().zip(b.chunks_exact(stride)) {
                sum = sum.wrapping_add(v.wrapping_mul(right[j]));
            }
            *cell = sum;
        }
    }

    let mut fingerprint = 0u32;
    let mut trace = 0u32;
    for (i, values) in c.chunks_exact(n).enumerate() {
        let mut row = 0u32;
        for (j, &v) in values.iter().enumerate() {
            row = row.wrapping_add((2 * j as u32 + 3).wrapping_mul(v));
        }
        fingerprint = fingerprint.wrapping_add((2 * i as u32 + 1).wrapping_mul(row));
        trace = trace.wrapping_add(values[i]);
    }
    println!("{fingerprint} {trace}");
    Ok(())
}
