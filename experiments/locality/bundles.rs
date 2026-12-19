use std::io::{self, Read};

#[cfg(not(queues))]
fn cost(files: Vec<u64>) -> u64 {
    use std::cmp::Reverse;
    use std::collections::BinaryHeap;

    let mut heap: BinaryHeap<_> = files.into_iter().map(Reverse).collect();
    let mut total = 0;
    while heap.len() > 1 {
        let sum = heap.pop().unwrap().0 + heap.pop().unwrap().0;
        total += sum;
        heap.push(Reverse(sum));
    }
    total
}

#[cfg(queues)]
fn cost(mut files: Vec<u64>) -> u64 {
    use std::collections::VecDeque;

    fn take(files: &mut VecDeque<u64>, merged: &mut VecDeque<u64>) -> u64 {
        let queue = match (files.front(), merged.front()) {
            (None, _) => merged,
            (Some(x), Some(y)) if y < x => merged,
            _ => files,
        };
        queue.pop_front().unwrap()
    }

    let n = files.len();
    files.sort_unstable();
    let mut files = VecDeque::from(files);
    let mut merged = VecDeque::with_capacity(n - 1);
    let mut total = 0;
    for _ in 1..n {
        let sum = take(&mut files, &mut merged) + take(&mut files, &mut merged);
        total += sum;
        merged.push_back(sum);
    }
    total
}

fn main() -> io::Result<()> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input)?;
    let mut words = input.split_ascii_whitespace();
    let mut next = |limit: u64| {
        words
            .next()
            .and_then(|s| s.parse::<u64>().ok())
            .filter(|x| (1..=limit).contains(x))
            .ok_or(io::ErrorKind::InvalidData)
    };
    let n = next(192_000)? as usize;
    let mut files = Vec::with_capacity(n);
    for _ in 0..n {
        files.push(next(999_999)?);
    }
    if words.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }
    println!("{}", cost(files));
    Ok(())
}
