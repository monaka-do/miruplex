//! 合成 ZIP 審査対象。同じプロセスで異常後の正常要求も解く。
//! 実行は python3 -B evidence/rebuild-next/package_checks.py から。
use rebuild_xml::package;
use std::io::{self, Read};

fn main() {
    let mut input = io::stdin().lock();
    let mut size = [0u8; 4];
    while input.read_exact(&mut size).is_ok() {
        let n = u32::from_le_bytes(size) as usize;
        assert!(n <= (1 << 20) + 1);
        let mut bytes = vec![0; n];
        input.read_exact(&mut bytes).unwrap();
        match package::open_detailed(&bytes) {
            Ok(p) => println!(
                "ok {:?} {:?} {} {}",
                p.profile,
                p.role,
                crc32fast::hash(&p.content),
                p.layout.map(|b| crc32fast::hash(&b)).unwrap_or(0)
            ),
            Err(e) => println!("{:?} {} {}", e.kind, e.part_id, e.byte),
        }
    }
}
