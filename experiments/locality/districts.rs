// Count ordered pairs, including each vertex with itself, in the same strong component.
use std::io::{self, Read};

#[cfg(tarjan)]
fn mutual_pairs(edges: &[[usize; 3]]) -> u64 {
    let n = edges.len();
    let mut index = vec![0; n];
    let mut low = vec![0; n];
    let mut clock = 0;
    let mut dfs = Vec::new();
    let mut pending = Vec::new();
    let mut total = 0;
    for start in 0..n {
        if index[start] != 0 {
            continue;
        }
        dfs.push((start, 0));
        while let Some((u, next)) = dfs.last_mut() {
            let u = *u;
            if *next == 0 {
                clock += 1;
                index[u] = clock;
                low[u] = clock;
                pending.push(u);
            }
            if *next < edges[u].len() {
                let v = edges[u][*next];
                *next += 1;
                if index[v] == 0 {
                    dfs.push((v, 0));
                } else {
                    low[u] = low[u].min(index[v]);
                }
                continue;
            }
            dfs.pop();
            if let Some(&(parent, _)) = dfs.last() {
                low[parent] = low[parent].min(low[u]);
            }
            if low[u] != index[u] {
                continue;
            }
            let mut size = 0u64;
            loop {
                let v = pending.pop().unwrap();
                index[v] = n + 1; // Completed vertices can no longer lower a lowlink.
                size += 1;
                if v == u {
                    break;
                }
            }
            total += size * size;
        }
    }
    total
}

#[cfg(not(tarjan))]
fn mutual_pairs(edges: &[[usize; 3]]) -> u64 {
    let n = edges.len();
    let mut reverse = vec![Vec::new(); n];
    for (u, row) in edges.iter().enumerate() {
        for &v in row {
            reverse[v].push(u);
        }
    }
    let mut seen = vec![false; n];
    let mut dfs = Vec::new();
    let mut order = Vec::new();
    for start in 0..n {
        if seen[start] {
            continue;
        }
        seen[start] = true;
        dfs.push((start, 0));
        while let Some((u, next)) = dfs.last_mut() {
            let u = *u;
            if *next == edges[u].len() {
                order.push(u);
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
    // Traverse the transpose in descending order of finishing time.
    let mut total = 0;
    let mut stack = Vec::new();
    for start in order.into_iter().rev() {
        if !seen[start] {
            continue;
        }
        seen[start] = false;
        stack.push(start);
        let mut size = 0u64;
        while let Some(u) = stack.pop() {
            size += 1;
            for &v in &reverse[u] {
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

fn main() -> Result<(), &'static str> {
    let mut input = String::new();
    io::stdin()
        .read_to_string(&mut input)
        .map_err(|_| "stdin")?;
    let mut fields = input.split_ascii_whitespace();
    let mut number = || {
        let s = fields.next().ok_or("missing number")?;
        if !s.bytes().all(|b| b.is_ascii_digit()) {
            return Err("invalid number");
        }
        s.parse::<u32>().map_err(|_| "invalid number")
    };
    let (n, width, mut state) = (number()? as usize, number()? as usize, number()?);
    if !(1..=65536).contains(&n)
        || !(1..=n).contains(&width)
        || n % width != 0
        || fields.next().is_some()
    {
        return Err("invalid parameters");
    }

    let mut edges = vec![[0; 3]; n];
    for (u, row) in edges.iter_mut().enumerate() {
        for v in row {
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            *v = u - u % width + ((u64::from(state) * width as u64) >> 32) as usize;
        }
    }
    println!("{}", mutual_pairs(&edges));
    Ok(())
}
