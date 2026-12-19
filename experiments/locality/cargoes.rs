use std::io::{self, Read};

struct Booking {
    start: u32,
    stop: u32,
    weight: i32,
}

#[cfg(sweep)]
fn peak(rows: &mut [Booking]) -> i64 {
    // Negative changes precede positive changes at the same time.
    let mut events = Vec::with_capacity(2 * rows.len());
    for row in rows {
        events.push((row.start, row.weight));
        events.push((row.stop, -row.weight));
    }
    events.sort_unstable();
    let mut load = 0;
    let mut best = 0;
    for (_, change) in events {
        load += i64::from(change);
        best = best.max(load);
    }
    best
}

#[cfg(not(sweep))]
fn peak(rows: &mut [Booking]) -> i64 {
    use std::cmp::Reverse;
    use std::collections::BinaryHeap;

    rows.sort_unstable_by_key(|row| row.start);
    let mut active = BinaryHeap::new();
    let mut load = 0;
    let mut best = 0;
    for row in rows {
        while let Some(&Reverse((stop, weight))) = active.peek() {
            if stop > row.start {
                break;
            }
            load -= i64::from(weight);
            active.pop();
        }
        active.push(Reverse((row.stop, row.weight)));
        load += i64::from(row.weight);
        best = best.max(load);
    }
    best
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
    let n = number()?;
    let mut state = number()?;
    let span = number()?;
    let mixed = number()?;
    if !(1..=65536).contains(&n)
        || !(1..=8192).contains(&span)
        || mixed > 1
        || fields.next().is_some()
    {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let mut next = || {
        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
        state
    };
    let mut rows = Vec::with_capacity(n as usize);
    for i in 0..n {
        let x = next();
        let start = i / 4;
        rows.push(Booking {
            start,
            stop: start + 1 + (x >> 19) % span,
            weight: 524288 + (x & 524287) as i32,
        });
    }
    if mixed == 1 {
        for i in (1..n).rev() {
            rows.swap(i as usize, (next() % (i + 1)) as usize);
        }
    }
    println!("{}", peak(&mut rows));
    Ok(())
}
