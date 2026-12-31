# 第3回 v0.2 ｜ 文書セッション S1 の形式検証

**判定は条件付き。設計完了・実装承認は保留。** 実装前の抽象モデルを検査した。要求IDの再利用を許す解釈では反例がある。照合だけで遅着を排除できるとはいえない。下記の補足案は未承認。3草案は変更していない。

## 対象と合格条件

HEAD fb78eceeda334081f7b8b566597ba132d2317714 に対する作業ツリーの草案。SHA-256 は次のとおり。

- [構造](session-architecture-v0.2.md) 09b84868a99031af8e3f3232c56392e2b955ce7bc4b605808237764f7f3b2fc8
- [詳細](session-detail-v0.2.md) c874ae5248775a5db2282fa4f63ab101ef210b14a3aead50c447a6e04239c091
- [承認依頼](session-approval-v0.2.md) f2575273dc13779c919a24a2d9afd30790999eaf27f3948fec8e95c1d6b075fd

T03〜T10のうち、寿命・隔離・受付・予約に適用。金額は一般証明、競合と所有関係は有限探索を必要とした。合格条件は対象定理の成立、指定範囲で安全性・進行性の反例なし、正常例の存在、保護を外す対照で違反検出。追加前提に頼る結論は草案単独の合格にしない。

## 一つの論点を二つのモデルで確認

詳細57行の文書世代・モード・要求ID・位置・断片をすべて照合しても、同一世代で同じ位置・断片を再訪しIDを再発行すると、旧応答が新要求と一致し得る。モードと断片は同一に固定。Alloyでは1文書、2要求、同一キー・位置、現行トークンの発行先が新要求という例。TLCでは初回成功→同じ位置を再要求→準備中に旧応答が到着する例。これは遅着や重複通知が存在できる通信モデルでの識別不能性。実際の送信元が二度通知するとの主張ではない。

**補足案**　文書世代は旧通知と衝突させず、世代内では要求IDを再発行しない。枯渇時は折り返さず受付を止める。取消・完了済み要求の再確定を禁止。現在の所有者と一度だけ照合してから表示・精算する。別案は再利用前に旧通知が到達不能となる根拠を示すこと。WorkerだけがWASM出力を同期解放する契約は維持し、画面側に解放権を追加しない。

## 検証結果

### Lean 4.19.0 ｜ [SessionBudget.lean](../../formal/SessionBudget.lean)

7定理成立。envelope、cap、finish は propext・Classical.choice・Quot.sound、boundary は公理なし、releaseOnce・stalePreserves・collision は propext のみ。各定理で #print axioms を確認した。

- 1〜16 MiBという予約枠Iは、1バイトから16 MiBまでの入力長と1 MiBの大きい方。初回121 MiB＋3Iは124〜169 MiB。入力3枠と15 MiB返却後106、再描画時155。2面保持の2文書＋再描画は261となり不許可。上限内の初期残高なら全額加算か不変で256を維持。差替え・失敗の精算式も確認。
- 世代と要求番号の組を論理チケットにした単一スロットで、本人の解放後は空、再適用で空のまま、異なるチケットなら不変。同一キーの衝突は区別不能。二重解放のエラー通知や実ポインタの寿命までは証明していない。

### TLA+／TLC ｜ [Session.tla](../../formal/tla/Session.tla)・[設定](../../formal/tla/Session.cfg)

1所有者、最大2世代、各3要求、待機1件を有無に抽象化。最大入力の一括予約で探索した。初回は構築と指紋等の成功をBuiltに集約し、初回描画へ進む。OutputからPrepareへの遷移に同期読取と解放をまとめた。取消・置換・通常拒否・成功を分岐。切替、異常、期限到達はStopで回収待ちとし、回収完了か残額隔離に進む。旧通知は以前発行した要求から選び、照合で破棄される場合は無変化とした。

- 世代・要求を区別する条件で生成962、異なる386状態、未探索0。Isolation、Accounting、Terminationに違反なし。進行と待機開始の弱公平性を仮定。実行と待機の終了、回収待ちから終了または隔離への進行を確認。隔離からの回復、必ず残高ゼロになること、実時間30秒以内の終了は保証しない。
- 負の対照は個別に実行。Reuse（同世代でキー衝突）、NoEpoch（世代無視）、IgnoreCancel（取消後に確定）はIsolation、Early（構築中に停止して回収前に全額返却）はAccountingで停止。いずれも意図した反例でTLC終了値12。草案にこれら全ての欠陥があるという意味ではない。

### Alloy 6.2.0 ｜ [Session.als](../../formal/alloy/Session.als)

SAT4J、各シグネチャ最大4、整数4ビット、静的な関係。各セッションの専用Bookと世代の一意性、現行予約の所有者を仮定。valid・staleはSAT。SameBookは反例なし、SameRequestは反例あり、世代内一意を加えたFreshSafeは反例なし。所有者の割当そのものや別Workerの実際の分離は仮定であり、有限範囲外の証明ではない。

## 再現

リポジトリ直下、Java 21。LEAN は Lean 4.19.0 の実行ファイル、TLC と ALLOY は絶対パスのjar。TLCは tools/check_tla.py 指定の8650790（SHA-256 146093074e502bcb04763af8c32bb70d29f7ce7bc1a0f1107b139725385dcf89）、Alloyは Maven Central 配布版（6037cbeee0e8423c1c468447ed10f5fcf2f2743a2ffc39cb1c81f2905c0fdb9d）。

```bash
"$LEAN" formal/SessionBudget.lean
out=$(mktemp -d)
java -jar "$ALLOY" exec -o "$out/relations" -t text formal/alloy/Session.als
cp formal/tla/Session.{tla,cfg} "$out/"
cd "$out" || exit 1
java -XX:+UseParallelGC -Xmx384m -cp "$TLC" tlc2.TLC -workers 1 Session
for f in Reuse NoEpoch IgnoreCancel Early; do
  sed "s/None/$f/" Session.cfg >"$f.cfg"
  java -XX:+UseParallelGC -Xmx384m -cp "$TLC" tlc2.TLC -workers 1 -config "$f.cfg" Session
done
```

## 残る境界

T01・02の表示や診断等価性、T03の実構築回数、出力ポインタ、指紋照合、待機の最新位置、他Readerのコピー前拒否、実際の回収・外部複製と15 MiBの内訳は実装との照合が必要。T11〜14の画像・通信・画素・性能はこの制御モデルの対象外。S2の表示用Book分離とR1の画像対応は各設計時に別判定する。設計者による形式化であり、このモデルへの独立レビューは未実施。
