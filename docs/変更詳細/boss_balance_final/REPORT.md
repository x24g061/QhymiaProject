# Qhymia ボスバランス正式実装 Ver.3.3 Final

2026-11-25（JST）。開発者が確定した依頼本文のCSVを原本として、探索の正式ボス12体を更新するデータマイグレーションを作成した。作業ブランチは `feature/boss-balance-final`。開始HEADと確認したGitHub `main` は `c4718b1`。

Ver.3.3 Finalは開発者判断による採用で、勝率は未測定。Stage 6-Hは開発者判断で中止した。今回の戦闘は既存ゲーム経路の正常性確認に限った。 [正式CSV](boss_final_v33.csv) · [正式JSON](boss_final_v33.json)

2026-11-30（JST）のmain統合で、ボス用マイグレーションを `0019` に改番した。以下の実行手順は改番後のもの。2026-11-25の測定・テスト結果は当時の記録として掲載する。 [統合検証報告](INTEGRATION_REPORT.md)

## 採用した能力値

HP、MP、STはそれぞれ最大値。戦闘開始時の現在値は既存の初期化処理で最大値にセットされる。

|階|ボス|属性|HP|MP|STR|INT|DEX|AGI|VIT|LUK|ST|
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|1|キングスライム|water|150|10|26|8|18|21|12|6|100|
|2|グレートウルフ|neutral|700|0|52|8|75|105|25|21|130|
|3|グランドゴーレム|rock|1060|0|90|15|30|25|115|13|160|
|4|ケイブドラゴン|dark|2600|150|155|99|82|75|118|65|180|
|5|イフリート|fire|3900|220|325|135|125|120|125|90|200|
|6|リヴァイアサン|water|6600|2400|578|900|320|365|480|260|240|
|7|アルラウネ|grass|29000|7000|580|1600|630|500|1300|470|270|
|8|タイタン|rock|75000|4600|2025|1500|1267|700|3270|380|310|
|9|イグニス|fire|72000|15000|2650|1600|1950|2200|1650|1280|320|
|10|アビスデーモン|dark|114514|28000|4100|4100|2510|2350|2754|1750|340|
|11|セレスティア|light|160000|41000|3200|6000|2950|2400|2800|2300|370|
|12|アポカリプス|neutral|196666|66666|6666|6666|6666|3666|4666|3666|666|

## 採用したスキル構成

1〜6階は通常攻撃のみ。7〜12階は下表の順に既存の `Skill` を参照する。アクティブは各99回。12階の `principle_of_freedom` は既存のパッシブ処理で残回数の管理対象から外れる。

|階|スキル1|スキル2|スキル3|スキル4|スキル5|
|---|---|---|---|---|---|
|7|`poison_arrow`|`stella`|`sleep_arrow`|`healing_shield`|—|
|8|`steel_body`|`true_fist`|`counter_stance`|`shock_wave`|`solid_stance`|
|9|`fighting_spirit`|`rapid_barrage`|`flare_blade`|`hunter_eye`|`fire`|
|10|`megido`|`stealth`|`shadow_step`|`strike_core`|`one_hit_kill`|
|11|`judgement`|`stella`|`healing_shield`|`anti_jail`|—|
|12|`flare_blade`|`megido`|`steel_body`|`rapid_shot`|`principle_of_freedom`|

## 旧正式値との差分

`0017_boss_balance_v1` のカタログを基準とした。11体で能力値53項目、7〜11階の5体でスキル構成または順序が変わる。7階の `frost_armor` と11階の `purification` は枠から外れる。旧値・新値・増減・各スキル枠の全180行をCSVに収録した。 [旧新比較CSV](parameter_changes.csv)

