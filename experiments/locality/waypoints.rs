// Repeat a route on a network with one left and one right road per intersection.
use std::io::{self, Read};

#[derive(Clone, Copy)]
struct Road {
    destination: u32,
    toll: u32,
}

fn main() -> Result<(), &'static str> {
    let mut input = String::new();
    io::stdin()
        .read_to_string(&mut input)
        .map_err(|_| "stdin")?;
    let mut fields = input.split_ascii_whitespace();
    let mut number = || {
        let s = fields.next().ok_or("missing number")?;
        if !s.bytes().all(|b| b.is_ascii_digit()) {
            return Err("invalid number");
        }
        s.parse::<u32>().map_err(|_| "invalid number")
    };
    let (n, width, start, hops) = (number()?, number()?, number()?, number()?);
    let itinerary = fields.next().ok_or("missing itinerary")?;
    if n > 1048576
        || !(4..=n).contains(&width)
        || !width.is_power_of_two()
        || n % width != 0
        || start >= n
        || hops > 1048576
        || itinerary.len() > 64
        || !itinerary.bytes().all(|c| matches!(c, b'L' | b'R'))
        || fields.next().is_some()
    {
        return Err("invalid route");
    }

    let mut roads = Vec::with_capacity(n as usize);
    for u in 0..n {
        let base = u - u % width;
        let road = |value: u32, charge: u32| {
            let destination = base + value % width;
            let toll = 1 + (17 * u + 31 * destination + charge) % 65521;
            Road { destination, toll }
        };
        roads.push([road(109 * u + 1, 41), road(221 * u + 7, 97)]);
    }

    let mut current = start;
    let mut paid = 0u64;
    for turn in itinerary.bytes().cycle().take(hops as usize) {
        let road = roads[current as usize][usize::from(turn == b'R')];
        paid += u64::from(road.toll);
        current = road.destination;
    }
    println!("{}", paid * u64::from(n) + u64::from(current));
    Ok(())
}
