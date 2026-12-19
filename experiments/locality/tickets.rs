use std::io::{self, Read};

fn mix(x: u32) -> u32 {
    let x = (x ^ (x >> 16)).wrapping_mul(0x7feb352d);
    let x = (x ^ (x >> 15)).wrapping_mul(0x846ca68b);
    x ^ (x >> 16)
}

fn main() -> io::Result<()> {
    let mut text = String::new();
    io::stdin().read_to_string(&mut text)?;
    let mut fields = text.split_ascii_whitespace();
    let mut number = || {
        fields
            .next()
            .filter(|s| s.as_bytes().iter().all(u8::is_ascii_digit))
            .and_then(|s| s.parse::<u32>().ok())
            .ok_or(io::ErrorKind::InvalidData)
    };
    let (n, q, order, seed) = (number()?, number()?, number()?, number()?);
    if fields.next().is_some()
        || !(2..=1 << 20).contains(&n)
        || !n.is_power_of_two()
        || !(64..=1 << 18).contains(&q)
        || !q.is_power_of_two()
        || order > 1
    {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let mut ends = Vec::with_capacity(n as usize);
    let mut end = 0u64;
    for p in 0..n / 2 {
        let first = (mix(seed ^ (0x80000000 | p)) % 9) * 8192;
        ends.push(end + u64::from(first));
        end += 65536;
        ends.push(end);
    }
    let segment = end / 64;
    let step = if order == 1 { 0x9e3779b9 } else { 1 };
    let ticket = |i: u32| {
        let j = i.wrapping_mul(step) & (q - 1);
        u64::from(j / (q / 64)) * segment + (u64::from(mix(seed ^ j)) & (segment - 1))
    };

    let (mut sum, mut weighted) = (0u64, 0u64);
    #[cfg(sweep)]
    {
        let mut queries: Vec<_> = (0..q).map(|i| (ticket(i), i)).collect();
        queries.sort_unstable();
        let mut owner = 0;
        for (t, i) in queries {
            while ends[owner] <= t {
                owner += 1;
            }
            sum += owner as u64 + 1;
            weighted += (owner as u64 + 1) * u64::from(i + 1);
        }
    }
    #[cfg(not(sweep))]
    for i in 0..q {
        let t = ticket(i);
        let owner = ends.partition_point(|&end| end <= t) as u64;
        sum += owner + 1;
        weighted += (owner + 1) * u64::from(i + 1);
    }
    println!("{sum} {weighted}");
    Ok(())
}
