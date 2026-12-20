//! 受理境界の直下・一致・超過を ZIP 層だけで判定。範囲内なら次の OPC 層で止まる。
use rebuild_xml::{
    package::{load, open, Stage},
    Fault,
};
use std::io::{Cursor, Write};
use zip::{write::FileOptions, CompressionMethod, ZipWriter};
fn packed(sizes: &[usize], method: CompressionMethod) -> Vec<u8> {
    let mut zip = ZipWriter::new(Cursor::new(vec![]));
    for (i, n) in sizes.iter().enumerate() {
        zip.start_file(
            format!("part{i}.xml"),
            FileOptions::default().compression_method(method),
        )
        .unwrap();
        zip.write_all(&vec![b'a'; *n]).unwrap();
    }
    zip.finish().unwrap().into_inner()
}
fn expect(bytes: &[u8], stage: Stage, kind: Fault) {
    let e = load(bytes).err().unwrap();
    assert_eq!((e.stage, e.error.kind), (stage, kind));
}
#[test]
fn boundaries() {
    use CompressionMethod::{Deflated, Stored};
    let headers = packed(&[0, 0], Stored).len();
    const HALF: usize = 512 << 10;
    for delta in [0, 1, 2] {
        let input = packed(&[HALF, HALF - headers + delta - 1], Stored);
        assert_eq!(input.len(), (1 << 20) + delta - 1);
        for data in [
            input,
            packed(&vec![1; 47 + delta], Deflated),
            packed(&[HALF + delta - 1], Deflated),
            packed(&[HALF, HALF, HALF, HALF - 2, delta + 1], Deflated),
        ] {
            assert_eq!(open(&data).unwrap_err(), Fault::Limit);
            if delta == 2 {
                expect(&data, Stage::Zip, Fault::Limit)
            } else {
                expect(&data, Stage::Opc, Fault::Invalid)
            }
        }
    }
}
#[test]
fn corruption_and_reuse() {
    let mut data = packed(&[3], CompressionMethod::Stored);
    expect(&data[..data.len() - 1], Stage::Zip, Fault::Invalid);
    let center =
        u32::from_le_bytes(data[data.len() - 6..data.len() - 2].try_into().unwrap()) as usize;
    data[center - 1] ^= 1;
    expect(&data, Stage::Zip, Fault::Invalid);
    data[center - 1] ^= 1;
    for p in [8, center + 10] {
        data[p] = 99;
    }
    expect(&data, Stage::Zip, Fault::Unsupported);
    for p in [8, center + 10] {
        data[p] = 0;
    }
    expect(&data, Stage::Opc, Fault::Invalid);
}
