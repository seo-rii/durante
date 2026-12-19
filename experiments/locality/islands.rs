use std::io::{self, Read};

#[cfg(dsu)]
fn root(parent: &mut [i32], mut i: usize) -> usize {
    while parent[i] >= 0 {
        let p = parent[i] as usize;
        if parent[p] >= 0 {
            parent[i] = parent[p];
        }
        i = parent[i] as usize;
    }
    i
}

fn main() -> io::Result<()> {
    let mut input = io::stdin().lock();
    let mut header = [0; 4];
    input.read_exact(&mut header)?;
    let n = u32::from_le_bytes(header) as usize;
    if !(1..=1856).contains(&n) {
        return Err(io::ErrorKind::InvalidData.into());
    }
    let stride = n + 2;
    let end = stride * (stride - 1);
    let mut land = vec![0; stride * stride];
    for i in (stride..end).step_by(stride) {
        input.read_exact(&mut land[i + 1..i + 1 + n])?;
    }
    if input.read(&mut [0])? != 0 || land.iter().any(|&cell| cell > 1) {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let mut count = 0;
    #[cfg(dsu)]
    {
        // Each root stores minus its component size. Visit each land edge once.
        let mut parent = vec![-1; land.len()];
        for i in stride..end {
            if land[i] == 0 {
                continue;
            }
            count += 1;
            for j in [i - stride, i - 1] {
                if land[j] == 0 {
                    continue;
                }
                let mut a = root(&mut parent, i);
                let mut b = root(&mut parent, j);
                if a == b {
                    continue;
                }
                if parent[a] > parent[b] {
                    std::mem::swap(&mut a, &mut b);
                }
                parent[a] += parent[b];
                parent[b] = a as i32;
                count -= 1;
            }
        }
    }
    #[cfg(not(dsu))]
    {
        let mut queue = Vec::new();
        for i in stride..end {
            if land[i] == 0 {
                continue;
            }
            count += 1;
            queue.clear();
            queue.push(i as u32);
            land[i] = 0;
            let mut head = 0;
            while head < queue.len() {
                let p = queue[head] as usize;
                head += 1;
                for j in [p - stride, p + stride, p - 1, p + 1] {
                    if land[j] != 0 {
                        land[j] = 0;
                        queue.push(j as u32);
                    }
                }
            }
        }
    }
    println!("{count}");
    Ok(())
}
