#[cfg(prim)]
use std::cmp::Reverse;
#[cfg(prim)]
use std::collections::BinaryHeap;
use std::io::{self, Read};

#[cfg(not(prim))]
fn root(parent: &mut [u32], mut u: usize) -> usize {
    while u != parent[u] as usize {
        parent[u] = parent[parent[u] as usize];
        u = parent[u] as usize;
    }
    u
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
    let k = number()?;
    let seed = number()?;
    if !n.is_power_of_two() || n > 32768 || k == 0 || k > 24 || k > n / 4 || fields.next().is_some()
    {
        return Err(io::ErrorKind::InvalidData.into());
    }

    #[cfg(prim)]
    let mut graph: Vec<_> = (0..n).map(|_| Vec::with_capacity(2 * k as usize)).collect();
    #[cfg(not(prim))]
    let mut edges = Vec::with_capacity((n * k) as usize);
    for u in 0..n {
        for j in 0..k {
            let step = 1 + (0x9e3779b9u32.wrapping_mul(j) & (n / 4 - 1));
            let v = (u + step) & (n - 1);
            let mut w = (seed ^ (32 * u + j)).wrapping_mul(0x7feb352d);
            w = (w ^ (w >> 16)).wrapping_mul(0x846ca68b);
            w ^= w >> 15;
            #[cfg(prim)]
            {
                graph[u as usize].push((w, v));
                graph[v as usize].push((w, u));
            }
            #[cfg(not(prim))]
            edges.push((w, u, v));
        }
    }

    let mut total = 0u64;
    let mut peak = 0;
    #[cfg(prim)]
    {
        let mut queue = BinaryHeap::new();
        let mut best = vec![u64::MAX; n as usize];
        let mut seen = vec![false; n as usize];
        let mut remaining = n;
        queue.push(Reverse((0, 0u32)));
        while let Some(Reverse((weight, u))) = queue.pop() {
            if seen[u as usize] {
                continue;
            }
            seen[u as usize] = true;
            total += u64::from(weight);
            peak = peak.max(weight);
            remaining -= 1;
            if remaining == 0 {
                break;
            }
            for &(w, v) in &graph[u as usize] {
                if !seen[v as usize] && u64::from(w) < best[v as usize] {
                    best[v as usize] = u64::from(w);
                    queue.push(Reverse((w, v)));
                }
            }
        }
    }
    #[cfg(not(prim))]
    {
        edges.sort_unstable_by_key(|e| e.0);
        let mut parent: Vec<_> = (0..n).collect();
        let mut size = vec![1u32; n as usize];
        for (w, u, v) in edges {
            let mut a = root(&mut parent, u as usize);
            let mut b = root(&mut parent, v as usize);
            if a == b {
                continue;
            }
            if size[a] < size[b] {
                std::mem::swap(&mut a, &mut b);
            }
            parent[b] = a as u32;
            size[a] += size[b];
            total += u64::from(w);
            peak = w;
            if size[a] == n {
                break;
            }
        }
    }
    println!("{total} {peak}");
    Ok(())
}