|階|HP|MP|STR|INT|DEX|AGI|VIT|LUK|ST|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|1|+86|—|+15|—|+6|+9|+5|—|—|
|2|+344|—|+23|—|+20|+37|+15|—|—|
|3|—|—|—|—|—|+8|—|—|—|
|4|+600|—|+20|+14|—|+10|+8|—|—|
|5|+300|—|+85|-10|-5|+32|-45|—|—|
|6|-3000|—|+228|—|-100|+220|—|—|—|
|7|—|—|—|—|—|—|—|—|—|
|8|+25000|—|+1075|+1030|+667|+520|+170|—|—|
|9|+4223|—|+50|-200|+100|+50|—|—|—|
|10|—|—|+200|—|+110|+550|+554|—|—|
|11|+24328|—|—|+600|—|+450|—|—|—|
|12|+39742|+10666|+1066|+1066|+2516|+266|+166|+216|+266|

## 実装と初期データ経路

- `battle.0019_boss_balance_final_v33` は `battle.0018_update_skill_descriptions` の直後に実行する。歴史モデルを `apps.get_model` で取得し、マイグレーションと同じDB接続を使う。対象階ごとに `is_boss=True` の全行をロックして1体であることと正式名を照合する。ボスの欠落、別名による重複、正式名の不一致、指定スキルの欠落は更新前にエラーとなる。
- トランザクション内で `Enemy` 既存行の9能力、属性、`skill_codes` を一括更新する。ID、階層、レベル、経験値、`balance_before_v1`、通常敵36体、対象階外の敵を保持する。`Enemy` に直接外部キーを張るモデルは現行コードに見当たらず、関連する階層進行、ドロップ候補、プレイヤーの登録・継承スキルは移行前後で照合した。
- 新規DBでは初期データと旧正式値の `0017`、説明文更新の `0018`、ボス更新の `0019` の順に実行される。`0002` が登録し、`0018` で説明文を更新したスキルを使う。`0018` 適用済みの既存DBではDjangoが未適用の `0019` を実行する。
- `apps/battle/views.py` の探索POSTは対象階の `Enemy` をDBから取得する。`EnemyCombatant` がHP・MP・STを初期化し、`EnemySkillActor` が `skill_codes` の順にマスターを解決する。ゲーム実行時に使う構成はこのDB列で管理する。
- `c4718b1` の管理者モードはプレイヤー編集が対象で、敵マスターの編集経路は見当たらない。`apps/battle/admin.py` にも `Enemy` の登録はない。敵用の別途seed、fixture、マスター再生成ジョブ、WSGI/ASGI・アプリ起動時の敵書き戻しは現行コードにない。シミュレーション用コマンドは正式探索の初期化経路に含まれない。

正式データの差分は12体の探索ボスに限定される。通常敵、プレイヤー・成長・回帰、Skillマスター35件、闘技場、探索の出現・クールダウン、ドロップ・EXP、UIは差分対象外。戦闘計算と1ループにつき各参加者最大1行動の実装を保持した。

## 変更ファイル

- `apps/battle/migrations/0019_boss_balance_final_v33.py`。正式値のデータ移行と逆移行。
- `apps/battle/test_boss_balance_final_v33.py`。DB・スキル・探索の専用テスト10件。
- `apps/battle/test_boss_balance.py`。旧版の移行テストを明示的な0017実行に変更し、戦闘テストの旧スロット前提を正式構成に合わせた。
- `apps/battle/test_balance_stage5b.py`。候補評価の前後で実DB値が一致することを確認する。
- `AGENTS.md`。2026-11-25の確定仕様と検証結果を追記。
- 本ディレクトリの6ファイル。`REPORT.md`、`boss_final_v33.csv`、`boss_final_v33.json`、`parameter_changes.csv`、`validation.json`、`full_tests.log`。

## 2026-11-25の検証結果

添付CSVとマイグレーション定義、正式CSV・JSON、新規テストDBの内容を照合した。12階分の階層・名称・属性、能力値108項目、スキル構成12件と順序付き28枠が一致した。 [項目別確認結果](validation.json)

|検証|結果|
|---|---|
|`manage.py check`|指摘0件|
|`manage.py makemigrations --check --dry-run`|差分なし|
|Ver.3.3 Final専用テストと関連テスト|専用10件を含む42件成功（1.898秒）|
|`manage.py test apps.battle --noinput`|323件すべて成功（50.375秒）|
|`manage.py test --noinput`|581件中579成功、既存2件失敗（83.664秒）|
|変更前 `c4718b1` の全体テスト|571件中569成功、同じ2件失敗（81.058秒）|
|変更前の成長移行テスト＋探索並行テスト|4件中、同じ2件の失敗を再現（4.863秒）|
|`git diff --check` と新規ファイルの空白検査|指摘0件|

