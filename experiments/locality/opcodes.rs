// Evaluate a bytecode tape with one 32-bit accumulator.
use std::io::{self, Read};

#[cfg_attr(table, inline(never))]
fn add(x: u32) -> u32 {
    x.wrapping_add(0x9e3779b9)
}

#[cfg_attr(table, inline(never))]
fn toggle(x: u32) -> u32 {
    x ^ 0xa5a5a5a5
}

#[cfg_attr(table, inline(never))]
fn multiply(x: u32) -> u32 {
    x.wrapping_mul(33)
}

#[cfg_attr(table, inline(never))]
fn rotate(x: u32) -> u32 {
    x.rotate_left(7)
}

#[cfg_attr(table, inline(never))]
fn subtract(x: u32) -> u32 {
    x.wrapping_sub(0x6d2b79f5)
}

#[cfg_attr(table, inline(never))]
fn invert(x: u32) -> u32 {
    !x
}

#[cfg_attr(table, inline(never))]
fn fold(x: u32) -> u32 {
    x ^ (x >> 16)
}

#[cfg_attr(table, inline(never))]
fn reverse_bytes(x: u32) -> u32 {
    x.swap_bytes()
}

#[cfg(table)]
const HANDLERS: [fn(u32) -> u32; 8] = [
    add,
    toggle,
    multiply,
    rotate,
    subtract,
    invert,
    fold,
    reverse_bytes,
];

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
    let repeats = number()?;
    let mut x = number()?;
    let tape = fields.next().ok_or(io::ErrorKind::InvalidData)?.as_bytes();
    if !(1..=96).contains(&repeats)
        || tape.len() > 32768
        || fields.next().is_some()
        || !tape.iter().all(|c| (b'0'..=b'7').contains(c))
    {
        return Err(io::ErrorKind::InvalidData.into());
    }

    for _ in 0..repeats {
        for &c in tape {
            #[cfg(table)]
            {
                x = HANDLERS[(c - b'0') as usize](x);
            }
            #[cfg(not(table))]
            {
                x = match c {
                    b'0' => add(x),
                    b'1' => toggle(x),
                    b'2' => multiply(x),
                    b'3' => rotate(x),
                    b'4' => subtract(x),
                    b'5' => invert(x),
                    b'6' => fold(x),
                    b'7' => reverse_bytes(x),
                    _ => return Err(io::ErrorKind::InvalidData.into()),
                };
            }
        }
    }
    println!("{x}");
    Ok(())
}
