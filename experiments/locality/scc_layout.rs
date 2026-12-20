// Keep both DFS orders fixed under vertex renumbering. Use --cfg csr for a flat transpose.
use std::io::{self, Read};

fn mutual_pairs(edges: &[[usize; 3]], order: &[usize]) -> u64 {
    let n = edges.len();
    #[cfg(not(csr))]
    let reverse = {
        let mut reverse = vec![Vec::new(); n];
        for &u in order {
            for &v in &edges[u] {
                reverse[v].push(u);
            }
        }
        reverse
    };
    #[cfg(csr)]
    let (offsets, reverse) = {
        let mut offsets = vec![0usize; n + 1];
        for &u in order {
            for &v in &edges[u] {
                offsets[v + 1] += 1;
            }
        }
        for i in 0..n {
            let start = offsets[i];
            offsets[i + 1] += start;
        }
        // Fill each row from the front in exactly the same order as push.
        let mut next = offsets[..n].to_vec();
        let mut reverse = vec![0; offsets[n]];
        for &u in order {
            for &v in &edges[u] {
                reverse[next[v]] = u;
                next[v] += 1;
            }
        }
        (offsets, reverse)
    };

    let mut seen = vec![false; n];
    let mut dfs = Vec::new();
    let mut finished = Vec::new();
    for &start in order {
        if seen[start] {
            continue;
        }
        seen[start] = true;
        dfs.push((start, 0));
        while let Some((u, next)) = dfs.last_mut() {
            let u = *u;
            if *next == edges[u].len() {
                finished.push(u);
                dfs.pop();
                continue;
            }
            let v = edges[u][*next];
            *next += 1;
            if !seen[v] {
                seen[v] = true;
                dfs.push((v, 0));
            }
        }
    }
    let mut total = 0;
    let mut stack = Vec::new();
    for start in finished.into_iter().rev() {
        if !seen[start] {
            continue;
        }
        seen[start] = false;
        stack.push(start);
        let mut size = 0u64;
        while let Some(u) = stack.pop() {
            size += 1;
            #[cfg(not(csr))]
            let incoming = &reverse[u];
            #[cfg(csr)]
            let incoming = &reverse[offsets[u]..offsets[u + 1]];
            for &v in incoming {
                if seen[v] {
                    seen[v] = false;
                    stack.push(v);
                }
            }
        }
        total += size * size;
    }
    total
}

fn main() -> io::Result<()> {
    let mut input = io::stdin().lock();
    let mut header = [0; 4];
    input.read_exact(&mut header)?;
    let n = u32::from_le_bytes(header) as usize;
    if !(1..=65536).contains(&n) {
        return Err(io::ErrorKind::InvalidData.into());
    }
    let mut bytes = vec![0; 4 * (n + 3 * n)];
    input.read_exact(&mut bytes)?;
    if input.read(&mut [0])? != 0 {
        return Err(io::ErrorKind::InvalidData.into());
    }
    let mut words = bytes
        .chunks_exact(4)
        .map(|chunk| u32::from_le_bytes(chunk.try_into().unwrap()) as usize);
    let mut order = Vec::with_capacity(n);
    let mut used = vec![false; n];
    for u in words.by_ref().take(n) {
        if u >= n || used[u] {
            return Err(io::ErrorKind::InvalidData.into());
        }
        used[u] = true;
        order.push(u);
    }
    let mut edges = vec![[0; 3]; n];
    for v in edges.iter_mut().flatten() {
        let dest = words.next().unwrap();
        if dest >= n {
            return Err(io::ErrorKind::InvalidData.into());
        }
        *v = dest;
    }
    println!("{}", mutual_pairs(&edges, &order));
    Ok(())
}
