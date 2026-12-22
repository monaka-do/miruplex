// Feed the production type the same traces as formal/ZipBudget.lean.
#[path = "../src/package/ledger.rs"]
mod ledger;
use ledger::Ledger;
use std::io::{self, BufRead};

fn main() {
    let mut state = Ledger::new(0);
    for row in io::stdin().lock().lines() {
        let row = row.unwrap();
        let fields = row.split_whitespace().collect::<Vec<_>>();
        let num = |s: &str| s.parse::<u64>().unwrap();
        let ok = match fields.as_slice() {
            ["new", n] => {
                state = Ledger::new(num(n));
                continue;
            }
            ["close"] => state.close(),
            [b, n, r, z] => state.charge(num(b), num(n), num(r), num(z)),
            _ => panic!("invalid trace"),
        };
        println!(
            "Z {} {} {}",
            u8::from(ok),
            state.used,
            u8::from(state.closed)
        );
    }
}
