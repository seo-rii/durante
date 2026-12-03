// ICPC World Finals 2017, Money for Nothing. Each offer gives a price and day.
use std::io::{self, Read};
use std::ops::Range;

type Offer = (i64, i64);

struct Row {
    producer: Offer,
    feasible: Range<usize>,
}

fn best_profit(rows: &[Row], consumers: &[Offer], candidates: Range<usize>) -> i64 {
    if rows.is_empty() {
        return 0;
    }
    let middle = rows.len() / 2;
    let row = &rows[middle];
    let (price, day) = row.producer;
    let start = candidates.start.max(row.feasible.start);
    let end = candidates.end.min(row.feasible.end);
    let mut best = start;
    let mut profit = 0;
    for (offset, &(bid, until)) in consumers[start..end].iter().enumerate() {
        let value = (bid - price) * (until - day);
        if value > profit {
            profit = value;
            best = start + offset;
        }
    }

    // On the two frontiers, price increases and day decreases. The leftmost
    // optimal consumer can only move right as the producer index increases.
    let left = best_profit(&rows[..middle], consumers, candidates.start..best + 1);
    let right = best_profit(&rows[middle + 1..], consumers, best..candidates.end);
    profit.max(left).max(right)
}

fn solve(mut supply: Vec<Offer>, mut demand: Vec<Offer>) -> i64 {
    supply.sort_unstable();
    demand.sort_unstable();

    let mut consumers = Vec::new();
    for (bid, until) in demand.into_iter().rev() {
        if consumers.last().is_none_or(|&(_, day)| until > day) {
            consumers.push((bid, until));
        }
    }
    consumers.reverse();

    let mut rows = Vec::new();
    let mut earliest = i64::MAX;
    let (mut first, mut past) = (0, 0);
    for (price, day) in supply {
        if day >= earliest {
            continue;
        }
        earliest = day;
        while first < consumers.len() && consumers[first].0 <= price {
            first += 1;
        }
        while past < consumers.len() && consumers[past].1 > day {
            past += 1;
        }
        if first < past {
            rows.push(Row {
                producer: (price, day),
                feasible: first..past,
            });
        }
    }
    best_profit(&rows, &consumers, 0..consumers.len())
}

fn main() {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).unwrap();
    let mut fields = input.split_ascii_whitespace();
    let producers: usize = fields.next().unwrap().parse().unwrap();
    let consumers: usize = fields.next().unwrap().parse().unwrap();
    let mut offers = || {
        let price = fields.next().unwrap().parse().unwrap();
        let day = fields.next().unwrap().parse().unwrap();
        (price, day)
    };
    let supply = (0..producers).map(|_| offers()).collect();
    let demand = (0..consumers).map(|_| offers()).collect();
    println!("{}", solve(supply, demand));
}
