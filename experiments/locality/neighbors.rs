#[cfg(tree)]
use std::collections::BTreeSet;
use std::io::{self, Read};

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
    let n = number()?;
    let q = number()?;
    let seed = number()?;
    let shuffled = number()?;
    if !(1..=524288).contains(&n)
        || !q.is_power_of_two()
        || !(2..=262144).contains(&q)
        || shuffled > 1
        || fields.next().is_some()
    {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let departures: Vec<u32> = (0..n)
        .map(|i| 8 * i + 2 + (seed.wrapping_add(i.wrapping_mul(2654435761)) >> 30))
        .collect();
    #[cfg(tree)]
    let index: BTreeSet<u32> = departures.iter().copied().collect();
    let mut requests = Vec::with_capacity(q as usize);
    for i in 0..q {
        let rank = if shuffled == 1 {
            (i ^ (i >> 9)).wrapping_mul(2246822519).wrapping_add(seed) & (q - 1)
        } else {
            i
        };
        requests.push((u64::from(8 * n) * u64::from(rank) / u64::from(q - 1)) as u32);
    }

    let mut exact = 0u32;
    let mut missed = 0u32;
    let mut wait = 0u64;
    for (i, &t) in requests.iter().enumerate() {
        #[cfg(tree)]
        let next = index.range(t..).next();
        #[cfg(not(tree))]
        let next = departures.get(departures.partition_point(|&d| d < t));
        if let Some(&d) = next {
            exact += u32::from(d == t);
            wait += (i as u64 + 1) * u64::from(d - t);
        } else {
            missed += 1;
        }
    }
    println!("{exact} {missed} {wait}");
    Ok(())
}
