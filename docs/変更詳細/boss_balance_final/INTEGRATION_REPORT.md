# ボスバランス Ver.3.3 Final・main統合検証

2026-11-30（JST）、`feature/boss-balance-final` の `3c18be8` と `main` の `c732aaa` を統合する作業ツリーで検証した。開始時の `MERGE_HEAD` は `c732aaa`、Gitの未解決ファイルは0件。GitHubのブランチ先端92件を取得し、全件の履歴を照合して `3c18be8` を含むリモートブランチがないことを確認した。

## マイグレーション競合の解消

`battle` にあった2つの `0018` が独立した終端になっていた。ボス用だけを `0019` へ改番し、依存関係を次の順にした。Djangoのマイグレーション検査で `battle` の終端は `0019` の1件になった。

```text
battle.0017_boss_balance_v1
  → battle.0018_update_skill_descriptions
  → battle.0019_boss_balance_final_v33
```

通常DBの `MigrationRecorder` を、読み取り専用が有効であることを確認した接続で検証前後に照合した。両回とも `0018_update_skill_descriptions` が適用済みで、旧ボス用 `0018` と改番後の `0019` は未適用。通常DBへの書き込み、マイグレーション適用、削除、初期化は行っていない。

## 正式値とmainの機能

|確認対象|結果|
|---|---|
|正式実装コミット `3c18be8`|改番後の移行ファイルは依存行以外が一致|
|正式CSV・正式JSON・移行後DB|ボス12体、名称・階層12組、能力値108項目、属性12件、スキル構成と順序付き28枠が一致|
|スキル使用回数|アクティブ27枠は各99回。パッシブ1枠は回数管理なし|
|敵およびドロップ|ボスID12件、EXPなどの指定外項目、通常敵36体の全項目、階層ドロップ400行を保持|
|スキルマスター|35種の全項目を保持。説明文35件はmainの `0018` の定義と一致|
|既存関連データ|専用テストで階層進行、キャラクター、登録・継承スキルを移行前後で全項目比較。12階以外の確認用ボスと対象異常時の更新中断も検証|
|mainの機能|実績・称号、ビギナーバフ、認証付き背景画像配信、探索・闘技場を含む全体テストが成功|

正式CSV・JSON、旧新パラメータ比較CSV、2026-11-25のテストログは `3c18be8` のファイルとバイト単位で一致した。Stage 6-Hと追加の勝率測定は実施していない。 [正式CSV](boss_final_v33.csv) · [正式JSON](boss_final_v33.json) · [2026-11-25の正式実装報告](REPORT.md)

## テスト結果

通常DBと分離した一時 PostgreSQL 16.15 を使用した。テスト実行ごとに専用DBを分け、削除を避けるため `--keepdb` を付けた。表のテスト時間はDjangoが出力した時間。

|コマンド|結果|時間|
|---|---|---:|
|`manage.py check`|指摘0件|0.612秒|
|`manage.py makemigrations --check --dry-run`|モデルと移行定義の差分なし|0.707秒|
|`manage.py migrate --plan`|適用前はボス用 `0019` のみ。再適用後は予定なし|適用前0.632秒、再適用後0.652秒|
|`manage.py test apps.battle.test_boss_balance_final_v33 --noinput --keepdb`|10/10件成功|0.849秒|
|`manage.py test apps.battle --noinput --keepdb`|333/333件成功|58.210秒|
|`manage.py test --noinput --keepdb`|668/668件成功|107.567秒|
|`git diff --check`|指摘0件|—|
|`git diff --cached --check`|開始時からステージ済みのmain由来の空白指摘4件|—|
|`git diff --cached main --check`|指摘0件|—|

隔離DBで `0018_update_skill_descriptions` 適用済みの状態から、`0019` の順方向、`0018` を残す逆方向、`0019` の再適用を実行した。逆方向では旧正式ボス値に戻り、スキル説明文35件を含むスキルマスター全体が一致した。再適用後の移行計画は空で、全14終端の適用を確認した。専用・戦闘関連・全体の各テストDBも、実行後の全アプリの適用履歴が最新状態と一致した。

## 変更ファイルと最終Git状態

|今回の変更|内容|
|---|---|
|`apps/battle/migrations/0019_boss_balance_final_v33.py`|旧ボス用 `0018` を改番し、依存先をスキル説明文の `0018` に変更|
|`apps/battle/test_boss_balance_final_v33.py`|対象名と復元先を更新。説明文35件と各段階の適用履歴を検証|
|`docs/変更詳細/boss_balance_final/REPORT.md`|現行の適用・復元手順を更新し、過去のテスト結果に日付を表示|
|`docs/変更詳細/boss_balance_final/validation.json`|現行名と依存先を更新し、2026-11-25に検証した名前を履歴として記録|
|`docs/変更詳細/boss_balance_final/INTEGRATION_REPORT.md`|本報告|
|`AGENTS.md`|統合経緯と復元先を追記。開始時と同じ未追跡状態を維持|

`HEAD=3c18be8`、`MERGE_HEAD=c732aaa`。Gitの未解決ファイル0件で、統合分はステージ済み。既存の未追跡ファイルとバックアップは保持した。mainに対する追跡差分は11ファイルで、ボス用移行1、関連テスト3、正式実装資料7。mainから取り込んだ実装と `0018_update_skill_descriptions.py` は `c732aaa` と一致する。

`git diff --cached --check` の4件は、マージ開始時のステージにも存在した。`static/css/debug-settings.css` 459行と `static/css/style.css` 823行の末尾空行、`templates/inventory.html` 434行・507行の行末空白。ボス統合に関する未解決事項は0件。マージコミットと通常DBへの適用は開発者承認待ち。

## 承認後の正式適用

1. 承認後にレビュー対象のコードを確定し、適用対象DBのバックアップを取得する。
2. 適用対象DBの `battle` で `0018_update_skill_descriptions` が適用済みであることを確認する。ターゲット指定の `--plan` にボス用 `0019` だけが出ることを確認してから適用する。
3. 適用後、`showmigrations` で両方の適用状態を確認し、正式CSVとボス12体の能力値・属性・スキル順を照合する。

```bash
venv/bin/python manage.py showmigrations battle
venv/bin/python manage.py migrate battle 0019_boss_balance_final_v33 --plan
venv/bin/python manage.py migrate battle 0019_boss_balance_final_v33
venv/bin/python manage.py showmigrations battle
```

## 承認後の復元

適用したDBで逆方向の計画にボス用 `0019` だけが出ることを確認する。逆移行で `0017` が定義する旧正式ボス値へ戻り、`0018_update_skill_descriptions` と35種の最新版説明文は保持される。適用直前にボスの能力・属性・スキルを個別編集していた場合、その値を完全に復元するには適用前のDBバックアップが必要。

```bash
venv/bin/python manage.py migrate battle 0018_update_skill_descriptions --plan
venv/bin/python manage.py migrate battle 0018_update_skill_descriptions
venv/bin/python manage.py showmigrations battle
```
