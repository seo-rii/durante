use std::io::{self, Read};

#[cfg(value)]
fn solve(items: &[(u32, u32)], limit: u32) -> u32 {
    let total: usize = items.iter().map(|&(_, v)| v as usize).sum();
    // An unreachable entry plus one item still fits in 32 bits.
    let mut cost = vec![limit + 1; total + 1];
    cost[0] = 0;
    let mut prefix = 0;
    for &(w, v) in items {
        let v = v as usize;
        prefix += v;
        for x in (v..=prefix).rev() {
            cost[x] = cost[x].min(cost[x - v] + w);
        }
    }
    cost.iter().rposition(|&w| w <= limit).unwrap() as u32
}

#[cfg(not(value))]
fn solve(items: &[(u32, u32)], limit: u32) -> u32 {
    let limit = limit as usize;
    let mut best = vec![0u32; limit + 1];
    for &(w, v) in items {
        let w = w as usize;
        for x in (w..=limit).rev() {
            best[x] = best[x].max(best[x - w] + v);
        }
    }
    best[limit]
}

fn main() -> io::Result<()> {
    let mut text = String::new();
    io::stdin().read_to_string(&mut text)?;
    let mut fields = text.split_ascii_whitespace();
    let mut number = |min, max| {
        fields
            .next()
            .filter(|s| s.as_bytes().iter().all(u8::is_ascii_digit))
            .and_then(|s| s.parse::<u32>().ok())
            .filter(|&x| min <= x && x <= max)
            .ok_or(io::ErrorKind::InvalidData)
    };
    let n = number(1, 256)?;
    let limit = number(0, 256 * 1024)?;
    let mut items = Vec::with_capacity(n as usize);
    for _ in 0..n {
        items.push((number(1, 1024)?, number(1, 1024)?));
    }
    if fields.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }
    println!("{}", solve(&items, limit));
    Ok(())
}
