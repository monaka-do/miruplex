# v0.8 ｜ Phase 2.1〜2.3

基点 18722c43956c9b509ace8a2b32ccd35f438a8f63。Lean 4.19.0 と Python 3.9 以上でルートから `python tools/check_formal.py`。公開定理75本と実行検査99件。公理は propext、Classical.choice、Quot.sound の部分集合。[検査記録](../tests/fixtures/phase2-3.txt)。旧版の検査記録は保存した。

## 2.1 所有権と交替

[Allocations.lean](Allocations.lean) の追記専用表で実体IDを添字、所有権を実体内の一意な連番とする。外部共有分は external へ一度だけ課金。aliasCharge、stillOwned、copied で参照追加、他者返却、別コピーを検査する。空になった行のIDは再利用しない。実装のデータ構造を指定するものではない。独立コピーは確保前に copy を受理できることを確認する。既存の索引・計測・表示の課金には同じ実体を含めない。

[Protocol.lean](Protocol.lean) の receive を外部入口とする。runOne は内部の単一遷移であり、製品から直接呼ばない。拡張権限は Worker 世代・線形メモリ世代・予約通番で識別する。ジョブの ticket は別に管理する。CT-33 は wrongGrant、grantSerial、noReuse と旧失敗の重複例で検査。Worker喪失中も容量と未精算予約を保ち、旧実行終了と実解放確認が揃うまで次の実行・拡張を待たせる。上限100、旧64、新48では旧64を保持して新規確保を見送る。

CT-35 は初期案で submit→start→loss 0→released 0→done 0 2 を実行し、実行枠が空でも draining が some 0 のままとなった。解放確認を freed に記録し、両通知で drain を再判定する。earlyRelease、drainReady、lateRelease と両順の回帰例で検査した。done は停止・後始末確認済みの精算、released はメモリの解放確認。いずれかが届かない場合は安全側で待機する。

## 2.2 需要と世代

フォント変更では計測世代を更新し、影響文書ごとに描画世代を進める。未確定の明示要求は新番号で再要求し、旧表示を残す。旧世代の投入、キャッシュ登録、ヒット、生成終了、表示確定に照合を設けた。CT-34 は bumped、sameRevision、oldIndex、staleRequest、oldFrameBlocked と、生成中・準備中・表示後・無関係文書の例で検査。影響が不明なら対象文書をすべて含める。旧キーの索引は再利用せず通常の退避まで残り得る。既存の mergeReservation、requeueCancelled、deferred も再検査した。

## 2.3 統合と差分テスト

receiveSafe と sessionTrace が任意の有限 Input 列に対して Sound を保存する。外部実体の課金と管理予算は帰納証明の範囲。各通知順の全経路の進行性や、物理実体が正しいIDに対応することはこの定理の結論に含まない。

[ProtocolTests.lean](ProtocolTests.lean) の ct33、ct34、ct35 を同じ初期状態から製品側にも順番に与える。各入力を反映した直後に1行記録する。無効果の通知も省かない。実装側の時計やポインタは比較せず、外部IDは発行順に正規化する。期待値の生成と比較は次の通り。

```sh
python tools/check_formal.py > lean.log
python tools/compare_protocol.py lean.log > expected.json
python tests/compare_protocol.py
# 製品側が独立に生成した actual.json がある場合
python tools/compare_protocol.py lean.log actual.json
```

JSONはケースIDをキー、操作順の配列を値とする。各行は比較ツールの COLUMNS にある20項目を整数で持つ。予約・実行・要求番号の欠如は0、フラグは0または1。revision0 は文書0、latest は先頭要求、shown は先頭表示の番号。history と leases は件数。memoryAtGrant は予約時のメモリ世代。20操作の比較で最初の差のケース・操作番号・項目を報告。短縮時も同一の差を再現する最短の接頭辞を残す。比較器は正常1例と異常5例で検査。製品側の出力は未取得。

Phase 3 では入力・展開バイトを記録し、Phase 5〜7 で実体別の所有者・ジョブ・表示・キャッシュ結果を追加する。現在の20項目は3ケース用で、全内部状態の同一性を保証しない。実装の割当・解放の正確さ、フォント依存集合、複数需要の任意の合流列の進行性、固定幅整数とRSSは未検証。単一実行のためWorker交替を直列化し、複数線形メモリの同時実行は扱わない。
