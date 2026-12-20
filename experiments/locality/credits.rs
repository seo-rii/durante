// Accumulate the sum of squared signed balances after every transfer.
use std::io::{self, Read};
use std::process::ExitCode;

fn number(token: &str) -> Option<u64> {
    if !token.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    token.parse().ok()
}

fn parameters() -> Option<(i64, usize, usize, u64)> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).ok()?;
    let mut fields = input
        .split(|c| matches!(c, ' ' | '\t'..='\r'))
        .filter(|s| !s.is_empty());
    let n = number(fields.next()?)?;
    let accounts = number(fields.next()?)?;
    let mode = fields.next()?;
    let seed = number(fields.next()?)?;
    if !(1..=786432).contains(&n)
        || !(16..=1048576).contains(&accounts)
        || !accounts.is_power_of_two()
        || seed == 0
        || fields.next().is_some()
    {
        return None;
    }
    let targets = match mode {
        "hubs" => 15,
        "full" => accounts - 1,
        _ => return None,
    };
    Some((n as i64, accounts as usize, targets as usize, seed))
}

fn main() -> ExitCode {
    let Some((n, accounts, targets, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let mut balance = vec![0i64; accounts];
    let mut answer = 0i64;
    #[cfg(not(weighted))]
    let mut current = 0i64;
    for _left in (1..=n).rev() {
        state ^= state << 13;
        state ^= state >> 7;
        state ^= state << 17;
        let a = (state >> 44) as usize & (accounts - 1);
        let b = (state >> 24) as usize & targets;
        let amount = 1 + (((state >> 8) & 65535) % 3) as i64;
        let mut delta = 0;
        if a != b {
            delta = 2 * amount * (balance[b] - balance[a] + amount);
            balance[a] -= amount;
            balance[b] += amount;
        }
        #[cfg(weighted)]
        {
            // Count this change once for each snapshot it affects.
            answer += _left * delta;
        }
        #[cfg(not(weighted))]
        {
            current += delta;
            answer += current;
        }
    }
    println!("{answer}");
    ExitCode::SUCCESS
}
