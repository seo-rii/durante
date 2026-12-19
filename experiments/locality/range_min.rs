// Minimum over each half-open range of an immutable array of unsigned words.
use std::io::{self, Read};

fn main() -> io::Result<()> {
    let mut input = io::stdin().lock();
    let mut header = [0; 8];
    input.read_exact(&mut header)?;
    let n = u32::from_le_bytes(header[..4].try_into().unwrap()) as usize;
    let q = u32::from_le_bytes(header[4..].try_into().unwrap()) as usize;
    if !(1..=524288).contains(&n) || !(1..=250000).contains(&q) {
        return Err(io::ErrorKind::InvalidData.into());
    }
    let mut bytes = vec![0; 4 * (n + 2 * q)];
    input.read_exact(&mut bytes)?;
    if input.read(&mut [0])? != 0 {
        return Err(io::ErrorKind::InvalidData.into());
    }
    let data: Vec<u32> = bytes
        .chunks_exact(4)
        .map(|s| u32::from_le_bytes(s.try_into().unwrap()))
        .collect();

    #[cfg(segment)]
    let query = {
        let mut tree = vec![0; 2 * n];
        tree[n..].copy_from_slice(&data[..n]);
        for i in (1..n).rev() {
            tree[i] = tree[2 * i].min(tree[2 * i + 1]);
        }
        move |l: usize, r: usize| {
            let (mut l, mut r) = (l + n, r + n);
            let mut value = u32::MAX;
            while l < r {
                if l & 1 != 0 {
                    value = value.min(tree[l]);
                    l += 1;
                }
                if r & 1 != 0 {
                    r -= 1;
                    value = value.min(tree[r]);
                }
                l /= 2;
                r /= 2;
            }
            value
        }
    };
    #[cfg(not(segment))]
    let query = {
        let mut levels = vec![data[..n].to_vec()];
        let mut half = 1;
        while 2 * half <= n {
            let prev = levels.last().unwrap();
            let row = (0..=n - 2 * half)
                .map(|i| prev[i].min(prev[i + half]))
                .collect();
            levels.push(row);
            half *= 2;
        }
        move |l: usize, r: usize| {
            let k = (r - l).ilog2() as usize;
            levels[k][l].min(levels[k][r - (1 << k)])
        }
    };

    let mut hash = 14_695_981_039_346_656_037u64;
    for bounds in data[n..].chunks_exact(2) {
        let (l, r) = (bounds[0] as usize, bounds[1] as usize);
        if l >= r || r > n {
            return Err(io::ErrorKind::InvalidData.into());
        }
        hash = (hash ^ u64::from(query(l, r))).wrapping_mul(1_099_511_628_211);
    }
    println!("{hash}");
    Ok(())
}
