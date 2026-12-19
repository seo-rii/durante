use std::io::{self, Read};
#[cfg(not(tree))]
use std::{cmp::Reverse, collections::BinaryHeap};

fn main() -> io::Result<()> {
    let mut text = String::new();
    io::stdin().read_to_string(&mut text)?;
    let mut fields = text.split_ascii_whitespace();
    let mut number = || {
        fields
            .next()
            .filter(|s| s.as_bytes().iter().all(u8::is_ascii_digit))
            .and_then(|s| s.parse::<u32>().ok())
            .ok_or(io::ErrorKind::InvalidData)
    };
    let (k, n, order) = (number()?, number()?, number()?);
    if fields.next().is_some()
        || !k.is_power_of_two()
        || k > 65536
        || n < k
        || n > 1 << 18
        || n % k != 0
        || order > 1
    {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let len = n / k;
    let event = |stream: u32, offset: u32| {
        let time = if order == 0 {
            stream * len + offset
        } else {
            offset * k + stream
        };
        (u64::from(time) << 32) | u64::from(stream)
    };
    let mut next = vec![0u32; k as usize];
    #[cfg(tree)]
    let mut tree = {
        let mut t = vec![0u64; 2 * k as usize];
        for i in 0..k {
            t[(k + i) as usize] = event(i, 0);
        }
        for i in (1..k as usize).rev() {
            t[i] = t[2 * i].min(t[2 * i + 1]);
        }
        t
    };
    #[cfg(not(tree))]
    let mut heap: BinaryHeap<_> = (0..k).map(|id| Reverse(event(id, 0))).collect();

    let (mut streams, mut offsets) = (0u64, 0u64);
    for rank in 1..=u64::from(n) {
        #[cfg(tree)]
        let id = tree[1] as u32;
        #[cfg(not(tree))]
        let id = heap.pop().unwrap().0 as u32;
        next[id as usize] += 1;
        let pos = next[id as usize];
        streams += rank * u64::from(id + 1);
        offsets += rank * u64::from(pos);
        #[cfg(tree)]
        {
            let mut i = (k + id) as usize;
            tree[i] = if pos == len { u64::MAX } else { event(id, pos) };
            while i > 1 {
                i /= 2;
                tree[i] = tree[2 * i].min(tree[2 * i + 1]);
            }
        }
        #[cfg(not(tree))]
        if pos < len {
            heap.push(Reverse(event(id, pos)));
        }
    }
    println!("{streams} {offsets}");
    Ok(())
}
