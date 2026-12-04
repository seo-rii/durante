use std::{hint::black_box, thread, time::Duration};

fn main() {
    const BYTES: usize = 96 * 1024 * 1024;
    let mut memory = vec![0_u8; BYTES];
    for page in memory.chunks_mut(4096) {
        page[0] = 1;
    }
    black_box(&memory);
    thread::sleep(Duration::from_millis(250));
    black_box(&memory);
}
