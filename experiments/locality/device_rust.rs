// Both builds parse the same complete textual input. Compile with --cfg method_b
// for the second implementation of each problem in device_rust.py.
use std::io::{self, Read};

fn append(hash: u64, value: u64) -> u64 {
    hash.wrapping_mul(1_000_003).wrapping_add(value)
}

// Minimum price to land on each square, starting at 0 and jumping 1..=k.
#[cfg(not(method_b))]
fn jumps(prices: &[i64], k: usize) -> u64 {
    use std::collections::VecDeque;

    let mut minima = VecDeque::from([(0, 0)]);
    let mut answer = 0;
    for (i, price) in prices.iter().enumerate() {
        let square = i + 1;
        while minima.front().unwrap().0 + k < square {
            minima.pop_front();
        }
        let cost = price + minima.front().unwrap().1;
        while minima.back().is_some_and(|&(_, c)| c >= cost) {
            minima.pop_back();
        }
        minima.push_back((square, cost));
        answer = append(answer, cost as u64);
    }
    answer
}

#[cfg(method_b)]
fn jumps(prices: &[i64], k: usize) -> u64 {
    use std::cmp::Reverse;
    use std::collections::BinaryHeap;

    let mut heap = BinaryHeap::from([Reverse((0, 0))]);
    let mut answer = 0;
    for (i, price) in prices.iter().enumerate() {
        let square = i + 1;
        let cost = loop {
            let &Reverse((best, from)) = heap.peek().unwrap();
            if from + k >= square {
                break price + best;
            }
            heap.pop();
        };
        heap.push(Reverse((cost, square)));
        answer = append(answer, cost as u64);
    }
    answer
}

// Total time spent together over all unordered pairs of half-open intervals.
#[cfg(not(method_b))]
fn overlap(intervals: &[(usize, usize)], horizon: usize) -> u64 {
    let mut changes = vec![0i32; horizon + 1];
    for &(left, right) in intervals {
        changes[left] += 1;
        changes[right] -= 1;
    }
    let mut active = 0i64;
    let mut answer = 0;
    for delta in changes {
        active += i64::from(delta);
        answer += (active * (active - 1) / 2) as u64;
    }
    answer
}

#[cfg(method_b)]
fn overlap(intervals: &[(usize, usize)], _horizon: usize) -> u64 {
    let mut events = Vec::with_capacity(2 * intervals.len());
    for &(left, right) in intervals {
        events.push(2 * left);
        events.push(2 * right + 1);
    }
    events.sort_unstable();
    let mut active = 0i64;
    let mut previous = 0;
    let mut answer = 0;
    for event in events {
        let time = event / 2;
        answer += (time - previous) as u64 * (active * (active - 1) / 2) as u64;
        active += if event % 2 == 0 { 1 } else { -1 };
        previous = time;
    }
    answer
}

// A zero-sum subarray corresponds to two equal prefix sums.
#[cfg(not(method_b))]
fn zerosum(values: &[i64]) -> u64 {
    use std::collections::HashMap;
    use std::hash::{BuildHasherDefault, DefaultHasher};

    // The same binary must visit the same buckets across runs.
    let mut counts = HashMap::<i64, u64, BuildHasherDefault<DefaultHasher>>::default();
    counts.insert(0, 1);
    let mut sum = 0;
    let mut answer = 0;
    for &value in values {
        sum += value;
        let count = counts.entry(sum).or_default();
        answer += *count;
        *count += 1;
    }
    answer
}

#[cfg(method_b)]
fn zerosum(values: &[i64]) -> u64 {
    let mut sums = Vec::with_capacity(values.len() + 1);
    sums.push(0);
    for &value in values {
        sums.push(sums.last().unwrap() + value);
    }
    sums.sort_unstable();
    let mut answer = 0;
    for group in sums.chunk_by(|a, b| a == b) {
        let count = group.len() as u64;
        answer += count * (count - 1) / 2;
    }
    answer
}

// Count reachable vertices including the source, for every vertex in a DAG.
// Vertex numbers are already in topological order.
#[cfg(not(method_b))]
fn reach(graph: &[Vec<usize>]) -> u64 {
    let stride = graph.len().div_ceil(64);
    let mut rows = vec![0u64; graph.len() * stride];
    for u in (0..graph.len()).rev() {
        let (head, tail) = rows.split_at_mut((u + 1) * stride);
        let row = &mut head[u * stride..];
        row[u / 64] = 1 << (u % 64);
        for &v in &graph[u] {
            let offset = (v - u - 1) * stride;
            for (word, &bits) in row.iter_mut().zip(&tail[offset..offset + stride]) {
                *word |= bits;
            }
        }
    }
    rows.chunks_exact(stride).fold(0, |answer, row| {
        append(answer, row.iter().map(|x| u64::from(x.count_ones())).sum())
    })
}

#[cfg(method_b)]
fn reach(graph: &[Vec<usize>]) -> u64 {
    let mut seen = vec![usize::MAX; graph.len()];
    let mut queue = Vec::with_capacity(graph.len());
    let mut answer = 0;
    for source in 0..graph.len() {
        queue.clear();
        queue.push(source);
        seen[source] = source;
        let mut i = 0;
        while i < queue.len() {
            for &v in &graph[queue[i]] {
                if seen[v] != source {
                    seen[v] = source;
                    queue.push(v);
                }
            }
            i += 1;
        }
        answer = append(answer, queue.len() as u64);
    }
    answer
}

fn main() {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).unwrap();
    let mut fields = input.split_ascii_whitespace();
    let task = fields.next().unwrap();
    let mut numbers = fields.map(|s| s.parse::<i64>().unwrap());
    let n = numbers.next().unwrap() as usize;
    let answer = match task {
        "jumps" => {
            let k = numbers.next().unwrap() as usize;
            let prices: Vec<_> = numbers.by_ref().take(n).collect();
            assert_eq!(prices.len(), n);
            jumps(&prices, k)
        }
        "overlap" => {
            let horizon = numbers.next().unwrap() as usize;
            let intervals: Vec<_> = (0..n)
                .map(|_| {
                    (
                        numbers.next().unwrap() as usize,
                        numbers.next().unwrap() as usize,
                    )
                })
                .collect();
            overlap(&intervals, horizon)
        }
        "zerosum" => {
            let values: Vec<_> = numbers.by_ref().take(n).collect();
            assert_eq!(values.len(), n);
            zerosum(&values)
        }
        "reach" => {
            let m = numbers.next().unwrap();
            let mut graph = vec![Vec::new(); n];
            for _ in 0..m {
                let u = numbers.next().unwrap() as usize;
                let v = numbers.next().unwrap() as usize;
                graph[u].push(v);
            }
            reach(&graph)
        }
        _ => panic!("unknown task"),
    };
    assert!(numbers.next().is_none());
    println!("{answer}");
}
