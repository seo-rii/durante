use std::io::{self, Read};

fn main() -> io::Result<()> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input)?;
    let mut fields = input.split_ascii_whitespace();
    let mut number = |maximum| {
        fields
            .next()
            .and_then(|s| s.parse::<usize>().ok())
            .filter(|&value| value <= maximum)
            .ok_or(io::ErrorKind::InvalidData)
    };
    let n = number(448)?;
    let limit = number(65599)?;
    let mut weights = vec![0; n];
    for w in &mut weights {
        *w = number(65599)?;
    }
    if fields.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }

    #[cfg(word)]
    let total = {
        let last = limit / 64;
        let mut bits = vec![0u64; last + 1];
        bits[0] = 1;
        for w in weights {
            if w > limit {
                continue;
            }
            let q = w / 64;
            let r = w % 64;
            if r == 0 {
                for i in (q..=last).rev() {
                    bits[i] |= bits[i - q];
                }
            } else {
                for i in (q + 1..=last).rev() {
                    bits[i] |= (bits[i - q] << r) | (bits[i - q - 1] >> (64 - r));
                }
                bits[q] |= bits[0] << r;
            }
        }
        // Excess bits in the last word cannot reach a smaller sum.
        bits[last] &= u64::MAX >> (63 - limit % 64);
        bits.iter().map(|word| word.count_ones()).sum::<u32>()
    };
    #[cfg(not(word))]
    let total = {
        let mut state = vec![0u8; limit + 1];
        state[0] = 1;
        for w in weights {
            for i in (w..=limit).rev() {
                state[i] |= state[i - w];
            }
        }
        state.iter().map(|&value| u32::from(value)).sum::<u32>()
    };
    println!("{}", total - 1);
    Ok(())
}
