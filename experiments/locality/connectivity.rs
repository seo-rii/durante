use std::io::{self, Read};

fn root(parent: &mut [u32], mut v: u32) -> u32 {
    while parent[v as usize] != v {
        #[cfg(halve)]
        {
            parent[v as usize] = parent[parent[v as usize] as usize];
        }
        v = parent[v as usize];
    }
    v
}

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
    let mut state = number()?;
    if !(1..=131072).contains(&n) || fields.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let mut parent: Vec<u32> = (0..n).collect();
    let mut size = vec![1u32; n as usize];
    let mut sample = |t: u32| {
        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
        ((u64::from(state) * u64::from(t)) >> 32) as u32
    };
    let mut answer = 0u64;
    let mut query = 0u32;
    for t in 1..=n {
        // Each trailing zero completes one more pair of adjacent blocks.
        let mut w = 1;
        while t & w == 0 {
            let mut left = root(&mut parent, t - 2 * w);
            let mut right = root(&mut parent, t - w);
            if size[left as usize] < size[right as usize] {
                std::mem::swap(&mut left, &mut right);
            }
            parent[right as usize] = left;
            size[left as usize] += size[right as usize];
            w *= 2;
        }
        for _ in 0..16 {
            let a = root(&mut parent, sample(t));
            let b = root(&mut parent, sample(t));
            query += 1;
            if a == b {
                answer += u64::from(query);
            }
        }
    }
    println!("{answer}");
    Ok(())
}
