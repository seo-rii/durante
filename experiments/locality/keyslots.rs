// Sum the distances between equal keys with two layouts of the same history.
use std::io::{self, Read};
use std::process::ExitCode;

#[cfg(not(split))]
#[repr(C)]
#[derive(Clone, Default)]
struct Slot {
    count: u64,
    sum: u64,
}

fn parameters() -> Option<(u32, u32, u32, u32, u32)> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).ok()?;
    let mut fields = input.split_ascii_whitespace();
    let mut number = || {
        let s = fields.next()?;
        if !s.bytes().all(|b| b.is_ascii_digit()) {
            return None;
        }
        s.parse::<u32>().ok()
    };
    let (n, slots, active, multiplier, seed) =
        (number()?, number()?, number()?, number()?, number()?);
    if !(1..=1048576).contains(&n)
        || !(1..=524288).contains(&slots)
        || !slots.is_power_of_two()
        || !active.is_power_of_two()
        || active > slots
        || multiplier & 1 == 0
        || seed == 0
        || fields.next().is_some()
    {
        return None;
    }
    Some((n, slots, active, multiplier, seed))
}

fn main() -> ExitCode {
    let Some((n, slots, active, multiplier, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    #[cfg(not(split))]
    let mut packed = vec![Slot::default(); slots as usize];
    #[cfg(split)]
    let mut counts = vec![0u64; slots as usize];
    #[cfg(split)]
    let mut sums = vec![0u64; slots as usize];

    // Even if all keys agree, the total is (n^3 - n) / 6, below 2^60.
    let mut answer = 0u64;
    for i in 1..=u64::from(n) {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        let key = (state >> 13) & (active - 1);
        let physical = (key.wrapping_mul(multiplier) & (slots - 1)) as usize;
        #[cfg(not(split))]
        let Slot { count, sum } = &mut packed[physical];
        #[cfg(split)]
        let (count, sum) = (&mut counts[physical], &mut sums[physical]);
        answer += i * *count - *sum;
        *count += 1;
        *sum += i;
    }
    println!("{answer}");
    ExitCode::SUCCESS
}
