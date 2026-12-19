// Compile with --cfg method_b for the second solution of each task.
use std::io::{self, Read};

const OFFSET: u64 = 14_695_981_039_346_656_037;

fn append(hash: u64, value: u64) -> u64 {
    (hash ^ value).wrapping_mul(1_099_511_628_211)
}

// Mark all primes up to and including the limit.
fn prime_table(limit: usize) -> Vec<u8> {
    let mut prime = vec![1u8; limit + 1];
    prime[0] = 0;
    prime[1] = 0;
    for p in 2..=limit.isqrt() {
        if prime[p] != 0 {
            for i in (p * p..=limit).step_by(p) {
                prime[i] = 0;
            }
        }
    }
    prime
}

#[cfg(not(method_b))]
fn sieve(start: usize, end: usize) -> u64 {
    let prime = prime_table(end - 1);
    prime[start..].iter().map(|&x| u64::from(x)).sum()
}

#[cfg(method_b)]
fn sieve(start: usize, end: usize) -> u64 {
    const BLOCK: usize = 32 * 1024;
    let primes: Vec<_> = prime_table((end - 1).isqrt())
        .into_iter()
        .enumerate()
        .filter_map(|(p, flag)| (flag != 0).then_some(p))
        .collect();
    let mut buffer = vec![0u8; BLOCK];
    let mut answer = 0;
    for low in (start.max(2)..end).step_by(BLOCK) {
        let high = (low + BLOCK).min(end);
        let block = &mut buffer[..high - low];
        block.fill(1);
        for &p in &primes {
            if p * p >= high {
                break;
            }
            let first = (p * p).max(low.div_ceil(p) * p);
            for i in (first..high).step_by(p) {
                block[i - low] = 0;
            }
        }
        answer += block.iter().map(|&x| u64::from(x)).sum::<u64>();
    }
    answer
}

// Compute the same n^3 products in row-major output order, including zeros.
fn matrix(a: &[u32], b: &[u32], n: usize) -> u64 {
    #[cfg(method_b)]
    let transposed = {
        let mut t = vec![0; n * n];
        for i in 0..n {
            for j in 0..n {
                t[j * n + i] = b[i * n + j];
            }
        }
        t
    };
    let mut answer = OFFSET;
    for row in a.chunks_exact(n) {
        for j in 0..n {
            #[cfg(method_b)]
            let column = &transposed[j * n..(j + 1) * n];
            let mut sum = 0u32;
            for k in 0..n {
                #[cfg(not(method_b))]
                let value = b[k * n + j];
                #[cfg(method_b)]
                let value = column[k];
                sum += row[k] * value;
            }
            answer = append(answer, u64::from(sum));
        }
    }
    answer
}

// Follow every start vertex for exactly the given number of steps.
#[cfg(not(method_b))]
fn cycle(next: &[usize], steps: usize) -> u64 {
    let mut answer = OFFSET;
    for mut vertex in 0..next.len() {
        for _ in 0..steps {
            vertex = next[vertex];
        }
        answer = append(answer, vertex as u64);
    }
    answer
}

#[cfg(method_b)]
fn cycle(next: &[usize], steps: usize) -> u64 {
    let mut positions: Vec<_> = (0..next.len()).collect();
    for _ in 0..steps {
        for vertex in &mut positions {
            *vertex = next[*vertex];
        }
    }
    positions.into_iter().fold(OFFSET, |h, v| append(h, v as u64))
}

// Both longest common subsequence solvers use the same row recurrence.
fn extend(previous: &[u32], row: &mut [u32], c: u8, b: &[u8]) {
    for (j, &d) in b.iter().enumerate() {
        row[j + 1] = if c == d {
            previous[j] + 1
        } else {
            previous[j + 1].max(row[j])
        };
    }
}

#[cfg(not(method_b))]
fn lcs(a: &[u8], b: &[u8]) -> u64 {
    let stride = b.len() + 1;
    let mut table = vec![0u32; (a.len() + 1) * stride];
    for (i, &c) in a.iter().enumerate() {
        let (head, tail) = table.split_at_mut((i + 1) * stride);
        extend(&head[i * stride..], &mut tail[..stride], c, b);
    }
    u64::from(*table.last().unwrap())
}

#[cfg(method_b)]
fn lcs(a: &[u8], b: &[u8]) -> u64 {
    let mut previous = vec![0u32; b.len() + 1];
    let mut row = vec![0u32; b.len() + 1];
    for &c in a {
        extend(&previous, &mut row, c, b);
        std::mem::swap(&mut previous, &mut row);
    }
    u64::from(previous[b.len()])
}

fn main() {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).unwrap();
    let mut fields = input.split_ascii_whitespace();
    let task = fields.next().unwrap();
    let n: usize = fields.next().unwrap().parse().unwrap();
    assert!(n > 0);
    let answer = match task {
        "sieve" => {
            let start: usize = fields.next().unwrap().parse().unwrap();
            assert!((1..=40_000_000).contains(&start) && n <= 40_000_001 - start);
            sieve(start, start + n)
        }
        "matrix" => {
            assert!(n <= 512);
            let mut read_matrix = || {
                let mut values = Vec::with_capacity(n * n);
                for _ in 0..n {
                    let row = fields.next().unwrap().as_bytes();
                    assert!(row.len() == n && row.iter().all(u8::is_ascii_digit));
                    values.extend(row.iter().map(|&c| u32::from(c - b'0')));
                }
                values
            };
            matrix(&read_matrix(), &read_matrix(), n)
        }
        "cycle" => {
            assert!(n <= 180_000);
            let steps = fields.next().unwrap().parse().unwrap();
            let next: Vec<_> = (0..n)
                .map(|_| fields.next().unwrap().parse::<usize>().unwrap())
                .collect();
            assert!(next.iter().all(|&v| v < n));
            cycle(&next, steps)
        }
        "lcs" => {
            assert!(n <= 5184);
            let a = fields.next().unwrap().as_bytes();
            let b = fields.next().unwrap().as_bytes();
            assert!(a.len() == n && b.len() == n);
            assert!(a.iter().chain(b).all(u8::is_ascii_lowercase));
            lcs(a, b)
        }
        _ => panic!("unknown task"),
    };
    assert!(fields.next().is_none());
    println!("{answer}");
}
