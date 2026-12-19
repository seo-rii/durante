use std::io::{self, Read};

fn word(input: &mut impl Read) -> io::Result<u32> {
    let mut bytes = [0; 4];
    input.read_exact(&mut bytes)?;
    Ok(u32::from_le_bytes(bytes))
}

fn main() -> io::Result<()> {
    let mut input = io::stdin().lock();
    let n = word(&mut input)?;
    let queries = word(&mut input)?;
    let steps = word(&mut input)?;
    if !(1..=491520).contains(&n) || !(1..=65537).contains(&queries) || !(1..=193).contains(&steps) {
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

    let mut hash = 14_695_981_039_346_656_037u64;
    for q in 0..queries {
        let mut vertex = q % n;
        for _ in 0..steps {
            vertex = links[vertex as usize];
        }
        hash = (hash ^ u64::from(vertex)).wrapping_mul(1_099_511_628_211);
    }
    println!("{hash}");
    Ok(())
}
