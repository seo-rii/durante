use std::io::{self, Read};

#[cfg(bits)]
fn length(a: &[u8], b: &[u8]) -> u32 {
    let words = b.len().div_ceil(64);
    let mut row = vec![0u64; words];
    let mut masks = vec![vec![0u64; words]; 26];
    for (j, &c) in b.iter().enumerate() {
        masks[usize::from(c - b'A')][j / 64] |= 1u64 << (j % 64);
    }
    for &c in a {
        let mask = &masks[usize::from(c - b'A')];
        // Propagate the shift carry and subtraction borrow independently.
        let mut carry = 1;
        let mut borrow = 0;
        for (cell, &matches) in row.iter_mut().zip(mask) {
            let x = *cell | matches;
            let y = (*cell << 1) | carry;
            carry = *cell >> 63;
            let (diff, b1) = x.overflowing_sub(y);
            let (diff, b2) = diff.overflowing_sub(borrow);
            *cell = x & !diff;
            borrow = u64::from(b1 | b2);
        }
    }
    row.iter().map(|v| v.count_ones()).sum()
}

#[cfg(not(bits))]
fn length(a: &[u8], b: &[u8]) -> u32 {
    let mut row = vec![0; b.len()];
    for &c in a {
        let mut diagonal = 0;
        let mut left = 0;
        for (cell, &other) in row.iter_mut().zip(b) {
            let up = *cell;
            left = if c == other {
                diagonal + 1
            } else {
                left.max(up)
            };
            diagonal = up;
            *cell = left;
        }
    }
    row[b.len() - 1]
}

fn main() -> io::Result<()> {
    let mut input = Vec::new();
    io::stdin().read_to_end(&mut input)?;
    let mut fields = input
        .split(|c| c.is_ascii_whitespace() || *c == 11)
        .filter(|s| !s.is_empty());
    let mut word = || {
        fields
            .next()
            .filter(|s| s.len() <= 10000 && s.iter().all(u8::is_ascii_uppercase))
            .ok_or(io::ErrorKind::InvalidData)
    };
    let a = word()?;
    let b = word()?;
    if fields.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }
    println!("{}", length(a, b));
    Ok(())
}
