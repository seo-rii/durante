use std::io::{self, Read};

#[cfg(binary)]
fn divisor(mut a: u32, mut b: u32) -> u32 {
    let shift = (a | b).trailing_zeros();
    a >>= a.trailing_zeros();
    loop {
        b >>= b.trailing_zeros();
        if a > b {
            std::mem::swap(&mut a, &mut b);
        }
        b -= a;
        if b == 0 {
            return a << shift;
        }
    }
}

#[cfg(not(binary))]
fn divisor(mut a: u32, mut b: u32) -> u32 {
    while b != 0 {
        (a, b) = (b, a % b);
    }
    a
}

fn main() -> io::Result<()> {
    let mut input = String::new();
    io::stdin().take((2 << 20) + 1).read_to_string(&mut input)?;
    if input.len() > 2 << 20 {
        return Err(io::ErrorKind::InvalidData.into());
    }
    let mut words = input.split_ascii_whitespace();
    let mut number = || {
        words
            .next()
            .filter(|s| !s.starts_with('+'))
            .and_then(|s| s.parse::<u32>().ok())
            .filter(|&x| x > 0)
            .ok_or(io::ErrorKind::InvalidData)
    };
    let n = number()?;
    if n > 65536 {
        return Err(io::ErrorKind::InvalidData.into());
    }
    let mut checksum = 0u64;
    for i in 1..=n {
        checksum += u64::from(i) * u64::from(divisor(number()?, number()?));
    }
    if words.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }
    println!("{checksum}");
    Ok(())
}
