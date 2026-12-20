---
name: aws-diagram
description: AWS の構成図を公式アイコンと draw.io で作成・編集する。
---

# AWS 構成図

新規作図は環境の準備後に「新規作図は論理 JSON から生成する」を優先する。

## 実行経路チェックリスト

1. **PowerShell 7 (`pwsh`)** — セットアップに必要。未導入なら PowerShell 7 を導入する。スクリプトは Windows PowerShell 5.1 では実行できない。
2. **draw.io Desktop** — このスキルの実行ごとに、作図・編集・書き出しを始める前に「環境の準備」を実施する。未導入なら必ず導入し、サンプルの書き出しに成功してから先に進む。
3. **検証ランタイム** — `validate.ps1` の既定（`-Runtime auto`）は **`uv` (0.8.0+) → `python` (3.9+) → `node` (20+)** の順に探す。Node.js を使う場合は先に `npm ci --prefix ./scripts` を実行して `saxes` を導入する。
4. **生成の診断** — 配線や配置の確認には `generate.py --debug` または `node ./scripts/generate.js --debug` を使う。追加の Python コードは PowerShell の here-string から標準入力に渡せる。

## 環境の準備

このスキルのディレクトリを基準に、毎回次を実行する。未導入時は draw.io Desktop を導入し、導入済みなら既存の実行ファイルを使う。サンプルの PNG 書き出しと埋め込みデータ内の図形 ID・接続の照合が成功したことを確認する。

```powershell
pwsh -NoProfile -File ./scripts/setup.ps1 -Install
```

導入や書き出しに失敗した場合は、既存の実行ファイルの場所やエラーを確認し、下記の導入手順や `-DrawioPath` で解消して再実行する。ネットワーク・権限・GUI 環境の制約で成功を確認できない場合は、作図を止めて、失敗したコマンドとエラーを報告する。

AWS 公式アイコンの取得・登録やオンライン図形インデックスの確認が必要な場合は、セットアップに `-DownloadIcons` または `-CheckOnline` を追加する。

### draw.io Desktop の導入（install-drawio.ps1）

`setup.ps1 -Install` は内部で [scripts/install-drawio.ps1](scripts/install-drawio.ps1) を呼び出す。単体でも実行でき、Windows の `winget` や macOS の Homebrew が無い環境、および Linux では GitHub Releases（`jgraph/drawio-desktop`）から公式アセットを直接取得して SHA-256 照合のうえ導入する。

```powershell
pwsh -NoProfile -File ./scripts/install-drawio.ps1
pwsh -NoProfile -File ./scripts/install-drawio.ps1 -Portable -InstallDir "$env:LOCALAPPDATA\Programs\draw.io" -Json
```

- `-Version <ver>` — 導入するリリースバージョンを指定（省略時は最新安定版）
- `-Portable` — Windows でインストーラーを使わず ZIP / ポータブル版をユーザー領域に展開する（管理者権限や `winget` がない環境に有効）
- `-PreferDirect` — `winget` / Homebrew をスキップし GitHub Releases から直接取得する
- `-InstallDir <path>` — 配置先ディレクトリを指定（既定: Windows ポータブル版は `$env:LOCALAPPDATA\Programs\draw.io`、macOS は `/Applications`、Linux は `~/.local/bin`）。指定時はそのディレクトリ内のみ既存チェックを行う
- `-DrawioPath <path>` — 既存インストール先を明示して検出する
- `-Json` — 結果（`status` / `method` / `version` / `path` / `sourceUrl` / `sha256`）を JSON で返す

