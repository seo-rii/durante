use std::io::{self, Read};

#[cfg(byte)]
fn byte_sort(keys: &mut Vec<u32>) {
    let mut scratch = vec![0u32; keys.len()];
    for shift in (0..32).step_by(8) {
        let digit = |key: u32| ((key >> shift) & 255) as usize;
        let mut next = [0usize; 256];
        for &key in keys.iter() {
            next[digit(key)] += 1;
        }
        let mut start = 0;
        for count in &mut next {
            let length = *count;
            *count = start;
            start += length;
        }
        for &key in keys.iter() {
            let index = &mut next[digit(key)];
            scratch[*index] = key;
            *index += 1;
        }
        std::mem::swap(keys, &mut scratch);
    }
}

fn main() -> io::Result<()> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input)?;
    let mut fields = input.split_ascii_whitespace();
    let mut number = || {
        fields
            .next()
            .filter(|s| s.as_bytes().iter().all(u8::is_ascii_digit))
            .and_then(|s| s.parse::<u64>().ok())
            .ok_or(io::ErrorKind::InvalidData)
    };
    let n = number()?;
    let mut state = number()?;
    if !(1..=1048576).contains(&n) || fields.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let mut keys: Vec<u32> = (0..n)
        .map(|_| {
            state = state
                .wrapping_mul(6364136223846793005)
                .wrapping_add(1442695040888963407);
            (state >> 32) as u32
        })
        .collect();

    #[cfg(byte)]
    byte_sort(&mut keys);
    #[cfg(not(byte))]
    keys.sort_unstable();

    let mut checksum = 0u64;
    for (i, key) in keys.iter().enumerate() {
        checksum = checksum.wrapping_add((i as u64 + 1) * u64::from(*key));
    }
    println!("{checksum}");
    Ok(())
}
