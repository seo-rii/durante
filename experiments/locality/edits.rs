// Minimum number of single-character insertions and deletions.
use std::io::{self, Read};

#[cfg(myers)]
fn distance(a: &[u8], b: &[u8]) -> i32 {
    let (n, m) = (a.len() as i32, b.len() as i32);
    let limit = n + m;
    let offset = limit + 1;
    let mut far = vec![0i32; (2 * offset + 1) as usize];
    for d in 0..=limit {
        // Updating diagonal k only needs k-1 and k+1 from the previous layer.
        for k in (-d..=d).step_by(2) {
            let i = (offset + k) as usize;
            let mut x = if k == -d || (k != d && far[i - 1] < far[i + 1]) {
                far[i + 1]
            } else {
                far[i - 1] + 1
            };
            let mut y = x - k;
            while x < n && y < m && a[x as usize] == b[y as usize] {
                x += 1;
                y += 1;
            }
            far[i] = x;
            if x >= n && y >= m {
                return d;
            }
        }
    }
    unreachable!()
}

#[cfg(not(myers))]
fn distance(a: &[u8], b: &[u8]) -> i32 {
    let mut row: Vec<i32> = (0..=b.len() as i32).collect();
    for &c in a {
        let mut diagonal = row[0];
        row[0] += 1;
        let mut left = row[0];
        for (&other, cell) in b.iter().zip(&mut row[1..]) {
            let up = *cell;
            left = if c == other {
                diagonal
            } else {
                1 + left.min(up)
            };
            diagonal = up;
            *cell = left;
        }
    }
    row[b.len()]
}

fn main() -> io::Result<()> {
    let mut input = Vec::new();
    io::stdin().read_to_end(&mut input)?;
    let mut fields = input
        .split(|c| c.is_ascii_whitespace() || *c == 11)
        .filter(|s| !s.is_empty());
    let mut word = || {
        fields
            .next()
            .filter(|s| s.len() <= 6000 && s.iter().all(u8::is_ascii_uppercase))
            .ok_or(io::ErrorKind::InvalidData)
    };
    let a = word()?;
    let b = word()?;
    if fields.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }
    println!("{}", distance(a, b));
    Ok(())
}
