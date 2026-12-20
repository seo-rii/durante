// Decode an MSB-first stream and weight each symbol by its position.
use std::io::{self, Read};

#[cfg(not(table))]
const LEAF: u32 = 1 << 31;

#[cfg(not(table))]
fn code_tree(short: u32) -> Vec<[u32; 2]> {
    // The root selects one of two complete subtrees. Within each,
    // number the internal nodes in heap order, starting at one.
    let mut tree = Vec::with_capacity((3 * short - 1) as usize);
    tree.push([1, short]);
    for (root, leaves, first) in [(1, short, 0), (short, 2 * short, short)] {
        for node in 1..leaves {
            let link = |child| {
                if child < leaves {
                    root + child - 1
                } else {
                    LEAF | (first + child - leaves)
                }
            };
            tree.push([link(2 * node), link(2 * node + 1)]);
        }
    }
    tree
}

fn main() -> Result<(), &'static str> {
    let mut input = Vec::new();
    io::stdin()
        .take(8 + 524288 * 19 / 8 + 1)
        .read_to_end(&mut input)
        .map_err(|_| "stdin")?;
    let width = u32::from_le_bytes(*input.first_chunk().ok_or("missing width")?);
    let count = u32::from_le_bytes(*input[4..].first_chunk().ok_or("missing count")?);
    if !(8..=19).contains(&width) || !(1..=524288).contains(&count) {
        return Err("invalid parameters");
    }
    let bytes = input.len() - 8;
    let bits = bytes * 8;
    if bits < (count * (width - 1)) as usize || bytes > (count * width).div_ceil(8) as usize {
        return Err("invalid payload length");
    }

    let short = 1u32 << (width - 2);
    #[cfg(not(table))]
    let tree = code_tree(short);
    #[cfg(table)]
    let entries: Vec<(u32, u32)> = (0..4 * short)
        .map(|code| {
            if code < 2 * short {
                (width - 1, code >> 1)
            } else {
                (width, code - short)
            }
        })
        .collect();
    // A full lookup may extend past the last byte. Only the selected
    // code's length counts toward the original input bit budget.
    #[cfg(table)]
    input.extend_from_slice(&[0; 4]);
    let data = &input[8..];
    let mut used = 0usize;
    let mut sum = 0u64;
    for position in 1..=count {
        #[cfg(not(table))]
        let symbol = {
            let mut node = 0usize;
            loop {
                let byte = *data.get(used / 8).ok_or("truncated code")?;
                let bit = (byte >> (7 - used % 8)) & 1;
                used += 1;
                let child = tree[node][bit as usize];
                if child & LEAF != 0 {
                    break child ^ LEAF;
                }
                node = child as usize;
            }
        };
        #[cfg(table)]
        let symbol = {
            let word = u32::from_be_bytes(*data[used / 8..].first_chunk().ok_or("truncated code")?);
            let code = (word << (used % 8)) >> (32 - width);
            let (length, symbol) = entries[code as usize];
            used += length as usize;
            if used > bits {
                return Err("truncated code");
            }
            symbol
        };
        sum += u64::from(position) * u64::from(symbol + 1);
    }
    let padding = bits - used;
    if padding >= 8 || data[bytes - 1] & ((1u8 << padding) - 1) != 0 {
        return Err("extra bytes or nonzero padding");
    }
    println!("{sum} {used}");
    Ok(())
}
