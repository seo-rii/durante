use std::hint::black_box;
use std::io::{self, Read};
use std::thread;
use std::time::Duration;

fn main() {
    let mut mode = [0_u8; 1];
    io::stdin().read_exact(&mut mode).unwrap();
    if mode == [b'e'] {
        std::process::abort();
    }
    let allocation = vec![7_u64; 12 * 1024 * 1024].into_boxed_slice();
    black_box(&allocation);
    thread::sleep(Duration::from_millis(250));
    black_box(&allocation);
}
