// IOI 2011 Rice Hub. Input positions are already in nondecreasing order.
use std::io::{self, Read};

fn best_hub(positions: &[i64], budget: i64) -> usize {
    let mut prefix = vec![0; positions.len() + 1];
    for (i, &position) in positions.iter().enumerate() {
        prefix[i + 1] = prefix[i] + position;
    }

    let affordable = |count: usize| {
        (0..=positions.len() - count).any(|first| {
            // A cheapest group of this size is contiguous and its median minimizes cost.
            let end = first + count;
            let middle = first + count / 2;
            let hub = positions[middle];
            let left = hub * (middle - first) as i64 - (prefix[middle] - prefix[first]);
            let right = prefix[end] - prefix[middle] - hub * (end - middle) as i64;
            left + right <= budget
        })
    };

    let (mut low, mut high) = (0, positions.len());
    while low < high {
        let count = low + (high - low).div_ceil(2);
        if affordable(count) {
            low = count;
        } else {
            high = count - 1;
        }
    }
    low
}

fn main() {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).unwrap();
    let mut fields = input.split_ascii_whitespace();
    let count: usize = fields.next().unwrap().parse().unwrap();
    let _road_length: i64 = fields.next().unwrap().parse().unwrap();
    let budget: i64 = fields.next().unwrap().parse().unwrap();
    let positions = (0..count)
        .map(|_| fields.next().unwrap().parse().unwrap())
        .collect::<Vec<_>>();
    println!("{}", best_hub(&positions, budget));
}
