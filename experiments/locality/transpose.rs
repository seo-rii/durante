use std::io::{self, Read, Write};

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
    let rows = number()? as usize;
    let cols = number()? as usize;
    let pad = number()? as usize;
    let mut state = number()?;
    if !(1..=2048).contains(&rows)
        || !(1..=2048).contains(&cols)
        || pad > 1
        || fields.next().is_some()
    {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let stride = cols + pad;
    let mut src = vec![0u32; rows * stride];
    let mut dst = vec![0u32; cols * rows];
    for row in src.chunks_exact_mut(stride) {
        for x in &mut row[..cols] {
            state = state.wrapping_add(2654435761);
            *x = state;
        }
    }

    let mut copy = |i0, i1, j0, j1| {
        for j in j0..j1 {
            for i in i0..i1 {
                dst[j * rows + i] = src[i * stride + j];
            }
        }
    };
    #[cfg(blocked)]
    {
        const TILE: usize = 32;
        for j in (0..cols).step_by(TILE) {
            for i in (0..rows).step_by(TILE) {
                copy(i, (i + TILE).min(rows), j, (j + TILE).min(cols));
            }
        }
    }
    #[cfg(not(blocked))]
    copy(0, rows, 0, cols);

    let mut total = 0u64;
    for (k, &x) in dst.iter().enumerate() {
        total = total.wrapping_add((k as u64 + 1) * u64::from(x));
    }
    writeln!(io::stdout().lock(), "{total}")
}
