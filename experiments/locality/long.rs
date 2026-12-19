//! Single-threaded native timing fixtures. Input is a workload number and a size.
use std::{io, process::ExitCode};

fn queens(board: u32, columns: u32, left: u32, right: u32) -> u32 {
    if columns == board {
        return 1;
    }
    let mut free = board & !(columns | left | right);
    let mut total = 0;
    while free != 0 {
        let bit = free & free.wrapping_neg();
        free ^= bit;
        total += queens(board, columns | bit, (left | bit) << 1, (right | bit) >> 1);
    }
    total
}

fn sieve(n: usize) -> u32 {
    let mut prime = vec![1u8; n + 1];
    prime[..2].fill(0);
    let mut p = 2;
    while p * p <= n {
        if prime[p] != 0 {
            for i in (p * p..=n).step_by(p) {
                prime[i] = 0;
            }
        }
        p += 1;
    }
    prime.into_iter().map(u32::from).sum()
}

fn matrix(n: usize, by_column: bool) -> u32 {
    let mut a = vec![0u32; n * n];
    let mut b = vec![0u32; n * n];
    let mut c = vec![0u32; n * n];
    for i in 0..n {
        for j in 0..n {
            a[i * n + j] = 1 + ((17 * i + 19 * j) % 251) as u32;
            b[i * n + j] = 1 + ((23 * i + 29 * j) % 241) as u32;
        }
    }
    for (left, out) in a.chunks_exact(n).zip(c.chunks_exact_mut(n)) {
        if by_column {
            for (j, dst) in out.iter_mut().enumerate() {
                for (&x, row) in left.iter().zip(b.chunks_exact(n)) {
                    *dst = dst.wrapping_add(x.wrapping_mul(row[j]));
                }
            }
        } else {
            for (&x, row) in left.iter().zip(b.chunks_exact(n)) {
                for (dst, &y) in out.iter_mut().zip(row) {
                    *dst = dst.wrapping_add(x.wrapping_mul(y));
                }
            }
        }
    }
    let mut sum = 0u32;
    for (i, row) in c.chunks_exact(n).enumerate() {
        for (j, &x) in row.iter().enumerate() {
            sum = sum.wrapping_add(x.wrapping_mul(((i + 1) * (j + 1)) as u32));
        }
    }
    sum
}

fn subset_zeta(n: usize) -> u32 {
    let mut f: Vec<u32> = (0..1u32 << n)
        .map(|mask| mask.count_ones().pow(2))
        .collect();
    for bit in 0..n {
        let half = 1 << bit;
        for block in f.chunks_exact_mut(2 * half) {
            let (lo, hi) = block.split_at_mut(half);
            for (dst, &x) in hi.iter_mut().zip(lo.iter()) {
                *dst = dst.wrapping_add(x);
            }
        }
    }
    f.into_iter().fold(0, u32::wrapping_add)
}

fn partitions(n: usize) -> u32 {
    let mut p = vec![0u32; n + 1];
    p[0] = 1;
    for i in 1..=n {
        let mut sum = 0u32;
        for k in 1.. {
            let first = k * (3 * k - 1) / 2;
            if first > i {
                break;
            }
            let mut pair = p[i - first];
            let second = first + k;
            if second <= i {
                pair = pair.wrapping_add(p[i - second]);
            }
            sum = if k % 2 == 1 {
                sum.wrapping_add(pair)
            } else {
                sum.wrapping_sub(pair)
            };
        }
        p[i] = sum;
    }
    p[n]
}

fn solve(input: &str) -> Option<u32> {
    let mut words = input.split_ascii_whitespace();
    let mode: u32 = words.next()?.parse().ok()?;
    let n: usize = words.next()?.parse().ok()?;
    if words.next().is_some() || n == 0 {
        return None;
    }
    match mode {
        0 if n <= 15 => Some(queens((1 << n) - 1, 0, 0, 0)),
        1 if n <= 64_000_000 => Some(sieve(n)),
        2 | 3 if n <= 1024 => Some(matrix(n, mode == 3)),
        4 if n <= 25 => Some(subset_zeta(n)),
        5 if n <= 650_000 => Some(partitions(n)),
        _ => None,
    }
}

fn main() -> ExitCode {
    let Ok(input) = io::read_to_string(io::stdin()) else {
        return ExitCode::FAILURE;
    };
    let Some(answer) = solve(&input) else {
        return ExitCode::FAILURE;
    };
    println!("{answer}");
    ExitCode::SUCCESS
}
