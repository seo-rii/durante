use std::io::{self, Read};

fn main() -> io::Result<()> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input)?;
    let mut fields = input.split_ascii_whitespace();
    let mut number = || {
        fields
            .next()
            .and_then(|s| s.parse::<u32>().ok())
            .ok_or(io::ErrorKind::InvalidData)
    };
    let n = number()? as usize;
    if !(1..=262144).contains(&n) {
        return Err(io::ErrorKind::InvalidData.into());
    }
    let mut h = vec![0u32; n + 2];
    for bar in &mut h[1..=n] {
        *bar = number()?;
        if *bar > 999999 {
            return Err(io::ErrorKind::InvalidData.into());
        }
    }
    if fields.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let mut best = 0u64;
    #[cfg(jump)]
    {
        // Follow completed links past bars at least as tall as this one.
        let mut left = vec![0; n + 2];
        let mut right = vec![0; n + 2];
        for i in 1..=n {
            let mut j = i - 1;
            while j > 0 && h[j] >= h[i] {
                j = left[j];
            }
            left[i] = j;
        }
        for i in (1..=n).rev() {
            let mut j = i + 1;
            while j <= n && h[j] >= h[i] {
                j = right[j];
            }
            right[i] = j;
            best = best.max(u64::from(h[i]) * (j - left[i] - 1) as u64);
        }
    }
    #[cfg(not(jump))]
    {
        // The zero at n+1 closes every remaining span. Index 0 stays on the stack.
        let mut stack = Vec::with_capacity(n + 2);
        stack.push(0);
        for i in 1..=n + 1 {
            while let Some(&j) = stack.last() {
                if j == 0 || h[j] < h[i] {
                    break;
                }
                stack.pop();
                let width = i - stack.last().unwrap() - 1;
                best = best.max(u64::from(h[j]) * width as u64);
            }
            stack.push(i);
        }
    }
    println!("{best}");
    Ok(())
}
