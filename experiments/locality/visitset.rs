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
    if !(1..=524288).contains(&n)
        || !k.is_power_of_two()
        || k > 16777216
        || state == 0
        || fields.next().is_some()
    {
        return Err(io::ErrorKind::InvalidData.into());
    }

    #[cfg(packed)]
    let words = k.div_ceil(32);
    #[cfg(not(packed))]
    let words = k;
    let mut seen = vec![0u32; words as usize];
    let mut count = 0u32;
    for _ in 0..n {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        let v = (state & (k - 1)) as usize;
        #[cfg(packed)]
        {
            let word = &mut seen[v >> 5];
            let mask = 1u32 << (v & 31);
            count += u32::from(*word & mask == 0);
            *word |= mask;
        }
        #[cfg(not(packed))]
        {
            count += u32::from(seen[v] == 0);
            seen[v] = 1;
        }
    }
    println!("{count}");
    Ok(())
}
