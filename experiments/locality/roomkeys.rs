// Return true on a key issue. Every request updates the recency order.
use std::io::{self, Read};
use std::process::ExitCode;

#[cfg(queue)]
fn key_ring(n: usize, capacity: u32) -> impl FnMut(u32) -> bool {
    let mut latest = vec![0u32; n + 1];
    let mut history = Vec::<u32>::with_capacity(n);
    let mut held = 0;
    let mut head = 0;
    move |room| {
        let issue = latest[room as usize] == 0;
        if issue && held == capacity {
            // Only the newest request for each held key can remove that key.
            loop {
                let old = history[head] as usize;
                head += 1;
                if latest[old] == head as u32 {
                    latest[old] = 0;
                    break;
                }
            }
        } else if issue {
            held += 1;
        }
        history.push(room);
        latest[room as usize] = history.len() as u32;
        issue
    }
}

#[cfg(not(queue))]
fn key_ring(n: usize, capacity: u32) -> impl FnMut(u32) -> bool {
    // Slot zero is the sentinel. Each slot stores its older and newer neighbors.
    let mut links = vec![[0u32; 2]; n + 1];
    let mut held = 0;
    move |room| {
        let oldest = links[0][1];
        let issue = links[room as usize][0] == 0 && oldest != room;
        if issue && held < capacity {
            held += 1;
        } else {
            let out = if issue { oldest } else { room } as usize;
            let [older, newer] = links[out];
            links[older as usize][1] = newer;
            links[newer as usize][0] = older;
            links[out] = [0, 0];
        }
        let last = links[0][0];
        links[room as usize] = [last, 0];
        links[last as usize][1] = room;
        links[0][0] = room;
        issue
    }
}

fn parameters() -> Option<(u32, u32, u32, u32)> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).ok()?;
    let mut fields = input.split_ascii_whitespace();
    let mut number = || {
        let s = fields.next()?;
        if !s.bytes().all(|b| b.is_ascii_digit()) {
            return None;
        }
        s.parse::<u32>().ok()
    };
    let (n, capacity, window, seed) = (number()?, number()?, number()?, number()?);
    if !(1..=524288).contains(&n)
        || !(1..=n).contains(&capacity)
        || !(1..=n).contains(&window)
        || seed == 0
        || fields.next().is_some()
    {
        return None;
    }
    Some((n, capacity, window, seed))
}

fn main() -> ExitCode {
    let Some((n, capacity, window, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let mut request = key_ring(n as usize, capacity);
    let mut issues = 0u32;
    let mut weighted = 0u64;
    for i in 1..=n {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        let width = if state & 7 == 0 { n } else { window };
        let room = 1 + ((u64::from(state >> 3) * u64::from(width)) >> 29) as u32;
        if request(room) {
            issues += 1;
            weighted += u64::from(i) * u64::from(room);
        }
    }
    println!("{issues} {weighted}");
    ExitCode::SUCCESS
}
