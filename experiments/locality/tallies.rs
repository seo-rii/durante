use std::io::{self, Read};

#[cfg(blocked)]
const WIDTH: usize = 256;

#[cfg(blocked)]
struct Tallies {
    cells: Vec<u32>,
    blocks: Vec<u32>,
}

#[cfg(blocked)]
impl Tallies {
    fn new(n: usize) -> Self {
        Self {
            cells: vec![0; n],
            blocks: vec![0; n.div_ceil(WIDTH)],
        }
    }

    fn add(&mut self, x: usize) {
        self.cells[x] += 1;
        self.blocks[x / WIDTH] += 1;
    }

    fn prefix(&self, x: usize) -> u32 {
        let block = x / WIDTH;
        self.blocks[..block].iter().sum::<u32>() + self.cells[block * WIDTH..=x].iter().sum::<u32>()
    }
}

#[cfg(not(blocked))]
struct Tallies {
    tree: Vec<u32>,
}

#[cfg(not(blocked))]
impl Tallies {
    fn new(n: usize) -> Self {
        Self {
            tree: vec![0; n + 1],
        }
    }

    fn add(&mut self, x: usize) {
        let mut i = x + 1;
        while i < self.tree.len() {
            self.tree[i] += 1;
            i += i & i.wrapping_neg();
        }
    }

    fn prefix(&self, x: usize) -> u32 {
        let mut count = 0;
        let mut i = x + 1;
        while i > 0 {
            count += self.tree[i];
            i &= i - 1;
        }
        count
    }
}

fn main() -> io::Result<()> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input)?;
    let mut fields = input.split_ascii_whitespace();
    let mut number = || {
        fields
            .next()
            .filter(|s| s.as_bytes().iter().all(u8::is_ascii_digit))
            .and_then(|s| s.parse::<u32>().ok())
            .ok_or(io::ErrorKind::InvalidData)
    };
    let n = number()?;
    let period = number()?;
    let days = number()?;
    let seed = number()?;
    let mix = number()?;
    if !n.is_power_of_two()
        || n > 262144
        || !(1..=65536).contains(&period)
        || !(1..=65536).contains(&days)
        || u64::from(period) * u64::from(days) > 1048576
        || mix > 1
        || fields.next().is_some()
    {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let mut tally = Tallies::new(n as usize);
    let mut total = 0;
    let mut weighted = 0;
    for day in 0..days {
        let mut state = seed;
        for j in 0..period {
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            let cell = ((state >> 14) & (n - 1)) as usize;
            let update = if mix == 0 { j % 64 != 63 } else { j % 4 == 0 };
            if update {
                tally.add(cell);
            } else {
                let count = u64::from(tally.prefix(cell));
                total += count;
                weighted += count * u64::from(day * period + j + 1);
            }
        }
    }
    println!("{total} {weighted}");
    Ok(())
}
