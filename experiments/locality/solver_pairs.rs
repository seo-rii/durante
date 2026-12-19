// Each input selects a workload, its size and one nonzero xorshift32 seed.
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

fn merge(n: usize, rng: &mut XorShift) -> u64 {
    let mut lengths: Vec<u64> = (0..n)
        .map(|_| u64::from(rng.next() % 1_000_000 + 1))
        .collect();
    if n % 2 == 0 {
        lengths.push(0);
    }
    lengths.sort_unstable();
    let mut leaves = VecDeque::from(lengths);
    let mut sums = VecDeque::new();
    let mut cost = 0;
    // Triples of successive minima produce sums in nondecreasing order.
    while leaves.len() + sums.len() > 1 {
        let mut length = 0;
        for _ in 0..3 {
            length += if sums.is_empty() || (!leaves.is_empty() && leaves[0] <= sums[0]) {
                leaves.pop_front().unwrap()
            } else {
                sums.pop_front().unwrap()
            };
        }
        sums.push_back(length);
        cost += length;
    }
    cost
}

fn mst(n: usize, rng: &mut XorShift) -> u64 {
    let mut graph = vec![Vec::new(); n];
    let mut edge = |u: usize, v: usize, weight: u32| {
        graph[u].push((v, weight));
        graph[v].push((u, weight));
    };
    for i in 1..n {
        edge(i - 1, i, rng.next() % 1_000_000 + 1);
    }
    for _ in 0..2 * n {
        let u = rng.next() as usize % n;
        let v = rng.next() as usize % n;
        edge(u, v, rng.next() % 1_000_000 + 1);
    }

    let mut best = vec![u32::MAX; n];
    best[0] = 0;
    let mut heap = BinaryHeap::from([Reverse((0, 0))]);
    let mut total = 0;
    while let Some(Reverse((weight, u))) = heap.pop() {
        if weight != best[u] {
            continue;
        }
        // All edge weights are positive, so zero marks vertices already in the tree.
        best[u] = 0;
        total += u64::from(weight);
        for &(v, w) in &graph[u] {
            if w < best[v] {
                best[v] = w;
                heap.push(Reverse((w, v)));
            }
        }
    }
    total
}

fn kmer(n: usize, rng: &mut XorShift) -> u64 {
    const SIZE: usize = 1 << 20;
    let mut frequency = vec![0u16; SIZE];
    for _ in 0..4096 {
        let mut key = 0;
        for _ in 0..10 {
            key = (key << 2) | (rng.next() % 4) as usize;
        }
        frequency[key] += 1;
    }

    let mut matches = 0;
    let mut window = 0;
    for i in 0..n {
        window = ((window << 2) | (rng.next() % 4) as usize) & (SIZE - 1);
        if i >= 9 {
            matches += u64::from(frequency[window]);
        }
    }
    matches
}

fn subsets(bits: usize, rng: &mut XorShift) -> u64 {
    let mut sums: Vec<u32> = (0..1 << bits).map(|_| rng.next() % 16).collect();
    for shift in 0..bits {
        let bit = 1 << shift;
        for mask in 0..sums.len() {
            if mask & bit != 0 {
                let smaller = sums[mask ^ bit];
                sums[mask] += smaller;
            }
        }
    }
    sums.into_iter()
        .fold(0u64, |total, x| total.wrapping_add(u64::from(x).pow(2)))
}

fn lis(n: usize, rng: &mut XorShift) -> u64 {
    const SIZE: usize = 65536;
    let mut tree = vec![0u32; SIZE + 1];
    for _ in 0..n {
        let value = (rng.next() % 65536) as usize;
        // Query only smaller values, then publish at the one-based index.
        let mut i = value;
        let mut length = 0;
        while i != 0 {
            length = length.max(tree[i]);
            i &= i - 1;
        }
        i = value + 1;
        while i <= SIZE {
            tree[i] = tree[i].max(length + 1);
            i += i & i.wrapping_neg();
        }
    }
    u64::from(tree[SIZE])
}

fn inverse(n: usize, rng: &mut XorShift) -> u64 {
    const P: u64 = 1_000_000_007;
    let mut terms = Vec::with_capacity(n);
    let mut product = 1;
    for _ in 0..n {
        let value = u64::from(rng.next()) % (P - 1) + 1;
        terms.push((product, value));
        product = product * value % P;
    }

    let mut exponent = P - 2;
    let mut inv = 1;
    while exponent != 0 {
        if exponent & 1 != 0 {
            inv = inv * product % P;
        }
        product = product * product % P;
        exponent >>= 1;
    }

    let mut sum = 0;
    for (prefix, value) in terms.into_iter().rev() {
        // inv is the inverse of the product through this term.
        sum += prefix * inv % P;
        inv = inv * value % P;
    }
    sum % P
}

fn main() {
    let input = io::read_to_string(io::stdin()).unwrap();
    let mut fields = input.split_whitespace();
    let task = fields.next().unwrap();
    let n: usize = fields.next().unwrap().parse().unwrap();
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
