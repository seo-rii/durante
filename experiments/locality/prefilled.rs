use std::io::{self, Read};

fn tariff(station: u32) -> u32 {
    7 * station + 11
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
    let visits = number()?;
    let mut state = number()?;
    if !(1..=16777216).contains(&n) || !(1..=524288).contains(&visits) || fields.next().is_some() {
        return Err(io::ErrorKind::InvalidData.into());
    }

    #[cfg(lazy)]
    let mut table = vec![0u32; n as usize];
    #[cfg(not(lazy))]
    let mut table: Vec<u32> = (0..n).map(tariff).collect();

    let mut paid = 0u64;
    for _ in 0..visits {
        state = state.wrapping_mul(22695477).wrapping_add(1);
        let station = ((u64::from(state) * u64::from(n)) >> 32) as u32;
        #[cfg(lazy)]
        {
            paid += u64::from(tariff(station));
        }
        let fee = &mut table[station as usize];
        paid += u64::from(*fee);
        *fee += 1;
    }
    println!("{paid}");
    Ok(())
}
