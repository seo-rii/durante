// Accumulate the states reached after reading successive base-four digits.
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
    let (n, width, steps, mut seed) =
        (number()? as usize, number()? as usize, number()?, number()?);
    if !(1..=1048576).contains(&n)
        || !(1..=n).contains(&width)
        || n % width != 0
        || steps > 1048576
        || fields.next().is_some()
    {
        return Err("invalid parameters");
    }

    #[cfg(columns)]
    let index = |state: usize, digit: usize| digit * n + state;
    #[cfg(not(columns))]
    let index = |state: usize, digit: usize| state * 4 + digit;
    let mut table = vec![0u32; 4 * n];
    for state in 0..n {
        let base = state - state % width;
        for digit in 0..4 {
            table[index(state, digit)] = (base + (4 * state + digit) % width) as u32;
        }
    }
    let mut state = seed as usize % n;
    let mut total = 0u64;
    for _ in 0..steps {
        seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
        state = table[index(state, (seed >> 30) as usize)] as usize;
        total += state as u64;
    }
    println!("{total} {state}");
    Ok(())
}
