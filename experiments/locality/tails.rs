use std::io::{self, Read};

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
    let ranks = number()?;
    let seed = number()?;
    let shuffled = number()?;
    if !n.is_power_of_two()
        || n > 1048576
        || !ranks.is_power_of_two()
        || ranks > 65536
        || ranks > n
        || shuffled > 1
        || fields.next().is_some()
    {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let shift = n.trailing_zeros() - ranks.trailing_zeros();
    #[cfg(fenwick)]
    let mut tree = vec![0u32; ranks as usize + 1];
    #[cfg(not(fenwick))]
    let mut tails = Vec::with_capacity(ranks as usize);
    let mut best = 0;
    let mut count = 0u32;
    let mut checksum = 0u64;
    for i in 0..n {
        let mut x = i;
        if shuffled == 1 {
            x = x.wrapping_mul(0x7feb352d).wrapping_add(seed) & (n - 1);
            x = (x ^ (x >> 10)).wrapping_mul(0x846ca68b) & (n - 1);
        }
        let rank = x >> shift;
        #[cfg(fenwick)]
        let length = {
            let mut previous = 0;
            let mut j = rank as usize;
            while j != 0 {
                previous = previous.max(tree[j]);
                j &= j - 1;
            }
            let length = previous + 1;
            j = rank as usize + 1;
            while j <= ranks as usize {
                tree[j] = tree[j].max(length);
                j += j & j.wrapping_neg();
            }
            length
        };
        #[cfg(not(fenwick))]
        let length = {
            let pos = tails.partition_point(|&v| v < rank);
            if pos == tails.len() {
                tails.push(rank);
            } else {
                tails[pos] = rank;
            }
            pos as u32 + 1
        };
        if length > best {
            best = length;
            count = 0;
        }
        count += u32::from(length == best);
        checksum += u64::from(i + 1) * u64::from(length);
    }
    println!("{best} {count} {checksum}");
    Ok(())
}
