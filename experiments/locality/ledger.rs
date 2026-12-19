use std::io::{self, Read};

#[derive(Clone, Copy)]
#[repr(C)]
struct Entry {
    parent: u32,
    change: i32,
}
const _: () = assert!(std::mem::size_of::<Entry>() == 8);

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
    let families = number()?;
    let active = number()?;
    let queries = number()?;
    let seed = number()?;
    let shuffled = number()?;
    if !families.is_power_of_two()
        || families > 65536
        || !active.is_power_of_two()
        || active > families
        || !(1..=262144).contains(&queries)
        || shuffled > 1
        || fields.next().is_some()
    {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let n = 64 * families;
    let slot = |i: u32| {
        if shuffled == 0 {
            return i;
        }
        let x = i.wrapping_mul(2246822519).wrapping_add(seed) & (n - 1);
        let x = (x ^ (x >> 11)).wrapping_mul(3266489917) & (n - 1);
        x ^ (x >> 7)
    };
    let mut ledger = vec![
        Entry {
            parent: 0,
            change: 0
        };
        n as usize
    ];
    let mut state = seed;
    for start in (0..n).step_by(64) {
        let mut parent = n;
        for j in 0..64 {
            if j >= 16 && (j - 16) % 12 == 0 {
                parent = slot(start + 15);
            }
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            let at = slot(start + j);
            ledger[at as usize] = Entry {
                parent,
                change: (state >> 16) as i32 - 32768,
            };
            parent = at;
        }
    }

    #[cfg(cached)]
    let mut balances = vec![i32::MIN; n as usize];
    let mut count = 0;
    let mut total = 0i64;
    for i in 0..queries {
        let account = i.wrapping_mul(2654435761).wrapping_add(seed) & (4 * active - 1);
        let mut at = slot(64 * (account / 4) + 27 + 12 * (account % 4));
        let mut balance = 0;
        #[cfg(cached)]
        {
            let mut path = [0u32; 28];
            let mut depth = 0;
            while at != n && balances[at as usize] == i32::MIN {
                path[depth] = at;
                depth += 1;
                at = ledger[at as usize].parent;
            }
            if at != n {
                balance = balances[at as usize];
            }
            for &id in path[..depth].iter().rev() {
                balance += ledger[id as usize].change;
                balances[id as usize] = balance;
            }
        }
        #[cfg(not(cached))]
        while at != n {
            balance += ledger[at as usize].change;
            at = ledger[at as usize].parent;
        }
        if balance < 0 {
            count += 1;
            total += i64::from(-balance) * i64::from(i + 1);
        }
    }
    println!("{count} {total}");
    Ok(())
}
