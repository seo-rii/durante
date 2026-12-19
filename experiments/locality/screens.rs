// Sum all complete vertical windows in a generated grayscale image.
use std::io::{self, Read};

fn factor(seed: u32, index: usize) -> u32 {
    1 + ((seed ^ index as u32).wrapping_mul(0x9e3779b9) >> 24)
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
    let h = number()? as usize;
    let w = number()? as usize;
    let k = number()? as usize;
    let pad = number()? as usize;
    let seed = number()?;
    if w == 0 || w > 1024 || h > 4096 || k == 0 || k > h || pad > 1 || fields.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let stride = w + pad;
    let across: Vec<_> = (0..w).map(|x| factor(seed, 2 * x + 1)).collect();
    let mut image = vec![0u32; h * stride];
    for (y, line) in image.chunks_exact_mut(stride).enumerate() {
        let scale = factor(seed, 2 * y);
        for (pixel, value) in line.iter_mut().zip(&across) {
            *pixel = scale * value;
        }
    }

    let (mut total, mut weighted) = (0u64, 0u64);
    let rows = image.chunks_exact(stride);
    #[cfg(row)]
    {
        let mut sums = vec![0u32; w];
        for line in rows.clone().take(k - 1) {
            for (sum, pixel) in sums.iter_mut().zip(line) {
                *sum += pixel;
            }
        }
        for (t, (bottom, top)) in rows.clone().skip(k - 1).zip(rows).enumerate() {
            for (x, ((sum, enter), leave)) in sums.iter_mut().zip(bottom).zip(top).enumerate() {
                *sum += enter;
                total += u64::from(*sum);
                weighted = weighted.wrapping_add(u64::from(*sum) * (t * w + x + 1) as u64);
                *sum -= leave;
            }
        }
    }
    #[cfg(not(row))]
    for x in 0..w {
        let mut sum: u32 = rows.clone().take(k - 1).map(|line| line[x]).sum();
        for (t, (bottom, top)) in rows.clone().skip(k - 1).zip(rows.clone()).enumerate() {
            sum += bottom[x];
            total += u64::from(sum);
            weighted = weighted.wrapping_add(u64::from(sum) * (t * w + x + 1) as u64);
            sum -= top[x];
        }
    }
    println!("{total} {weighted}");
    Ok(())
}
