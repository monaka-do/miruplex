# 新エンジンの非公開プレビュー更新

[計画書](https://miruplex-private.kikd.dev/ooxml/next/#word)と[検証レポート](https://miruplex-private.kikd.dev/ooxml/next/#report)を追加。[Wordの修正記録](../wordflow/README.md)と同じWASMとview.jsを使用。自動改ページと実資料12件の確認は保留。ファイル選択で2ページ目以降も確認可能。表示を中止した場合でも従来版には自動転送しない。

- [配信結果](deployment.txt)。バージョン d5ea220d-7807-40a5-acd3-c5d6de9b382a。前版は 8a243728-dc21-49e7-a5da-4720a8104d20。復元は前版のWorkerと資産を一組で扱う。[変更前](old.json)と[変更後](new.json)で差は /ooxml/next/ 配下の5ファイル。従来版、パスワード、認証Workerは維持。既存のBasic認証を使用し、workers.devとプレビューURLは無効。パスワードを知る人はアクセス可能。
- 配信前後で未認証48件、誤パスワード5件の401・空の本文を確認。認証後の43資産とキャッシュ・検索除外、MIME、[ヘッダー](../../tests/fixtures/wordflow-private/headers.json)を確認。Cloudflareの解析タグはCSPで遮断され、外部応答なし。
- [組立と操作検査](../../demo/private/next/)に使用した[ソース](sources.sha256)と[3形式の基準](formats.json)。従来の12例に合成Word 2件を追加し、個人の添付資料は含めていない。Chromium 156.0.8078.79、390・1100px幅、高さ910px、[ローカル](local.json)と[配信先](live.json)の各16画面の指紋が一致。サンプル2文書の全ページと手動選択した報告書の本文・行位置・横倍率、切替、復帰、クリアなどを確認。[PC](live-1100-plan.png)・[スマホ](live-390-report.png)。
