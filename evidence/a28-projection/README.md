# A28-28　PowerPoint 親図形と描画項目の対応保持

基点 0d3a6a31fac6656fd9dc5d5f5e913f7a3f20a9dc の未コミット実装。実装とローカルログの [SHA-256](hashes.txt)。設計の履歴は[判断ログ](../../docs/rebuild/a28-projection-log.md)。通常版の背景単独性と限定版の条件は維持。製品採用・成績変更なし。

## 対象と判断

- 詳細スライド直下の p:sp を対象とし、背景・レイアウト前置項目の後から元ツリー添字と子範囲終端を記録。非表示など未投影の親は登録しない。画像・表・グラフの範囲は区切りだけ。所有部品、元要素、範囲と順序、展開段落の先頭文字出典・連結全文、記号の属性出典と文字を配置前後に照合する。配置済み Page の検査後に範囲を破棄する。後段の background.rs の照合には既存の出典と offsets が残る。文書常駐や受理緩和なし。
- 初期の所有者・総数だけの対照では新規2試験が順序異常を見逃して失敗。完成時は parent_ranges、one_and_many、boundaries_and_failed_reservation、skipped_and_unrelated_items を含む Rust 144件成功。空・重複・範囲外、4096/4097、予約の容量オーバーフローを含む。実ヒープ枯渇は起こしていない。
- ホストで Group 8 B、Projection 48 B、親1件の試験で capacity 1。追加 Vec は初回に元要素数と4096の小さい方を予約、追加時の再確保なし。計画を複数保持する間はスライド分の領域が共存。WASM線形メモリのピーク、実際の総確保回数、性能差は未計測。
- 変更前の前景・縮小・背景16件成功。変更後のA28回帰97件成功（16件を含む）。通常版ホストの下記12出力は変更前後でバイト一致。8042790fは厳密 invalid、互換 limit のまま。互換で前景単独・背景単独は受理、背景と矩形の合成入力は通常版で limit。ホスト出力の比較はブラウザ転送量の測定を兼ねない。
- 限定コピーの既存試験で範囲外等14対照はページ出力なし。Chromium 156.0.8078.79、1440×900、DPR 1、フォント一覧 SHA-256 e68c3f37fb914ea298c842aea11946c56b8bb1a53605b1239eb0ef0e99e13049。各記録のPNG名とSHA-256は既存の evidence/a28-layers の同名記録に全一致。合成3、背景4（参照画像含む）、前景5。差分なしのため画像の重複登録なし。[合成](layers/record.json)・[背景](background/record.json)・[前景](foreground/record.json)。最初のローカルサーバー起動はソケット制限で中断。同じビルドで verify を再実行。記録は成功時の各出力を tools/evidence_record.py の inventory と実行レポートから作成。

## 再現

リポジトリ直下で既存のオフライン環境を使用。変更前に同じ cargo build で作った office を target/projection-before-office に保存。検証用 index.html、Rust wasm32、Chromium が必要。作業コピーの出力先は新規ディレクトリを使う。

```sh
export PYTHONPATH=tests/rebuild:tools/rebuild CARGO_NET_OFFLINE=true CHROME_BIN=/usr/bin/chromium
export A2822_TARGET="$PWD/target/rebuild-vertical" CARGO_TARGET_DIR="$PWD/target/rebuild-vertical"
cargo test --locked --offline --manifest-path src/rebuild/Cargo.toml --lib -- --nocapture
cargo build --offline --locked --manifest-path src/rebuild/Cargo.toml --example office
python -B -m unittest a28_foreground_text a28_stream a28_background a28 a289 a2810 a2811 a2812 a2813 a2814 a2815 a2816 a2824 a2825 a2826 a2827
python -B -c 'from a28_layers import build,verify,Path; verify(*build(Path("target/a28-projection").resolve()))'
```

通常版比較用の入力生成と確認（既存の固定合成資料と派生入力のみ）。

```python
import json, subprocess, hashlib
import a28_foreground as f, a28_fg_browser as fg, a28_layers as layer
raw, = [v for h,v in f.pinned(f.inputs()).items() if h.startswith('8042790f')]
for name,data in [('original',raw),('foreground',f.pack(fg.derivative())),('background',layer.q.package(layer.large())),('trial-input',layer.q.package(layer.layered(layer.shape())))]:
    for args in [[],['--compatible'],['--diagnose-compatible']]:
        before,after=[subprocess.run([p,*args],input=data,capture_output=True,check=True,timeout=60).stdout for p in ['target/projection-before-office', f.BINARY]]
        assert before==after, (name,args)
        d=json.loads(after)
        print(name,args,len(after),hashlib.sha256(after).hexdigest(),d.get('load',d.get('status','diagnostic')))
```

## 独立レビュー1回

projection_review がソース・単体試験を静的照合し、重大・中程度の指摘なし。単一項目の検査は親と件数まで。複数ランの後続 textN 出典だけの破損は検出しない。段落・記号の識別を超える保証はない。レビュー時点で未確認だった比較・回帰・ブラウザ結果は親が確認。再レビューなし。既存の小数座標と前景同士の半透明合成の残件、H22停止、製品統合保留、原本2/4件・10/17枚を維持する。
