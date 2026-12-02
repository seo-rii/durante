use std::io::{self, Read};

fn main() {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).unwrap();
    let mut values = input.split_whitespace().map(|v| v.parse::<i64>().unwrap());
    let n = values.next().unwrap() as usize;
    let m = values.next().unwrap() as usize;
    let a: Vec<_> = values.by_ref().take(n).collect();
    let b: Vec<_> = values.take(m).collect();
    let mut product = vec![0; n + m - 1];
    for (i, x) in a.iter().enumerate() {
        for (j, y) in b.iter().enumerate() {
            product[i + j] += x * y;
        }
    }
    let answer: Vec<_> = product.iter().map(ToString::to_string).collect();
    println!("{}", answer.join(" "));
}
