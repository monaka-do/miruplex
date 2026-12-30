# H02 限定実装検証記録（不合格・配信停止）

承認 59f57a8、0605e96。対象はGit管理外の site.sha 8点。H01と起動設定は base.sha（リポジトリ起算）、差分は changes.diff。Chromium 156.0.8078.79、390×844、DPR既定1、fonts.sha。実装・検証は target/h02-local/ 限定。検証時はリポジトリから tests/rebuild と tools/rebuild をPYTHONPATHに設定。verify.py normal negative、negative from br、negative from broken、予約不足のみ再確認、confirm.py。意図した失敗があるため終了コード非ゼロ。独立した実行ごとに別プロセス。H01/H02の実ファイルをローカルHTTPで配信、H02の異常系はサーバー側で観測用フックを付加。H01はplain成功、gzip長さなしD42、非対応ZIPはD1。

## 設計時のバッファ会計と観測限界

受信 N=2666941、移譲再利用する読込用65536、結果32の合計2732509 B。最終領域を複製せずBYOBが非対応なら停止。正常終端まで1回ずつ読み、返されたビューは同一の転送後の領域に属する。ダイジェスト時の内部コピーを仮にNとして加えると5399450 B。これらは明示的なバイナリ領域の算術。参照、ヘッダー、JSランタイム、ブラウザの先読み・gzip処理・Web Crypto・コンパイル用領域の実割当上界ではない。既存の論理予約と30秒期限を変更していない。受信とハッシュ計算終了後に初期化。失敗時はキャンセル、Worker停止、Reader精算。期限到達時は親から終了し物理回収時刻は未確認。

H*.jsonのbefore/during/post/closedはChromiumプロセス別 RSS (B) と累積CPU秒。resources.txtの正常系は経過秒、開始・観測ピーク・直後・閉じた約220ms後のRSS和(MiB)、共通PIDのCPU秒差、終了/開始PID数。約40ms間隔で共有ページの重複や瞬間ピーク見逃しあり。ブラウザ起動と事前診断は経過時間外。送出本文は非圧縮2666941 B、gzip 862180 B、実回線総量未計測。単発、内部資源の同等性や改善は未立証。

## 対照と限界

- H02 plain/plain0/gzip/gzip0 全て表示。zipは検証後D1。zero/over/wrongはD43、partial/mimeはD45、br/chainはD42。
- deflate/cutはD47。short/long/tailはD49。hashはD50、nodigestはD46、allocはD48。busyはviewer:busy。stall/cancelhashは閉じる取消、timeoutは30秒で停止、3件とも再読込成功。計測付き正常終了・拒否後の予約は閉じた後に確認。正常4条件は画面・ヘッダー観測、計測フックなし。個別のメモリ解放時刻は未確認。
- **broken 不合格**。gzip.compress(raw,mtime=0) の末尾CRC32+ISIZEを全ゼロに置換。期待は拒否・初期化ゼロ。H02-broken-failure.jsonで初期化1、表示1。confirm.pyでは独立にgzipの破損を確認し、フックなしでもconfirm.jsonとconfirm.pngの通り実表示。ヘッダー確認と実表示が別要求である点に注意。実測はこのChromiumで展開後の本文検証だけでは破損を検出できなかったことまで。
- br初回は不正な圧縮体のため事前診断で停止し未到達。正しいbr・多重符号化を用意し、本文取得時だけ異常にする条件で切り分けた。busy-failureはサーバーのモード切替で模擬予算が未適用。busy.jsonが正しい再検証。confirm初回は本文遅延だけでヘッダー待ちにならず、遅延をヘッダー送出前にも置き競合を確認。実装変更なし。
- ③は実施不可。スマホ、A23再確認、Word・Excel動作は未実施。既存の非圧縮H01を維持。3形式共通入口は web/rebuild/worker.ts:104–126。試験専用版ではWorkerの取得処理のみ共通化し、互換モードはPPTX専用。
