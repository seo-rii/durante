// Visit every starting vertex once per round. Use --cfg lift for binary lifting.
use std::io::{self, Read};

fn word(input: &mut impl Read) -> io::Result<u32> {
    let mut bytes = [0; 4];
    input.read_exact(&mut bytes)?;
    Ok(u32::from_le_bytes(bytes))
}

fn main() -> io::Result<()> {
    let mut input = io::stdin().lock();
    let n = word(&mut input)?;
    let steps = word(&mut input)?;
    let rounds = word(&mut input)?;
    if !(1..=1048576).contains(&n) || !(1..=512).contains(&steps) || !(1..=256).contains(&rounds) {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let mut bytes = vec![0; 4 * n as usize];
    input.read_exact(&mut bytes)?;
    if input.read(&mut [0])? != 0 {
        return Err(io::ErrorKind::InvalidData.into());
    }
    let mut links = Vec::with_capacity(n as usize);
    for chunk in bytes.chunks_exact(4) {
        let next = u32::from_le_bytes(chunk.try_into().unwrap());
        if next >= n {
            return Err(io::ErrorKind::InvalidData.into());
        }
        links.push(next);
    }

    #[cfg(lift)]
    let table = {
        let mut table = vec![links];
        for _ in 0..steps.ilog2() {
            let prev = table.last().unwrap();
            let row = prev.iter().map(|&next| prev[next as usize]).collect();
            table.push(row);
        }
        table
    };

    let mut sum = 0u64;
    for i in 0..n * rounds {
        let mut v = i % n;
        #[cfg(lift)]
        {
            let mut bits = steps;
            for row in &table {
                if bits & 1 != 0 {
                    v = row[v as usize];
                }
                bits >>= 1;
            }
        }
        #[cfg(not(lift))]
        for _ in 0..steps {
            v = links[v as usize];
        }
        sum = sum.wrapping_add(u64::from(i + 1) * u64::from(v + 1));
    }
    println!("{sum}");
    Ok(())
}
