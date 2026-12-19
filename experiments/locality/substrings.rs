// Count all overlapping occurrences and sum their one-based starting positions.
use std::io::{self, Read};

#[cfg(horspool)]
fn matches(text: &[u8], pattern: &[u8]) -> (usize, u64) {
    let m = pattern.len();
    let mut skip = [m; 256];
    for (i, &c) in pattern[..m - 1].iter().enumerate() {
        skip[c as usize] = m - 1 - i;
    }
    let (mut count, mut sum) = (0, 0);
    let mut start = 0;
    while start + m <= text.len() {
        let window = &text[start..start + m];
        let mut j = m;
        while j != 0 && window[j - 1] == pattern[j - 1] {
            j -= 1;
        }
        if j == 0 {
            count += 1;
            sum += (start + 1) as u64;
        }
        start += skip[window[m - 1] as usize];
    }
    (count, sum)
}

#[cfg(not(horspool))]
fn matches(text: &[u8], pattern: &[u8]) -> (usize, u64) {
    let mut prefix = vec![0; pattern.len()];
    let mut j = 0;
    for i in 1..pattern.len() {
        while j != 0 && pattern[j] != pattern[i] {
            j = prefix[j - 1];
        }
        j += usize::from(pattern[j] == pattern[i]);
        prefix[i] = j;
    }
    let (mut count, mut sum) = (0, 0);
    j = 0;
    for (i, &c) in text.iter().enumerate() {
        while j != 0 && pattern[j] != c {
            j = prefix[j - 1];
        }
        j += usize::from(pattern[j] == c);
        if j == pattern.len() {
            count += 1;
            sum += (i + 2 - j) as u64;
            j = prefix[j - 1];
        }
    }
    (count, sum)
}

fn main() -> io::Result<()> {
    let mut input = Vec::new();
    io::stdin().read_to_end(&mut input)?;
    let mut fields = input
        .split(|c| c.is_ascii_whitespace() || *c == 11)
        .filter(|s| !s.is_empty());
    let mut word = |limit| {
        fields
            .next()
            .filter(|s| s.len() <= limit && s.iter().all(u8::is_ascii_uppercase))
            .ok_or(io::ErrorKind::InvalidData)
    };
    let text = word(786432)?;
    let pattern = word(128)?;
    if fields.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }
    let (count, sum) = matches(text, pattern);
    println!("{count} {sum}");
    Ok(())
}
