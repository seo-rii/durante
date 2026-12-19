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
    let queries = number()?;
    let distance = number()?;
    let seed = number()?;
    let shuffled = number()?;
    if !n.is_power_of_two()
        || n > 262144
        || !(1..=65536).contains(&queries)
        || !distance.is_power_of_two()
        || distance > 256
        || shuffled > 1
        || fields.next().is_some()
    {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let slot = |i: u32| {
        if shuffled == 0 {
            return i;
        }
        let x = i.wrapping_mul(2654435761).wrapping_add(seed) & (n - 1);
        (x ^ (x >> 9)).wrapping_mul(2246822507) & (n - 1)
    };
    #[cfg(lift)]
    let levels = distance.ilog2() + 1;
    #[cfg(not(lift))]
    let levels = 1;
    let mut up = vec![0u32; (n * levels) as usize];
    let mut label = vec![0u32; n as usize];
    for i in 0..n {
        let at = slot(i) as usize;
        label[at] = i;
        up[at] = slot(if i % 512 == 0 { 0 } else { i - 1 });
    }
    #[cfg(lift)]
    for level in 1..levels {
        let (prev, tail) = up.split_at_mut((level * n) as usize);
        let last = &prev[prev.len() - n as usize..];
        for (entry, &parent) in tail.iter_mut().zip(last) {
            *entry = last[parent as usize];
        }
    }

    let mut state = seed;
    let mut answer = 0;
    let mut roots = 0u32;
    let mut total = 0u64;
    for i in 0..queries {
        state = state.wrapping_mul(1103515245).wrapping_add(12345);
        let mut at = slot(((state >> 14) ^ answer) & (n - 1));
        let code = i.wrapping_mul(40503).wrapping_add(seed) & 65535;
        let steps = 1 + ((code ^ (code >> 7)) & (distance - 1));
        #[cfg(lift)]
        {
            let mut bits = steps;
            let mut level = 0;
            while bits != 0 {
                if bits & 1 != 0 {
                    at = up[(level * n + at) as usize];
                }
                bits >>= 1;
                level += 1;
            }
        }
        #[cfg(not(lift))]
        for _ in 0..steps {
            at = up[at as usize];
        }
        answer = label[at as usize];
        roots += u32::from(answer == 0);
        total += u64::from(i + 1) * u64::from(answer);
    }
    println!("{roots} {total}");
    Ok(())
}