専用テストでは、既存DBからの更新・逆移行・再適用、対象エラー時の中断、全12体のエンジン初期化、2階と7階の探索POSTによる戦闘完了を確認した。正式Skill35件、通常敵36体、関連データの全フィールドを更新前後で比較した。テストは一時 PostgreSQL 16.15 の専用DBで行った。通常DBへの適用・XAMPPへの反映・コミット・push・mainマージは未実施。

全体テストで失敗したのは `test_exploration_and_arena_share_cooldown` と `test_same_account_cannot_explore_twice`。既存の `GrowthMigrationTests` が一時的に `accounts.0022` に戻したあと、検証対象の `0023` までを復元するため、`0024` が追加した `accounts_usersettings.background_image` がテストDBに存在しない。後続の探索テストで `battle.html` が背景画像設定を参照した時点でSQLエラーとなり、探索トランザクションのクールタイム更新がロールバックされた。変更前のアーカイブでも同じ失敗を再現した。 [全体テストと変更前の比較ログ](full_tests.log)

開始時の追跡・未追跡614ファイルのうち、既存テスト2ファイルと `AGENTS.md` に差分がある。他の611ファイルのSHA-256は開始時と一致し、削除は0件。HEADは `c4718b1` で、`git status --short --branch` は `origin/feature/boss-balance-final` に対して `ahead 24`。今回の差分は作業ツリーにある。

## ロールバック

`0018_update_skill_descriptions` をターゲットにすると、ボス用の `0019` だけが逆適用され、最新版のスキル説明文が残る。逆移行は `0017` で定義された旧正式カタログの能力値、属性、スキル構成を同じ行へ戻す。**適用前に個別編集されたこれらの項目を戻すには、通常DB適用前に取得したバックアップが必要。** `balance_before_v1` は0017自体の逆移行用として保持される。

```bash
venv/bin/python manage.py migrate battle 0018_update_skill_descriptions
```

次のコマンドでVer.3.3 Finalを再適用できる。両方向と再適用を専用テストDBで検証した。通常DBではどちらのコマンドも未実行。

```bash
venv/bin/python manage.py migrate battle 0019_boss_balance_final_v33
```

## Stage 6の検証経緯

検証コミット `1ea9f4a` はローカルの `feature/boss-balance-stage6g` に保存済み。報告書は同コミット内の `docs/変更詳細/` にあり、正式実装ブランチに検証スクリプトや大容量戦闘ログを追加していない。

|段階|検証内容|保存済み報告書|
|---|---|---|
|6-A|成長Ver.2導入前後の全12階を1,680戦で比較|`BOSS_BALANCE_STAGE6A.md`|
|6-B|7・8・12階の単一能力候補を新目標で比較|`BOSS_BALANCE_STAGE6B.md`|
|6-C|8階タイタンのHP・AGIを組み合わせ、攻撃機会と職業差を確認|`balance_stage6c/REPORT.md`|
|6-D|タイタンのスキル順・構成を比較|`balance_stage6d/REPORT.md`|
|6-E|旧正式値とVer.3を各1,680戦で対照比較|`balance_stage6e/REPORT.md`|
|6-F|同じ育成条件とseedでVer.3.1を1,680戦追加|`balance_stage6f/REPORT.md`|
|6-G|Ver.3.2を1,680戦追加し、保存済み3群と比較|`balance_stage6g/REPORT.md`|
|6-H|開発者判断で中止|実行なし|

`QHYMIA_CONTEXT.md` への追記候補は、2026-11-25にVer.3.3 Finalを開発者判断で確定し、2026-11-30のmain統合で正式移行を `battle.0019_boss_balance_final_v33` に改番したこと。通常DB未適用、勝率未測定、Stage 6-H中止を併記する。
