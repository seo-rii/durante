use std::io::{self, Read};

#[derive(Clone, Copy)]
struct Gate {
    next: u32,
    cost: i32,
}
const _: () = assert!(std::mem::size_of::<Gate>() == 8);

#[derive(Default, Clone, Copy)]
struct Rider {
    position: u32,
    used: i32,
    reserve: i32,
}

impl Rider {
    fn advance(&mut self, gates: &[Gate]) {
        let gate = gates[self.position as usize];
        self.position = gate.next;
        self.used += gate.cost;
        self.reserve = self.reserve.max(self.used);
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
    let steps = number()?;
    let seed = number()?;
    let shuffled = number()?;
    if !n.is_power_of_two()
        || !(4..=2097152).contains(&n)
        || !(1..=2097152).contains(&steps)
        || shuffled > 1
        || fields.next().is_some()
    {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let slot = |i: u32| {
        if shuffled == 0 {
            return i;
        }
        let x = i.wrapping_mul(2654435761).wrapping_add(seed) & (n - 1);
        let x = (x ^ (x >> 7)).wrapping_mul(2246822507) & (n - 1);
        x ^ (x >> 12)
    };
    let mut gates = vec![Gate { next: 0, cost: 0 }; n as usize];
    let mut riders = [Rider::default(); 4];
    let mut state = seed;
    let length = n / 4;
    for (r, rider) in riders.iter_mut().enumerate() {
        let start = r as u32 * length;
        let mut here = slot(start);
        rider.position = here;
        for j in 0..length {
            let next = slot(start + ((j + 1) & (length - 1)));
            state = state.wrapping_mul(1103515245).wrapping_add(12345);
            gates[here as usize] = Gate {
                next,
                cost: 2 * (state >> 24) as i32 - 255,
            };
            here = next;
        }
    }

    #[cfg(interleaved)]
    for _ in 0..steps {
        riders[0].advance(&gates);
        riders[1].advance(&gates);
        riders[2].advance(&gates);
        riders[3].advance(&gates);
    }
    #[cfg(not(interleaved))]
    for rider in &mut riders {
        for _ in 0..steps {
            rider.advance(&gates);
        }
    }
    let [a, b, c, d] = riders;
    println!("{} {} {} {}", a.reserve, b.reserve, c.reserve, d.reserve);
    Ok(())
}
