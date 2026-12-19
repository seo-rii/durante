// Count nonempty palindromes by center and parity.
use std::io::{self, Read};

fn main() -> io::Result<()> {
    let mut input = Vec::new();
    io::stdin().read_to_end(&mut input)?;
    let text = input.strip_suffix(b"\n").unwrap_or(&input);
    let n = text.len();
    if n == 0 || n > 262144 || !text.iter().all(u8::is_ascii_lowercase) {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let mut total = 0u64;
    #[cfg(manacher)]
    let mut radius = vec![0usize; n];
    for odd in 0..=1 {
        #[cfg(manacher)]
        let (mut left, mut right) = (0, 0);
        for i in 0..n {
            // The current palindrome occupies [i + odd - r, i + r).
            let mut r = odd;
            #[cfg(manacher)]
            if i < right {
                r = radius[left + right - i - odd].min(right - i);
            }
            while r < i + odd && i + r < n && text[i + odd - r - 1] == text[i + r] {
                r += 1;
            }
            #[cfg(manacher)]
            {
                radius[i] = r;
                if i + r > right {
                    left = i + odd - r;
                    right = i + r;
                }
            }
            total += r as u64;
        }
    }
    println!("{total}");
    Ok(())
}
