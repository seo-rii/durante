use std::{hint::black_box, thread, time::Duration};

fn main() {
    const CHUNK_BYTES: usize = 8 * 1024 * 1024;
    let mut resident = Vec::with_capacity(12);
    for _ in 0..12 {
        let mut chunk = vec![0_u8; CHUNK_BYTES];
        for page in chunk.chunks_mut(4096) {
            page[0] = 1;
        }
        resident.push(chunk);
    }
    black_box(&resident);
    thread::sleep(Duration::from_millis(250));
    black_box(&resident);
}
