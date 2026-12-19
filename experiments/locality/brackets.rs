// Count balanced substrings by their last character.
use std::io::{self, Read};

fn main() -> io::Result<()> {
    let mut input = Vec::new();
    io::stdin().read_to_end(&mut input)?;
    let text = input.strip_suffix(b"\n").unwrap_or(&input);
    if text.is_empty() || text.len() > 1048576 || !text.iter().all(|&c| c == b'(' || c == b')') {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let mut total = 0u64;
    #[cfg(jump)]
    {
        // Each prefix records the start of its longest balanced suffix and
        // the number of its nonempty balanced suffixes.
        let mut dp = Vec::with_capacity(text.len() + 1);
        dp.push((0u32, 0u32));
        for (i, &c) in text.iter().enumerate() {
            let start = dp.last().unwrap().0 as usize;
            if c == b')' && start != 0 && text[start - 1] == b'(' {
                let (begin, count) = dp[start - 1];
                dp.push((begin, count + 1));
                total += u64::from(count + 1);
            } else {
                dp.push((i as u32 + 1, 0));
            }
        }
    }
    #[cfg(not(jump))]
    {
        let mut stack = Vec::with_capacity(text.len());
        let mut count = 0u32;
        for &c in text {
            if c == b'(' {
                stack.push(count);
                count = 0;
            } else if let Some(before) = stack.pop() {
                count = before + 1;
                total += u64::from(count);
            } else {
                count = 0;
            }
        }
    }
    println!("{total}");
    Ok(())
}
