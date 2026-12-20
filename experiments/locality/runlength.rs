// Encoded byte count (symbol + base-128 length) and sum of exclusive run ends.
use std::io::{self, Read};

fn main() -> Result<(), &'static str> {
    let mut input = String::new();
    io::stdin()
        .read_to_string(&mut input)
        .map_err(|_| "stdin")?;
    let mut fields = input.split_ascii_whitespace();
    let mut number = || {
        let s = fields.next().ok_or("missing number")?;
        if !s.bytes().all(|b| b.is_ascii_digit()) {
            return Err("invalid number");
        }
        s.parse::<u32>().map_err(|_| "invalid number")
    };
    let (n, rate, mut state) = (number()? as usize, number()?, number()?);
    if !(1..=1048576).contains(&n) || rate > 65536 || fields.next().is_some() {
        return Err("invalid parameters");
    }

    let mut value = 0;
    let bytes: Vec<_> = (0..n)
        .map(|_| {
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            if state >> 16 < rate {
                value = (state >> 8) as u8;
            }
            value
        })
        .collect();

    let (mut start, mut size, mut checksum) = (0, 0, 0u64);
    let mut finish = |end: usize| {
        let length = end - start;
        size += 2 + u32::from(length >= 128) + u32::from(length >= 16384);
        checksum += end as u64;
        start = end;
    };
    let mut i = 1;
    #[cfg(word)]
    {
        const LOW: u64 = 0x7f7f7f7f7f7f7f7f;
        let load = |j: usize| u64::from_le_bytes(bytes[j..j + 8].try_into().unwrap());
        while i + 8 <= n {
            let diff = load(i) ^ load(i - 1);
            // Each unequal byte sets its high bit. The additions cannot carry into adjacent bytes.
            let mut mask = (((diff & LOW) + LOW) | diff) & !LOW;
            while mask != 0 {
                finish(i + mask.trailing_zeros() as usize / 8);
                mask &= mask - 1;
            }
            i += 8;
        }
    }
    while i < n {
        if bytes[i] != bytes[i - 1] {
            finish(i);
        }
        i += 1;
    }
    finish(n);
    println!("{size} {checksum}");
    Ok(())
}
