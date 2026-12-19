use std::io::{self, Read};

#[inline(never)]
fn scores<const INITIAL: i32, const TOTAL: bool>(
    n: usize,
    mut indices: impl Iterator<Item = usize>,
) -> i64 {
    let mut table = vec![INITIAL; n];
    let mut answer: i64 = 0;
    for _ in 0..64 {
        let i = indices.next().unwrap() % n;
        table[i] += 1;
        answer += i64::from(table[i]);
    }
    if TOTAL {
        for value in table {
            answer += i64::from(value);
        }
    }
    answer
}

fn main() {
    let mut buf = String::new();
    io::stdin().read_to_string(&mut buf).unwrap();
    let mut numbers = buf
        .split_ascii_whitespace()
        .map(|v| v.parse::<usize>().unwrap());
    let kind = numbers.next().unwrap();
    let n = numbers.next().unwrap();
    assert!(n > 0 && n <= 1 << 24);
    let result = match kind {
        0 => scores::<0, false>(n, numbers),
        1 => scores::<-1, false>(n, numbers),
        2 => scores::<1000000007, false>(n, numbers),
        3 => scores::<-1, true>(n, numbers),
        4 => scores::<1000000007, true>(n, numbers),
        _ => unreachable!(),
    };
    println!("{result}");
}
