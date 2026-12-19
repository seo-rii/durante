use std::io::{self, Read, Write};

fn draw(state: &mut u32) -> u32 {
    *state = state.wrapping_mul(1664525).wrapping_add(1013904223);
    *state >> 16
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
    let q = number()?;
    let mut state = number()?;
    if !(1..=524288).contains(&n) || !(1..=512).contains(&q) || fields.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let mut queries = !state;
    let mut values = Vec::with_capacity(n as usize);
    for _ in 0..n {
        values.push(draw(&mut state));
    }
    #[cfg(sorted)]
    values.sort_unstable();
    let mut output = io::BufWriter::new(io::stdout().lock());
    for _ in 0..q {
        let t = draw(&mut queries);
        #[cfg(sorted)]
        let count = values.partition_point(|&x| x <= t);
        #[cfg(not(sorted))]
        let count: u32 = values.iter().map(|&x| u32::from(x <= t)).sum();
        writeln!(output, "{count}")?;
    }
    output.flush()
}
