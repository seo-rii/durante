// Compare interleaved recording channels with a calibrated reference.
use std::io::{self, Read};

fn words(input: &mut impl Read, count: usize, limit: u32) -> io::Result<Vec<i32>> {
    let mut bytes = vec![0; 4 * count];
    input.read_exact(&mut bytes)?;
    let mut values = Vec::with_capacity(count);
    for chunk in bytes.chunks_exact(4) {
        let x = u32::from_le_bytes(chunk.try_into().unwrap());
        if x > limit {
            return Err(io::ErrorKind::InvalidData.into());
        }
        values.push(x as i32);
    }
    Ok(values)
}

fn main() -> io::Result<()> {
    let mut input = io::stdin().lock();
    let header = words(&mut input, 4, 1024)?;
    let n = header[0] as usize;
    let channels = header[1] as usize;
    let pitch = header[2] as usize;
    let q = header[3] as usize;
    if n == 0
        || channels == 0
        || pitch == 0
        || channels % pitch != 0
        || q == 0
        || q > 256
        || n * channels * q > 1 << 24
    {
        return Err(io::ErrorKind::InvalidData.into());
    }
    let reference = words(&mut input, n, 4095)?;
    let offsets = words(&mut input, q, 31)?;
    let recording = words(&mut input, n * channels, 4095)?;
    if input.read(&mut [0])? != 0 {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let mut total = 0u64;
    for offset in offsets {
        for ch in 0..channels {
            let start = (ch / pitch) * (pitch * n) + ch % pitch;
            #[cfg(checked)]
            let samples = (0..n).map(|i| recording[start + i * pitch]);
            #[cfg(not(checked))]
            let samples = recording[start..].iter().step_by(pitch).copied();
            let mut error = 0u64;
            for (&target, value) in reference.iter().zip(samples) {
                let delta = value - target - offset;
                error += (delta * delta) as u64;
            }
            total += (ch as u64 + 1) * error;
        }
    }
    println!("{total}");
    Ok(())
}
