// Find the lower median of a sequence of fixed-width integer keys.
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
    let (n, width, mut state) = (number()? as usize, number()?, number()?);
    if !(1..=524288).contains(&n) || !(1..=32).contains(&width) || fields.next().is_some() {
        return Err("invalid parameters");
    }

    let mut keys: Vec<_> = (0..n)
        .map(|_| {
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            state >> (32 - width)
        })
        .collect();
    let middle = (n - 1) / 2;
    #[cfg(select)]
    keys.select_nth_unstable(middle);
    #[cfg(not(select))]
    keys.sort_unstable();
    println!("{}", keys[middle]);
    Ok(())
}
