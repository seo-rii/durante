// Sort cyclic rotations by doubling the prefix length at every step.
use std::io::{self, Read};
use std::process::ExitCode;

fn parameters() -> Option<(usize, usize, u32)> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).ok()?;
    let mut fields = input.split_ascii_whitespace();
    let mut number = || {
        let s = fields.next()?;
        if !s.bytes().all(|b| b.is_ascii_digit()) {
            return None;
        }
        s.parse::<u32>().ok()
    };
    let (n, period, seed) = (number()?, number()?, number()?);
    if !(1..=65536).contains(&n)
        || period == 0
        || n % period != 0
        || seed == 0
        || fields.next().is_some()
    {
        return None;
    }
    Some((n as usize, period as usize, seed))
}

#[cfg(counting)]
fn counting_sort(
    input: &[usize],
    output: &mut [usize],
    counts: &mut [usize],
    key: impl Fn(usize) -> usize,
) {
    counts.fill(0);
    for &i in input {
        counts[key(i)] += 1;
    }
    let mut start = 0;
    for count in counts.iter_mut() {
        let size = *count;
        *count = start;
        start += size;
    }
    for &i in input {
        let k = key(i);
        output[counts[k]] = i;
        counts[k] += 1;
    }
}

fn main() -> ExitCode {
    let Some((n, period, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let mut rank = vec![0usize; n];
    for r in &mut rank[..period] {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        *r = (state >> 30) as usize;
    }
    for i in period..n {
        rank[i] = rank[i - period];
    }
    let mut next = vec![0usize; n];
    let mut order = vec![0usize; n];
    #[cfg(counting)]
    let mut counts = vec![0usize; n.max(4)];
    #[cfg(counting)]
    let mut buffer = vec![0usize; n];
    #[cfg(counting)]
    let mut classes = 4;

    let mut width = 1;
    while width < n {
        let second = |i: usize| {
            let j = i + width;
            rank[if j < n { j } else { j - n }]
        };
        let key = |i: usize| (rank[i], second(i));
        for (i, slot) in order.iter_mut().enumerate() {
            *slot = i;
        }
        #[cfg(counting)]
        {
            // Two stable passes leave identical rotations in position order.
            counting_sort(&order, &mut buffer, &mut counts[..classes], second);
            counting_sort(&buffer, &mut order, &mut counts[..classes], |i| rank[i]);
        }
        #[cfg(not(counting))]
        order.sort_unstable_by_key(|&i| (key(i), i));

        let mut distinct = 1;
        next[order[0]] = 0;
        for pair in order.windows(2) {
            distinct += usize::from(key(pair[0]) != key(pair[1]));
            next[pair[1]] = distinct - 1;
        }
        if distinct == n {
            break;
        }
        #[cfg(counting)]
        {
            classes = distinct;
        }
        std::mem::swap(&mut rank, &mut next);
        width *= 2;
    }
    let total: u64 = order
        .iter()
        .enumerate()
        .map(|(rank, &start)| (rank as u64 + 1) * (start as u64 + 1))
        .sum();
    println!("{total}");
    ExitCode::SUCCESS
}
