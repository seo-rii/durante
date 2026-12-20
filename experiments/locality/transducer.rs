// Sum the emissions of a rolling checksum on a seeded four-symbol stream.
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
    let (n, width, steps, mut seed) = (number()?, number()?, number()?, number()?);
    if n > 524288
        || !(1..=n).contains(&width)
        || n % width != 0
        || steps > 1048576
        || seed == 0
        || fields.next().is_some()
    {
        return Err("invalid parameters");
    }

    let row = |u: u32| -> [(u32, u32); 4] {
        let base = u - u % width;
        std::array::from_fn(|digit| {
            let d = digit as u32;
            let v = base + (31 * u + d + 1) % width;
            let score = (u + 1).wrapping_mul(v + 1).wrapping_add(d + 1);
            (v, score)
        })
    };
    #[cfg(separate)]
    let (destinations, scores): (Vec<_>, Vec<_>) = (0..n)
        .map(row)
        .map(|r| (r.map(|e| e.0), r.map(|e| e.1)))
        .unzip();
    #[cfg(not(separate))]
    let table: Vec<_> = (0..n).map(row).collect();

    let mut state = (seed % n) as usize;
    let mut total = 0u64;
    for _ in 0..steps {
        seed ^= seed << 13;
        seed ^= seed >> 17;
        seed ^= seed << 5;
        let digit = (seed >> 30) as usize;
        #[cfg(separate)]
        let (next, score) = (destinations[state][digit], scores[state][digit]);
        #[cfg(not(separate))]
        let (next, score) = table[state][digit];
        total += u64::from(score);
        state = next as usize;
    }
    println!("{total} {state}");
    Ok(())
}
