use std::io::{self, Read};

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
    let mut n = number()?;
    let a = number()?;
    let b = number()?;
    let mut x = number()?;
    if n > 1_000_000_000 || fields.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }

    #[cfg(composed)]
    {
        let (mut m, mut c) = (a, b);
        for _ in 0..3 {
            c = m.wrapping_mul(c).wrapping_add(c);
            m = m.wrapping_mul(m);
        }
        while n >= 8 {
            x = m.wrapping_mul(x).wrapping_add(c);
            n -= 8;
        }
    }
    while n != 0 {
        x = a.wrapping_mul(x).wrapping_add(b);
        n -= 1;
    }
    println!("{x}");
    Ok(())
}
