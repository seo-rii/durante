// Count nonempty binary prefixes, with all keys padded to 32 bits.
use std::io::{self, Read};

fn main() -> Result<(), &'static str> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).map_err(|_| "stdin")?;
    let mut fields = input.split_ascii_whitespace();
    let mut number = || {
        let s = fields.next().ok_or("missing number")?;
        if !s.bytes().all(|b| b.is_ascii_digit()) {
            return Err("invalid number");
        }
        s.parse::<u32>().map_err(|_| "invalid number")
    };
    let (n, width, mut state) = (number()? as usize, number()?, number()?);
    if n > 262144 || !(1..=32).contains(&width) || fields.next().is_some() {
        return Err("invalid parameters");
    }

    let mut keys = Vec::with_capacity(n);
    for _ in 0..n {
        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
        keys.push(state >> (32 - width));
    }
    #[cfg(sorted)]
    {
        keys.sort_unstable();
        let mut count = if n > 0 { 32 } else { 0 };
        for pair in keys.windows(2) {
            count += 32 - (pair[0] ^ pair[1]).leading_zeros();
        }
        println!("{count}");
    }
    #[cfg(not(sorted))]
    {
        let mut tree = Vec::with_capacity(1 + 32 * n);
        tree.push([0u32; 2]);
        for key in keys {
            let mut node = 0;
            for shift in (0..32).rev() {
                let bit = ((key >> shift) & 1) as usize;
                let mut child = tree[node][bit];
                if child == 0 {
                    child = tree.len() as u32;
                    tree[node][bit] = child;
                    tree.push([0; 2]);
                }
                node = child as usize;
            }
        }
        println!("{}", tree.len() - 1);
    }
    Ok(())
}
