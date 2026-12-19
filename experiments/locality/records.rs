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
    let laps = number()?;
    let seed = number()?;
    let shuffled = number()?;
    if !n.is_power_of_two()
        || n > 2097152
        || laps == 0
        || laps > 4194304 / n
        || shuffled > 1
        || fields.next().is_some()
    {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let mut score = Vec::with_capacity(n as usize);
    let mut mentor = Vec::with_capacity(n as usize);
    let mut order = Vec::with_capacity(n as usize);
    let bits = n.trailing_zeros();
    let mut state = seed;
    for i in 0..n {
        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
        score.push((((8 * i) >> bits) << 16) + (state >> 16));
        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
        mentor.push(((u64::from(state) * u64::from(n)) >> 32) as u32);
        order.push(if shuffled == 1 {
            (i ^ (i >> 7)).wrapping_mul(2654435761).wrapping_add(seed) & (n - 1)
        } else {
            i
        });
    }

    #[cfg(cached)]
    let wins: Vec<bool> = mentor
        .iter()
        .enumerate()
        .map(|(id, &other)| score[id] > score[other as usize])
        .collect();
    let mut runs = 0u32;
    let mut length = 0u32;
    let mut longest = 0u32;
    for _ in 0..laps {
        for &player in &order {
            let id = player as usize;
            #[cfg(cached)]
            let won = wins[id];
            #[cfg(not(cached))]
            let won = score[id] > score[mentor[id] as usize];
            if won {
                length += 1;
                longest = longest.max(length);
            } else {
                runs += u32::from(length != 0);
                length = 0;
            }
        }
    }
    runs += u32::from(length != 0);
    println!("{runs} {longest}");
    Ok(())
}
