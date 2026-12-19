use std::io::{self, Read};

fn main() -> io::Result<()> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input)?;
    let mut fields = input.split_ascii_whitespace();
    let mut number = || {
        fields
            .next()
            .and_then(|s| s.parse::<usize>().ok())
            .ok_or(io::ErrorKind::InvalidData)
    };
    let n = number()?;
    let m = number()?;
    if !(1..=8192).contains(&n) || m > 65536 {
        return Err(io::ErrorKind::InvalidData.into());
    }
    let mut edges = vec![Vec::new(); n];
    for _ in 0..m {
        let u = number()?;
        let v = number()?;
        if u >= v || v >= n {
            return Err(io::ErrorKind::InvalidData.into());
        }
        edges[u].push(v as u32);
    }
    if fields.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let mut count = 0u32;
    #[cfg(bits)]
    {
        let words = n.div_ceil(64);
        let mut rows = vec![0u64; n * words];
        for u in (0..n).rev() {
            // Only the last row of the prefix changes. All larger rows are final.
            let (prefix, done) = rows.split_at_mut((u + 1) * words);
            let row = &mut prefix[u * words..];
            for &v in &edges[u] {
                let v = v as usize;
                row[v / 64] |= 1u64 << (v % 64);
                let offset = (v - u - 1) * words;
                for (to, from) in row.iter_mut().zip(&done[offset..offset + words]) {
                    *to |= *from;
                }
            }
            count += row.iter().map(|x| x.count_ones()).sum::<u32>();
        }
    }
    #[cfg(not(bits))]
    {
        // Mark vertices when pushed. Each search uses the next distinct stamp.
        let mut stack = Vec::new();
        let mut seen = vec![u32::MAX; n];
        for start in 0..n as u32 {
            stack.push(start);
            while let Some(u) = stack.pop() {
                for &v in &edges[u as usize] {
                    if seen[v as usize] == start {
                        continue;
                    }
                    seen[v as usize] = start;
                    count += 1;
                    stack.push(v);
                }
            }
        }
    }
    println!("{count}");
    Ok(())
}
