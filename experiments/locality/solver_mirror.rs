// Rust counterparts of the six algorithms in solver_pairs.cpp.
use std::cmp::Reverse;
use std::collections::{BinaryHeap, VecDeque};
use std::io;

struct XorShift(u32);

impl XorShift {
    fn next(&mut self) -> u32 {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 17;
        self.0 ^= self.0 << 5;
        self.0
    }
}

fn merge(n: u32, rng: &mut XorShift) -> u64 {
    let mut lengths: Vec<_> = (0..n)
        .map(|_| Reverse(u64::from(1 + rng.next() % 1_000_000)))
        .collect();
    if n % 2 == 0 {
        lengths.push(Reverse(0));
    }
    let mut heap = BinaryHeap::from(lengths);
    let mut cost = 0;
    while heap.len() > 1 {
        let mut sum = 0;
        for _ in 0..3 {
            sum += heap.pop().unwrap().0;
        }
        cost += sum;
        heap.push(Reverse(sum));
    }
    cost
}

fn root(parent: &mut [i32], u: usize) -> usize {
    let p = parent[u];
    if p < 0 {
        return u;
    }
    let leader = root(parent, p as usize);
    parent[u] = leader as i32;
    leader
}

fn mst(n: u32, rng: &mut XorShift) -> u64 {
    struct Edge {
        u: u32,
        v: u32,
        weight: u32,
    }
    let mut edges = Vec::with_capacity(3 * n as usize - 1);
    for i in 1..n {
        edges.push(Edge {
            u: i - 1,
            v: i,
            weight: 1 + rng.next() % 1_000_000,
        });
    }
    for _ in 0..2 * n {
        edges.push(Edge {
            u: rng.next() % n,
            v: rng.next() % n,
            weight: 1 + rng.next() % 1_000_000,
        });
    }
    edges.sort_unstable_by_key(|e| e.weight);

    // Roots store negative component sizes.
    let mut parent = vec![-1; n as usize];
    let mut cost = 0;
    for edge in edges {
        let mut u = root(&mut parent, edge.u as usize);
        let mut v = root(&mut parent, edge.v as usize);
        if u == v {
            continue;
        }
        if parent[u] > parent[v] {
            std::mem::swap(&mut u, &mut v);
        }
        parent[u] += parent[v];
        parent[v] = u as i32;
        cost += u64::from(edge.weight);
    }
    cost
}

fn kmer(n: u32, rng: &mut XorShift) -> u64 {
    #[derive(Default)]
    struct Node {
        go: [u32; 4],
        fail: u32,
        matches: u32,
    }
    let mut trie = vec![Node::default()];
    for _ in 0..4096 {
        let mut u = 0;
        for _ in 0..10 {
            let c = (rng.next() % 4) as usize;
            if trie[u].go[c] == 0 {
                trie[u].go[c] = trie.len() as u32;
                trie.push(Node::default());
            }
            u = trie[u].go[c] as usize;
        }
        trie[u].matches += 1;
    }

    // Breadth-first order ensures each failure state's transitions are ready.
    let mut pending = VecDeque::new();
    for child in trie[0].go {
        if child != 0 {
            pending.push_back(child);
        }
    }
    while let Some(index) = pending.pop_front() {
        let u = index as usize;
        let fallback = trie[u].fail as usize;
        trie[u].matches += trie[fallback].matches;
        for c in 0..4 {
            let child = trie[u].go[c];
            if child != 0 {
                trie[child as usize].fail = trie[fallback].go[c];
                pending.push_back(child);
            } else {
                trie[u].go[c] = trie[fallback].go[c];
            }
        }
    }

    let mut total = 0;
    let mut state = 0;
    for _ in 0..n {
        state = trie[state].go[(rng.next() % 4) as usize] as usize;
        total += u64::from(trie[state].matches);
    }
    total
}

fn subsets(bits: u32, rng: &mut XorShift) -> u64 {
    let mut sums: Vec<u32> = (0..1u32 << bits).map(|_| rng.next() % 16).collect();
    for shift in 0..bits {
        let half = 1 << shift;
        for block in sums.chunks_exact_mut(2 * half) {
            let (lower, upper) = block.split_at_mut(half);
            for (to, from) in upper.iter_mut().zip(lower) {
                *to += *from;
            }
        }
    }
    sums.into_iter()
        .fold(0u64, |total, x| total.wrapping_add(u64::from(x).pow(2)))
}

fn lis(n: u32, rng: &mut XorShift) -> u64 {
    let mut tails = Vec::new();
    for _ in 0..n {
        let value = rng.next() % 65536;
        let i = tails.partition_point(|&tail| tail < value);
        if i == tails.len() {
            tails.push(value);
        } else {
            tails[i] = value;
        }
    }
    tails.len() as u64
}

fn inverse(n: u32, rng: &mut XorShift) -> u64 {
    const P: u64 = 1_000_000_007;
    let mut sum = 0;
    for _ in 0..n {
        let mut base = 1 + u64::from(rng.next()) % (P - 1);
        let mut exponent = P - 2;
        let mut result = 1;
        while exponent != 0 {
            if exponent & 1 != 0 {
                result = result * base % P;
            }
            base = base * base % P;
            exponent >>= 1;
        }
        sum += result;
    }
    sum % P
}

fn main() {
    let input = io::read_to_string(io::stdin()).unwrap();
    let mut fields = input.split_whitespace();
    let task = fields.next().unwrap();
    let n: u32 = fields.next().unwrap().parse().unwrap();
    let seed: u32 = fields.next().unwrap().parse().unwrap();
    assert!(n > 0 && seed != 0 && fields.next().is_none());
    let mut rng = XorShift(seed);
    let answer = match task {
        "merge" => merge(n, &mut rng),
        "mst" => mst(n, &mut rng),
        "kmer" => kmer(n, &mut rng),
        "subsets" if n <= 23 => subsets(n, &mut rng),
        "lis" => lis(n, &mut rng),
        "inverse" => inverse(n, &mut rng),
        _ => panic!("unknown task or invalid size"),
    };
    println!("{answer}");
}