**自動導入もできない場合の手動手順**: [draw.io Desktop 公式リリース](https://github.com/jgraph/drawio-desktop/releases) から OS・アーキテクチャに合うアセット（Windows: `*-windows-installer.exe` または `*-windows.zip`、macOS: `*.dmg`、Linux: `*.AppImage`）を取得して配置し、`setup.ps1 -DrawioPath <実行ファイルパス>` で認識と書き出しを確認する。

- `-Install` は `install-drawio.ps1` を呼び出して不足する draw.io Desktop を導入する。
- `-DownloadIcons` は AWS 公式ページに掲載された公式配布先からアイコン ZIP を取得し、既定の `~/.cache/aws-diagram` に保存する。取得元 URL と SHA-256 を `icons-manifest.json` に記録し、SVG を埋め込んだ draw.io カスタムライブラリを生成・登録する。`-CacheDir PATH` で保存先を変更できる。取得済み ZIP を使って再登録するには `-RegisterIcons` を指定する。公式素材の利用条件は配布元で確認する。
- 自動登録は Windows の draw.io Desktop 32.8.8 以降に対応し、ユーザー環境変数 `DRAWIO_CONFIG_FILE` と生成した `drawio-config.json` を使用する。既存の同名設定を上書きせず、draw.io が起動中の場合も停止して案内する。登録後は既存のランチャーを再起動するか、必要に応じてサインアウト・サインインする。組織ポリシーや既存のエディター設定が優先される場合がある。ライブラリと設定ファイルは移動・削除しない。macOS / Linux の自動登録は未対応。
- `-CheckOnline` は draw.io のオンライン図形検索インデックスを確認する。図形の具体的なスタイルは drawio スキルの検索手段またはローカルのライブラリで個別に確認する。既存の Python サンプルを使用する場合の Python と NetworkX は、このセットアップの対象外。
- カスタム配置の場合は `-DrawioPath PATH` を指定する。draw.io が不足する場合や指定した処理が失敗した場合は終了コード 1 を返す。
- `-SmokeOutput PATH` を付けると、描画確認用のサンプル PNG を保存できる。
- 自動テストは PNG と埋め込みデータの基本的な整合性を確認するものであり、AWS 図形の描画、公式素材との対応、ラベルや経路の品質は保証しない。出力画像と個々の図形を納品前に目視確認する。

## 新規作図は論理 JSON から生成する

環境の準備後、対応する構成ではモデルは `architecture.json` だけを書く。座標・接続辺・途中点・XML は [generate.py](scripts/generate.py) または [generate.js](scripts/generate.js) が決める。既存図の部分修正は元の配置を維持する。

1. [2 AZ Web](examples/multi-az-web.json) または [サーバーレス](examples/serverless.json) または [CloudFront・S3・API・全体監視の SPA](examples/serverless-spa.json) を参考に要件に合うノードと接続を列挙する。例にしかないリソースを追加しない。
2. スキルのディレクトリから環境に合う方法を一つ実行する。Python がない場合は Node.js 20 以上を使う。Python 版は Python 3.9 以上の標準ライブラリのみで動作する。uv がなければ先頭の `uv run --no-project` を外す。出力には新しいファイル名を使う。

```powershell
uv run --no-project python ./scripts/generate.py ./architecture.json ./architecture.drawio
```

Node.js 版は検証器と依存パッケージを共有する。`saxes` が未導入なら初回に `npm ci --prefix ./scripts` を実行する。Python と uv は不要。入力 JSON、出力形式、既存ファイルの上書き防止は Python 版と共通。

```powershell
node ./scripts/generate.js ./architecture.json ./architecture.drawio
```

3. 下記の手順で PNG・SVG を書き出し、両方を検証する。生成用 JSON と検証用 `requirements.json` は別形式。生成用 JSON を `-Requirements` に渡さない。下側に入る線の XML 上の終点はサービスの子接続点になる。
4. 未対応の構成や配線不能の場合は要件を削らず、理由を確認して既存の基準図や下記の個別作図手順を使う。生成済みの経路は固定なので、構成変更時は JSON を編集して再生成する。

```json
{
  "nodes": [{"id":"user","type":"client"},{"id":"cdn","type":"cloudfront"},{"id":"bucket","type":"s3"}],
  "edges": [{"source":"user","target":"cdn"},{"source":"cdn","target":"bucket"}]
}
```

- `nodes` と `edges` は必須。ID は英字で始まる一意な文字列。接続の `id` は省略時に `edge-1` から入力順で付く。補助線は `"dashed":true`。主通信から順に直交配線し、曲がりや交差を減らす。自己接続は非対応で、各辺の上限は 3 本。下辺は到着専用。
- 1 リージョン・最大 1 VPC。トップレベルの `region` は既定で `ap-northeast-1`。AZ は上下に並ぶ。`"asg":true` は同一列の全 EC2 を 1 つの Auto Scaling Group で囲む。
- リージョン外は `client route53 cloudfront waf iam`、VPC 共有は `alb igw`。サブネット内の `ec2 nat rds` には `"az":"ap-northeast-1a"` のように指定する。`subnet` は `public` または `private`。既定では nat だけが public。RDS の `role` は任意で `primary` または `standby`。
- その他の対応型は `s3 cloudwatch secrets lambda api_gateway dynamodb sqs sns ecs`。既定はリージョン内の上段。サブネット内に配置する場合だけ `az` を指定する。サービスの配置可否や接続の意味はモデルが確認する。

### 配置と配線の診断

スキルのディレクトリから実行する。出力パスは省略でき、その場合は図面を書き込まず、標準出力に JSON を返す。通常どおり入力と出力を両方指定して `--debug` を付けると図面も生成する。

```powershell
python ./scripts/generate.py ./architecture.json --debug
python -m scripts.generate ./architecture.json --debug
# Node.js 版
node ./scripts/generate.js ./architecture.json --debug
```

JSON には配置矩形、ポート、配線済みの接続、区画別の障害セル、確保済みの線分が入る。配線失敗時は終了コード 2 で、失敗した接続 ID、探索の開始・目標セル、到達セル、拒否された移動と理由も取得できる。座標の単位は 1 dot（10 px）。`routing.grid` の左上座標は `routing.grid_origin` にあり、`I` はアイコンと周囲の余白、`L` はラベル、`H` はグループ見出し、`P` はポート接近区画、`+` は到達セル、`!` は障害区画以外で拒否された移動先を示す。各セルの区画が重なる場合は `routing.blocked` で確認する。PowerShell でグリッドを表示するときは次を使う。

```powershell
$diagnostic = python ./scripts/generate.py ./architecture.json --debug | ConvertFrom-Json
$diagnostic.routing.grid
```

内部関数を試す場合は同じディレクトリから通常の import を使える。PowerShell 5.1 と 7 の両方で、次の形なら一時ファイルや `Set-Content` が不要。非 ASCII のコードを渡すときにも対応するよう、パイプの文字コードを UTF-8 に指定する。

```powershell
& {
    $OutputEncoding = [Text.UTF8Encoding]::new($false)
    @'
from scripts.generate import parse
import json
from pathlib import Path

spec = json.loads(Path("architecture.json").read_text(encoding="utf-8-sig"))
nodes, edges = parse(spec)
print(len(nodes), len(edges))
'@ | python -X utf8 -
}
```

## 機械検証

編集可能な `.drawio.png` の書き出し後に、元の `.drawio` とともに次を実行する。スクリプトは uv 0.8.0 以上を優先し、利用できない場合は Python 3.9 以上、さらに Node.js 20 以上（`./scripts` で `npm ci` 済み）の順に探す。`-Runtime auto|python|node` で実行環境を指定できる。uv は必要に応じ Python を取得するため、未導入時はネットワークが必要。Python 版の検証本体に追加パッケージは不要。

```powershell
pwsh -NoProfile -File ./scripts/export.ps1 ./architecture.drawio ./architecture.drawio.png
pwsh -NoProfile -File ./scripts/export.ps1 ./architecture.drawio ./architecture.drawio.svg
pwsh -NoProfile -File ./scripts/validate.ps1 ./architecture.drawio.png -Source ./architecture.drawio
pwsh -NoProfile -File ./scripts/validate.ps1 ./architecture.drawio.png -Source ./architecture.drawio -Requirements ./requirements.json -LibraryDir ~/.cache/aws-diagram/libraries -Json
pwsh -NoProfile -File ./scripts/validate.ps1 ./architecture.drawio.png -Source ./architecture.drawio -RenderedSvg ./architecture.drawio.svg
```

`export.ps1` は図データを埋め込み、PNG は 400% で書き出す。新規の出力パスを指定する。draw.io の起動後にファイルをポーリングし、サイズと更新時刻の安定および PNG 終端または SVG の構文を確認してから出力先に移す。既定の待機時間は 60 秒で、`-TimeoutSeconds` で変更できる。実行ファイルの場所は `-DrawioPath` で指定できる。

`-Source` は PNG の埋め込み図と元 XML の全ページを比較する。`-LibraryDir` はライブラリ内の SVG と埋め込み SVG のバイト一致を確認する。draw.io 組み込み図形は同一性を判定できず `UNKNOWN` とする。`.drawio` のみを指定した場合も XML を検査できるが、画像検査は未実施となる。`-Requirements` は ID に基づく必要要素・接続の確認用で、例えば次の JSON を使う。

```json
{"nodes":[{"id":"ec2a","label":"インスタンス","parent":"subnet-a"}],"edges":[{"id":"alb-ec2","source":"alb","target":"ec2a"}]}
```

各項目は `id` が必須で、ID は全ページで一意に指定する。`requirements.json` の許容フィールドは次のとおり（`awsGroupMembers` など未定義のフィールドを含めると `Invalid nodes requirement` 等のエラーになる）。

| キー | 必須フィールド | 任意のフィールド |
| --- | --- | --- |
| `nodes` | `id` | `label`（`value` と照合）、`parent` |
| `edges` | `id` | `source`、`target` |

PNG の整合性、XML と ID、グリッド、認識したサービス図形の座標・寸法・ラベル・接続点、親矩形、接続先、線の設定を検査する。`FAIL` は不合格、`WARN` と `UNKNOWN` は要確認、`PASS` はその検査項目の成功を示す。終了コードは 0（検査可能な項目に不合格なし）、1（不合格あり）、2（入力・実行エラー）。終了コード 0 でも全要件への適合を意味しない。

よく出る `UNKNOWN` / `WARN` の扱い:

- `-LibraryDir` を指定しない場合、組み込み図形や未照合のアイコンはすべて `icon_origin` が `UNKNOWN` になる（16 サービスなら 16 件）。公式ライブラリとのバイト一致確認を行わない構成では既知の `UNKNOWN` として扱い、代わりに `mxgraph.aws4` スタイルの妥当性を目視・XML で確認する。

`-RenderedSvg` は同一図の XML 埋め込み SVG を検証し、線や矢じりがサービス・標準グループアイコンを通過したり、その辺に沿ったりする場合を不合格とする。線同士やグループ境界に沿う重なりも検出する。サービスに接続する矢じりは、描画された先端と形状から、接続先アイコンの辺に垂直に内向きかを判定する。classic・block 系以外で向きを判定できない場合は `UNKNOWN` とし、描画結果を目視確認する。SVG のラベル画像を利用できる場合は、その不透明領域からサービス名とグループ見出しの矩形を求める。線・矢じりとの重なり、ラベルと境界の余白、見出しと子図形の重なり、下側の矢じり全体がサービス名の下にあるかを検査する。XML ではラベル付きサービスの下辺への矢じりの直接接続も不合格とする。 XML の終端と途中点を結ぶ直線がアイコンを横切る、または辺に沿う場合は `terminal_icon_overlap` を警告する。draw.io の実際の経路は変わり得るため、SVG の通過・辺沿いの検査を必ず実施する。ラベル画像を解釈できない場合は未確認とする。境界を横切る接続や直交する交差は重複と区別し、曲線は標本点を使って近似する。未対応のパス、複数ページ、図との不一致は未確認またはエラーとする。グループの表示、位置・寸法と境界間隔の gdot 単位、Route 53 から CloudFront への直接接続、WAF を通信の中継先にする接続も検査する。検査後に修正し、SVG・PNG を再書き出しして再検査する。

XML では、AWS グループと直下のサービスアイコンの間に四辺とも 1 gdot 以上を求める。同じ親の下で水平または垂直に隣接するサービスアイコンの矩形間隔は、1 gdot 以上かつ 1 gdot 刻みとする。XML 検査は余白の必要性を判定しない。1 gdot を超える箇所は「配置と余白」に従って詰められるか確認する。ラベルや配線を含む見た目、異なる親の図形間や画像外周の余白は目視で判断する。従来の `-MaxWhitespace` / `--max-whitespace` は互換性のため受け付けるが、判定には影響しない。SVG では、描画された線の余分な長さが 1 gdot を超えるか、端点間マンハッタン距離の 25% と 2 dot の両方を超える場合に、遠回りの候補として警告する。始点から最初の曲がりまで、または最後の曲がりから矢じりまでの見えている直線が 1 dot 未満なら不合格とする。

400% の確認、対応しない形式のラベルと線の重なり、経路の最短性、AWS 構成の意味、認識できなかった図形や公式素材との対応は自動判定しない。`UNKNOWN` と `WARN` を含め、下記の納品前判定と目視確認を実施する。

サービスアイコンの下側に矢じりを置くときは、アイコンに紐づく透明な子接続点をラベルの下に置き、矢じりを真上に向ける。これは IGW を含む、ラベルを持つすべてのサービスに適用する。接続位置が自動で、下方のサービスから縦に重なる相手へ途中点なしで結ぶ場合も、下側に矢じりが向くものとして透明な子接続点を使う。明示した側面接続や途中点のある経路は XML だけでは到着方向を確定できないため、SVG の矢じり全体がラベルより下にあることを検証する。ラベルは所定の位置に保ち、矢じり全体と線をラベルから離す。クライアントが Route 53 の下、CloudFront が WAF の下にある図もこの規則に従う。次の補助スクリプトは、対象サービスの透明な子接続点を作成し、指定した矢印の終点を接続する。

```powershell
uv run --no-project python ./scripts/standoff.py ./architecture.drawio ./architecture-edited.drawio --edge EDGE_ID --service SERVICE_ID --offset-y 19 --fraction 0.5 --waypoint 540,780
```

uv が利用できない場合は Python 3.9 以上の `python` で同じスクリプトを実行する。Node.js 版の `standoff.py` は未提供のため、Python がない場合は既存図に対するこの補助スクリプトだけ利用できない。新規生成時は `generate.js` も下側接続点を自動作成する。既存図では次の方法を使う（基準図の `dns-anchor` / `waf-anchor` / `metrics-anchor` / `secret-anchor` を流用するか、XML を手動編集して後で描画結果を確認する）。入力は単一ページの非圧縮 XML とし、出力は別ファイルにする。`--offset-y` はアイコン下端から透明接続点上端までの図面単位であり、19 は例にすぎない。ラベルの描画位置を確認して決める。`--fraction` は辺の 1/4・1/2・3/4 を指定し、同じ辺の矢印の本数に応じた接続位置の規則に従う。途中点はエッジの親からの相対座標で `--waypoint X,Y` を必要な回数指定する。編集後は SVG を書き出して検証し、矢じりとラベルの間隔、線の重なり、実際の経路を確認する。不要な遠回りを避け、アイコンに入る直前の角丸と矢じりの間にも十分な直線区間を確保する。

### Node.js モジュール

機械検証の CLI は Node.js 20 以上にも対応しており、`validate.ps1 -Runtime node` または `node ./scripts/validate.mjs` で実行できる。Node.js と依存パッケージ（`saxes`）は `setup.ps1` の対象外のため、初回は必ず `npm ci --prefix ./scripts` を実行する。

```powershell
npm ci --prefix ./scripts
pwsh -NoProfile -File ./scripts/validate.ps1 ./architecture.drawio.png -Source ./architecture.drawio -Runtime node
node ./scripts/validate.mjs --help
node ./scripts/validate.mjs ./architecture.drawio --source ./architecture.drawio --requirements ./requirements.json --json
```

`validate.ps1` は PowerShell 形式、`validate.mjs` は GNU 形式のオプションを受け取る（混在させるとエラーになる）。

| `validate.ps1` | `validate.mjs` |
| --- | --- |
| `-Source FILE` | `--source FILE` |
| `-Requirements FILE` | `--requirements FILE` |
| `-LibraryDir DIR` | `--library-dir DIR` |
| `-RenderedSvg FILE` | `--rendered-svg FILE` |
| `-MaxWhitespace N` | `--max-whitespace N`（互換性のため受け付けるが効果なし） |
| `-Json` | `--json` |

- [scripts/validate.mjs](scripts/validate.mjs) — `validate.py` と同等のオプション・出力形式・終了コードを持つ CLI エントリポイント
- [scripts/diagram-io.mjs](scripts/diagram-io.mjs) — PNG/XML の読み書き、`canonical` 比較、`labelAlphaBounds` によるラベル PNG の不透明領域取得、`libraryHashes` による公式 SVG ライブラリのハッシュ収集
- [scripts/diagram-graph.mjs](scripts/diagram-graph.mjs) — `checkGraph`・`checkRequirements` による XML・座標・余白・接続の検証、およびスタイル・境界・経路計算ヘルパー
- [scripts/diagram-rendered.mjs](scripts/diagram-rendered.mjs) — `checkRenderedSvg` による XML 埋め込み SVG の線・矢じり・ラベル・グループ見出しの交差検証

依存定義は [scripts/package.json](scripts/package.json) と [scripts/package-lock.json](scripts/package-lock.json) を参照。

## Multi-AZ Web の基準図

既存図を手動で流用する場合、CloudFront と ALB を入口にし、2 つの AZ に EC2・NAT Gateway と RDS MySQL を配置する構成では、[編集可能な基準図](examples/multi-az-web.drawio)を複製して始める。DNS と WAF は短い縦線、ALB は 2 つの AZ の間、EC2 と DB は AZ ごとに同じ列にある。Auto Scaling の枠は EC2 の列だけを囲む。まず要件との差分を確認し、AZ・リージョンの識別子、必要なサービス、矢印の向きを合わせる。基準図の座標は固定しない。上段の S3・CloudWatch・Secrets Manager も VPC の幅に合わせて均等に散らさず、ラベルが重ならない最小間隔に詰め、配線を再検証する。

基準図の収録内容（XML を毎回読まずに差分判定するための対応表）:

- **グループ（11）**: `region` (`Region (ap-northeast-1)`), `vpc` (`VPC`), `az1` (`Availability Zone (ap-northeast-1a)`), `pub1` (`Public Subnet`), `priv1` (`Private Subnet`), `az2` (`Availability Zone (ap-northeast-1c)`), `pub2` (`Public Subnet`), `priv2` (`Private Subnet`), `db-primary` (`RDS MySQL (primary)`), `db-standby` (`RDS MySQL (standby)`), `asg` (`Auto Scaling Group`, `awsGroupMembers="ec2a,ec2c"`)
- **サービス（16）**:
  - リージョン外: `client`（クライアント）, `cloudfront`（CloudFront）, `route53`（Route 53）, `waf`（WAF）, `iam`（IAM）
  - リージョン内 VPC 外: `s3`（S3）, `cloudwatch`（CloudWatch）, `secrets`（Secrets Manager）
  - VPC 直下: `alb`（ALB）, `igw`（Internet Gateway）
  - サブネット内: `nat1` / `nat2`（NAT Gateway）, `ec2a` / `ec2c`（インスタンス）, `rdsprimary` / `rdsstandby`（RDS）
- **透明な子接続点（4）**: `dns-anchor` (`route53`), `waf-anchor` (`waf`), `metrics-anchor` (`cloudwatch`), `secret-anchor` (`secrets`)
- **接続（17）**: `dns` (`client`→`dns-anchor`, 破線), `waf-association` (`cloudfront`→`waf-anchor`, 破線), `https` (`client`→`cloudfront`), `static-origin` (`cloudfront`→`s3`), `dynamic-origin` (`cloudfront`→`alb`), `web-a` (`alb`→`ec2a`), `web-c` (`alb`→`ec2c`), `egress-a` (`ec2a`→`nat1`, 破線), `egress-c` (`ec2c`→`nat2`, 破線), `nat-route-a` (`nat1`→`igw`, 破線), `nat-route-c` (`nat2`→`igw`, 破線), `database-a` (`ec2a`→`rdsprimary`), `database-c` (`ec2c`→`rdsprimary`), `replication` (`rdsprimary`→`rdsstandby`, 破線), `monitoring` (`ec2a`→`metrics-anchor`, 破線), `secrets-access` (`ec2a`→`secret-anchor`, 破線), `instance-role` (`ec2c`→`iam`, 破線)

同じ構成を変更するときは、接続点と途中点を持つコネクタを維持する。全体の自動整列・自動配線をかけると、明示した通路や枠の余白が消える。経路が混み始めたら主通信を先に通し、補助線を追加するごとに SVG を確認する。サブネット見出しを別グループの枠が横切る、Auto Scaling 枠に DB が入る、矢じりが外れた場合は、図の配置を直して再書き出しする。

## 作図前に確定すること

1. 依頼文からサービス・役割・個数・所属境界・接続元と先を一覧にし、各項目を図形 ID またはグループ ID に対応付ける。DNS、リクエスト、管理・権限、監視、同期を区別する。基準図に含まれない構成では、以下の手順で入れ子、余白、経路を決める。
2. クライアントは AWS の外、Route 53・CloudFront・IAM はリージョンの外に置く。CloudFront 用 WAF は CloudFront に関連付ける。クライアントの DNS 問い合わせと CloudFront への HTTPS 接続を分け、静的・動的オリジンへの矢印は CloudFront から出す。Route 53 や WAF を中継サーバーとして直列に並べない。
3. S3、CloudWatch、Secrets Manager のリージョンサービス本体はリージョン内かつ VPC 外に置く。VPC エンドポイントを描く場合は本体と区別する。EC2 の IAM ロール、ログ送信、シークレット取得などは実際の利用主体と対象を結ぶ。管理上の関連は黒破線、通信は黒実線などで区別し、全サービス間を機械的に結ばない。
4. インターネット向け ALB は単一の論理 ALB と各 AZ のパブリックサブネットとの対応を示す。Auto Scaling グループは対象のインスタンス全体を囲み、NAT や DB を含めない。複数 AZ をまたぐ境界は透過させ、インスタンスの親は所属サブネットとする。枠の `mxCell` に `awsGroupMembers="ec2a,ec2c"` のようにメンバー ID を列挙し、検証で所属サブネットとは別に枠内の余白を計測できるようにする。単一 AZ でインスタンスを直接内包する場合、検証は子アイコンを使える。RDS が MySQL の場合は DB グループ名に MySQL と役割を示す。

## 配置と余白

1. 主通信の流れに沿って入口・処理・DB を並べ、対応する AZ の列を揃える。各 AZ へ分岐する ALB は分岐先に近い共通の位置に置く。監視や権限の補助線は主通信とは別の通路を使い、分岐の多い側に先に配線スペースを取る。
2. draw.io の小グリッドを 1 dot、4 dot を 1 gdot とする。サービスアイコンは 1 gdot 四方とし、アイコンとグループの絶対位置およびグループの寸法を 1 gdot の格子に揃える。隣接アイコン、入れ子または隣接するグループ境界、グループとその直下のアイコンの間は、上下左右とも **原則 1 gdot** とする。見出し・ラベル・矢じり・配線が収まらない場合だけ、必要な側を 1 gdot ずつ広げる。グループは点線または実線の境界、もしくは領域を区別できる背景色で表示する。Private Subnet の見出しは左上のアイコンのすぐ右に左揃えで置く。標準の AWS グループ図形では `align=left;verticalAlign=top;spacingLeft=30;` を基本とし、枠の右側に見出しを寄せない。
3. 各グループを内側から寸法決めする。同じ種類のグループは各 AZ で必要な最小幅・最小高さを求め、それぞれの最大値に幅と高さを揃える。Public Subnet と Private Subnet は同じサブネットとして扱い、全 AZ で最も高い内容に必要な最小高さに統一する。各 AZ 内で上辺・下辺を揃え、幅は Public 同士、Private 同士で揃える。最も高い内容の下に原則 1 gdot を取り、余裕のある側はアイコンを同じ行に揃える。AZ 同士、RDS の primary と standby 同士もそれぞれ幅と高さを揃える。AZ の下辺は最も低いサブネットの下辺から 1 gdot 下に置く。上側に見出しアイコンとテキストの全行分の高さを取り、その下に少なくとも 1 dot 空けて内容を始める。Auto Scaling Group や RDS の役割名が折り返す場合は、見出しの幅を広げるか行数分の高さを確保する。サービス名は幅と高さを含め、境界から 1 dot 以上内側に収める。枠は内容・見出し・余白・配線を含む寸法を格子単位で切り上げる。AZ をまたぐ Auto Scaling の枠も、すべてのメンバーのアイコンから四辺で 1 gdot 以上、サービス名から四辺で 1 dot 以上の余白を取る。最上段のアイコンは見出しの全行と見出しアイコンの下に置く。最下段のアイコンに枠の下辺を合わせず、その下のサービス名まで含めて高さを決める。
4. 線が別アイコンの中心を通る場合は、行・列の間に通路を確保する。例えば ALB や Internet Gateway から複数 AZ に伸びる線は、NAT の列を貫く高さを避ける。ポートの前後や分岐に必要な幅を取ってから枠を確定する。
5. 出力前に、1 gdot を超える余白を内側の枠から順に 1 gdot ずつ縮めてみる。文字や線の干渉、所属境界の逸脱、AZ 間の列ずれが起きる直前で止める。余った空間を均等配分せず、親枠も縮める。

## 配線

1. 主通信を先に、管理・監視・同期を後に引く。実際の依存元・依存先を `source` / `target` でつなぎ、応答向きの線は要件にある場合に加える。相手に面する辺の間で直線、次に L 字を試す。クライアントの真上に Route 53、CloudFront の真上に WAF を置ける場合は、同じ列に揃え、送信元上辺の中央から対象ラベル下の子接続点まで上向きの直線で結ぶ。横に回って側面に入る経路が出力されたら、ポートまたは配置を直してから納品する。
2. 線と矢じりはアイコン・サービス名・グループ見出しを通過せず、アイコンの辺にも沿わせない。線の太さ、角丸、矢じりを含めて、接続箇所を除き文字やアイコンから少なくとも 1 dot の視覚的な間隔を見込む。無関係なサブネット・AZ 内部も障害物にする。両端は接続面に垂直な直線で出入りし、各矢じりは接続先アイコンの内側を必ず向く。最初と最後の曲がりは端点から 2 dot を目安に離し、角丸や矢じりの描画後も少なくとも 1 dot の直線を残す。ALB 上辺への接続などで直線が取れない場合は、通路を上にずらすか、流れに合う別の辺へ接続する。枠を横切ることは許し、枠に沿った重なりや線同士の区間共有は避ける。
3. 直線や L 字が塞がるときは、ポートの組ごとに通路を比較する。格子探索を使う場合は、例えば 1 dot 進むたびに 1、曲がりに 4、既存線との直交交差に 12 を加え、直前の進行方向も探索状態に含める。遠回りだけが残る場合は、接続先や所属を保ったままアイコンの位置やグループ間の通路を調整し、再探索する。
4. draw.io の線種を「直角」にし、角を丸める（`edgeStyle=orthogonalEdgeStyle;rounded=1;`）。`noEdgeStyle=1` は直交線種を無効にするため指定しない。避けられない直交交差はジャンプ表示にする。自動経路に遠回りや重なりがある場合は、接続点を `exitX`・`exitY` と `entryX`・`entryY` で指定し、必要な折れ点だけを `mxGeometry` 内の `<Array as="points">` に入れる。途中点はエッジの親からの相対座標に変換する。計算した経路を XML に反映し、描画後の始点・折れ点・矢じりを確認する。

## 図形スタイルと書き出し

- タイトルと副題は表示しない。AWS のサービスアイコンと、リージョン・VPC・サブネットなどのグループ境界には [AWS 公式のアーキテクチャ素材](https://aws.amazon.com/architecture/icons/) を使う。最新版の公式パッケージか、公式素材に対応すると確認できる draw.io の AWS グループ図形・ライブラリを用いる。グループも単なる汎用矩形で代用しない。図形の識別子やスタイルは実際のライブラリで確認する。
- 同じアイコンの同じ辺に接続する矢印は、1 本なら辺の中央（3 番目）、2 本なら 2・4 番目、3 本なら 2・3・4 番目を使う。各辺は独立して数え、複数の辺への接続を認める。ラベル下の透明な子接続点も、接続先アイコンの下辺の接続として数える。
- サービスアイコンの左上座標を 1 gdot の格子に揃える。アイコンの下にはサービス名のみを標準の 12px で記載し、Amazon・AWS は省略する。EC2 の表記は「インスタンス」、Amazon RDS は「RDS」、Network Load Balancer は「NLB」とする。他の分かりやすい略称も使える。説明・番号・装飾的な文字を付けない。リージョン、VPC、サブネット等を区別するためのグループ名は境界に表示する。すべてのラベルが所属するグループ内に収まるようにする。
- Internet Gateway は VPC の内側に配置する。
- AZ の数は構成要件に応じて決め、1 つに限定しない。特別な理由がない限り、各 AZ にはパブリックサブネットとプライベートサブネットを各 1 つ配置する。同種のグループは同じ行または列に整列し、空のグループは削除する。サブネットとその内側のセキュリティグループの境界には 1 gdot の余白を確保する。Internet Gateway のラベルも他のグループと 1 gdot 以上離す。必要な AWS サービスの配置要件を満たすための例外は維持する。
- リージョンと AZ のラベルには識別子を含める（例: `Region (ap-northeast-1)`、`Availability Zone (ap-northeast-1a)`）。識別子が未指定なら適切な例を採用する。
- 矢印の線と矢じりは黒にする。各サービスアイコンの上下左右それぞれの辺に、両端と 1/4・1/2・3/4 の位置の計 5 箇所の接続点を設ける。四隅は隣り合う辺で共有するため、接続点は計 16 個。draw.io XML では `points=[[0,0,0],[0.25,0,0],[0.5,0,0],[0.75,0,0],[1,0,0],[1,0.25,0],[1,0.5,0],[1,0.75,0],[1,1,0],[0.75,1,0],[0.5,1,0],[0.25,1,0],[0,1,0],[0,0.75,0],[0,0.5,0],[0,0.25,0]];outlineConnect=0;` と指定できる。矢じりは接続する辺に垂直にアイコンの内側を向け、矢印が 1 本の場合は辺の中点を使う。経路は可能な限り gdot の格子線または gdot の中心線に揃える。途中点を指定する場合も角丸の直交コネクタを使う。
- draw.io の編集可能な図を埋め込んだ `.drawio.png` を 400%（CLI の `--scale 4`）で書き出す。図の保存前にグリッド、ラベル、矢印の向き、埋め込みと画像を確認する。書き出しに失敗した場合は、導入済みの実行ファイルで障害を解消し、再書き出しする。
- draw.io の利用方法は利用可能な drawio スキルに従う。公式アイコンの所在を検証し、見つからないアイコン名を推測しない。
- オンラインのアイコン検索に失敗した場合は、ローカルの公式素材や draw.io ライブラリで対象の図形を確認する。外部サービスへの読み込みは適用される権限と承認に従う。

## 納品前の判定

以下を順に確認し、不合格なら該当工程からやり直す。XML の構文と ID の一意性だけでは合格にしない。

1. **要件と所属** — 作図前の一覧と生成後の XML を照合する。親の相対座標を累積し、アイコンとラベルの実際の矩形が意図した境界内にあり、無関係な境界に入っていないことを確認する。全図形の親がレイヤーになっている場合は入れ子を修正する。アイコンの幅・高さと左上座標を `4 × gridSize` で検査する。配線や長いラベルで間隔を広げる場合は必要な箇所に限り、格子単位で広げる。
2. **図形** — インストール済みライブラリまたは公式配布元で、各図形の完全なスタイルを照合する。`mxgraph.aws4` の文字列一致では存在を確認できない。特に IAM のような背景色だけのタイル、グループ左上の空の色枠、汎用 ELB に ALB とだけ記した代用を見逃さない。背景と内部の記号を別々に確認する。
3. **配線** — SVG 検証のエラーを修正する。遠回りの警告は、近いポートや少ない曲がりで引ける経路と比較し、短くできる場合は引き直す。接続する辺を選び直し、見出し横の通路や接続先の位置も調整して、不要な折り返しをなくす。変更後は SVG で遠回りと端点の直線長を再検査する。残る場合は避ける必要がある障害物を特定する。書き出した線を端点から一本ずつ追い、最初と最後の区間、意図しない折り返し、アイコンの辺に沿う区間、矢じりの向き、ラベル下の間隔を確認する。経路を修正したら再書き出しして検査する。
4. **画像** — 原則として白背景で出力する。透明な PNG は白背景に重ねて確認する。全体で余白と境界を確認し、拡大して矢印を一本ずつ始点から終点まで追う。ALB から EC2 の線が NAT を貫通する、IAM の線が RDS を横切る、矢じりがサービス名に重なる場合は不合格。PNG 内の図データを復元し、図形と接続が元の XML と一致することも確認する。
5. **完了条件** — draw.io Desktop で PNG と SVG を書き出し、機械検証と目視確認を終えてから納品する。障害を解消できない場合は、失敗した工程と未確認の項目を報告する。

## RDS Multi-AZ

- AZ を上下に並べ、DB を同じ列に置く。DB の役割を見分けられるよう、各グループ名に primary / standby を明記する。両 AZ のアプリケーションから primary への接続と、primary から standby への同期を別々に追跡できることを確認する。

- 単一スタンバイの Multi-AZ DB インスタンスは、別 AZ のプライマリとスタンバイをそれぞれのサブネット内に配置し、双方のアイコン下の表記は `RDS` とする。役割の区別が必要ならグループ名に `primary` / `standby` を付ける。異なるロールの AZ 間でも、対応する RDS を同じ列に揃える。
- 通常時のアプリケーション接続はプライマリへ向け、待機系への直接の読み書きとして描かない。プライマリとスタンバイの関係を線で示し、同期レプリケーションを矢印で表す場合はプライマリからスタンバイへ向ける。両方向矢印で相互関係やフェイルオーバーを示す場合は、逆方向への通常時のレプリケーションや読み書きを意味しないようにする。Multi-AZ DB クラスタやリードレプリカは別の構成として扱う。
- RDS 間の接続は、アイコン自体または対象に紐づくラベル下の透明接続点に接続する。縦一列に置いた場合もサービス名やグループ名を通さない。必要ならアイコンの側面の接続点と角丸の直交コネクタを使い、グループとネットワークの空き領域を通す。画像を拡大して矢先とラベルの重なりを確認する。
