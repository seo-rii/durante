use std::io::{self, Read};

fn sums(weights: &[u64]) -> Vec<u64> {
    let mut a = Vec::with_capacity(1 << weights.len());
    a.push(0);
    #[cfg(merge)]
    let mut b = Vec::with_capacity(1 << weights.len());
    for &w in weights {
        let m = a.len();
        #[cfg(merge)]
        {
            b.clear();
            let (mut i, mut j) = (0, 0);
            // A nonnegative shift keeps j <= i, even with repeated sums.
            while i < m {
                if a[i] <= a[j] + w {
                    b.push(a[i]);
                    i += 1;
                } else {
                    b.push(a[j] + w);
                    j += 1;
                }
            }
            b.extend(a[j..].iter().map(|x| x + w));
            std::mem::swap(&mut a, &mut b);
        }
        #[cfg(not(merge))]
        for i in 0..m {
            a.push(a[i] + w);
        }
    }
    a
}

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
    let n = number()?;
    let budget = number()?;
    if !(1..=40).contains(&n) || budget > n * u64::from(u32::MAX) {
        return Err(io::ErrorKind::InvalidData.into());
    }
    let mut weights = Vec::with_capacity(n as usize);
    for _ in 0..n {
        let w = number()?;
        if w > u64::from(u32::MAX) {
            return Err(io::ErrorKind::InvalidData.into());
        }
        weights.push(w);
    }
    if fields.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let (a, b) = weights.split_at(weights.len() / 2);
    let left = sums(a);
    let mut count = 0u64;
    #[cfg(merge)]
    {
        let right = sums(b);
        let mut j = right.len();
        for x in left {
            while j > 0 && x + right[j - 1] > budget {
                j -= 1;
            }
            count += j as u64;
        }
    }
    #[cfg(not(merge))]
    {
        let mut right = sums(b);
        right.sort_unstable();
        for x in left {
            if x <= budget {
                count += right.partition_point(|&y| y <= budget - x) as u64;
            }
        }
    }
    println!("{count}");
    Ok(())
}
