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
    let k = number()?;
    let mut state = number()?;
    if !(1..=524288).contains(&n) || !(1..=16777216).contains(&k) || fields.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let draws = (0..n).map(|_| {
        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
        ((u64::from(state) * u64::from(k)) >> 32) as u32
    });
    let mut pairs = 0u64;
    #[cfg(sorted)]
    {
        let mut keys: Vec<u32> = draws.collect();
        keys.sort_unstable();
        for run in keys.chunk_by(|x, y| x == y) {
            let count = run.len() as u64;
            pairs += count * (count - 1) / 2;
        }
    }
    #[cfg(not(sorted))]
    {
        let mut counts = vec![0u32; k as usize];
        for key in draws {
            let count = &mut counts[key as usize];
            pairs += u64::from(*count);
            *count += 1;
        }
    }
    println!("{pairs}");
    Ok(())
}
