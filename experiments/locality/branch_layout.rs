// Classify the same queries in a breadth-first or preorder decision tree.
use std::io::{self, Read};
use std::process::ExitCode;

fn terminal(id: i32, bottom: i32) -> bool {
    id >= bottom || (id >= bottom / 2 && id % 3 == 0)
}

fn children(id: i32, left: i32, right: i32) -> [i32; 2] {
    if matches!(id % 5, 2 | 4) {
        [right, left]
    } else {
        [left, right]
    }
}

#[cfg(not(preorder))]
fn build(bottom: i32) -> Vec<[i32; 2]> {
    let mut tree = Vec::with_capacity((bottom - 1) as usize);
    // Internal children get consecutive slots in logical ID order.
    let mut next = 1;
    let mut link = |id| {
        if terminal(id, bottom) {
            return -id;
        }
        let slot = next;
        next += 1;
        slot
    };
    for id in 1..bottom {
        if !terminal(id, bottom) {
            tree.push(children(id, link(2 * id), link(2 * id + 1)));
        }
    }
    tree
}

#[cfg(preorder)]
fn build(bottom: i32) -> Vec<[i32; 2]> {
    fn append(tree: &mut Vec<[i32; 2]>, id: i32, bottom: i32) -> i32 {
        if terminal(id, bottom) {
            return -id;
        }
        let slot = tree.len();
        tree.push([0, 0]);
        let left = append(tree, 2 * id, bottom);
        let right = append(tree, 2 * id + 1, bottom);
        tree[slot] = children(id, left, right);
        slot as i32
    }
    let mut tree = Vec::with_capacity((bottom - 1) as usize);
    append(&mut tree, 1, bottom);
    tree
}

fn parameters() -> Option<(u32, u32, u32, u32)> {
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
    let (depth, count, bits, seed) = (number()?, number()?, number()?, number()?);
    if !(2..=19).contains(&depth)
        || !(1..=131072).contains(&count)
        || bits > depth
        || seed == 0
        || fields.next().is_some()
    {
        return None;
    }
    Some((depth, count, bits, seed))
}

fn main() -> ExitCode {
    let Some((depth, count, bits, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let tree = build(1 << depth);
    let mask = (1u32 << bits) - 1;
    let mut sum = 0u64;
    let mut links = 0u64;
    for i in 1..=count {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        let query = state & mask;
        let mut node = 0i32;
        let mut remaining = depth;
        while node >= 0 {
            remaining -= 1;
            let bit = (query >> remaining) & 1;
            node = tree[node as usize][bit as usize];
        }
        sum += u64::from(i) * (-node) as u64;
        links += u64::from(depth - remaining);
    }
    println!("{sum} {links}");
    ExitCode::SUCCESS
}
