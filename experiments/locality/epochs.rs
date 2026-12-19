use std::io::{self, Read};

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
    let days = number()?;
    let visits = number()?;
    let mut state = number()?;
    if !n.is_power_of_two()
        || n > 4194304
        || !(1..=64).contains(&days)
        || !(1..=8192).contains(&visits)
        || state == 0
        || fields.next().is_some()
    {
        return Err(io::ErrorKind::InvalidData.into());
    }

    let mut last = vec![0u32; n as usize];
    let mut score = 0u32;
    for day in 1..=days {
        #[cfg(stamp)]
        let mark = day;
        #[cfg(not(stamp))]
        let mark = {
            if day > 1 {
                last.fill(0);
            }
            1
        };
        let mut distinct = 0u32;
        for _ in 0..visits {
            state ^= state << 13;
            state ^= state >> 17;
            state ^= state << 5;
            let visitor = (state & (n - 1)) as usize;
            distinct += u32::from(last[visitor] != mark);
            last[visitor] = mark;
        }
        score += day * distinct;
    }
    println!("{score}");
    Ok(())
}
