---
name: aws-diagram
description: AWS の構成図を公式アイコンと draw.io で作成・編集する。
---

# AWS 構成図

## 実行経路チェックリスト

作業開始前に、このスキルのディレクトリを基準に利用可能なツールを確認する。

1. **PowerShell 7 (`pwsh`)** — `./scripts/*.ps1` は `#Requires -Version 7.0` のため、Windows PowerShell 5.1 (`powershell.exe`) では実行できない。`pwsh` が無い環境では、`validate.ps1` の代わりに Node.js で `node ./scripts/validate.mjs` を直接実行する（`setup.ps1` と `install-drawio.ps1` には `pwsh` 7 以上が必要）。
2. **検証ランタイム** — `validate.ps1` の既定（`-Runtime auto`）は **`uv` (0.8.0+) → `python` (3.9+) → `node` (20+)** の順に探す。
   - **Python (`uv` / `python`) が無い場合**: 先に `npm ci --prefix ./scripts` を実行して `saxes` を導入する。これを省略すると `ERR_MODULE_NOT_FOUND: saxes` で失敗する。導入後は `validate.ps1 -Runtime node` または `node ./scripts/validate.mjs` を実行する。
3. **draw.io Desktop** — 未導入の場合は `pwsh -NoProfile -File ./scripts/install-drawio.ps1` で機械的に導入できる。ネットワークや権限の制約で導入できない場合は、後述の「draw.io 不在時の報告テンプレート」を使って XML 暫定納品として報告する。
4. **一時ファイル** — `inspect.mjs` のような確認用スクリプトや一時コピーはリポジトリ外（Windows: `$env:TEMP`、macOS/Linux: `${TMPDIR:-/tmp}`）に作成し、作業後に削除する。

```powershell
# Python が無く Node.js 20+ のみある場合の最短手順
npm ci --prefix ./scripts
pwsh -NoProfile -File ./scripts/validate.ps1 ./architecture.drawio -Source ./architecture.drawio -Runtime node
```

## 環境の準備

PowerShell 7 以上で、このスキルのディレクトリを基準に次を実行する。既定では診断のみを行い、draw.io が見つかればサンプルを PNG に書き出して埋め込みデータ内の図形 ID と接続を照合する。

```powershell
pwsh -NoProfile -File ./scripts/setup.ps1
pwsh -NoProfile -File ./scripts/setup.ps1 -Install -DownloadIcons -CheckOnline
```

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
- カスタム配置の場合は `-DrawioPath PATH` を指定する。draw.io が不足する場合、あるいは指定した処理が失敗した場合は終了コード 1 を返す。ネットワーク、インストール権限、GUI 実行環境が使えない場合は、その制約を報告し、可能な範囲で XML 作図を続ける。
- `-SmokeOutput PATH` を付けると、描画確認用のサンプル PNG を保存できる。
- 自動テストは PNG と埋め込みデータの基本的な整合性を確認するものであり、AWS 図形の描画、公式素材との対応、ラベルや経路の品質は保証しない。出力画像と個々の図形を納品前に目視確認する。

## 機械検証

編集可能な `.drawio.png` の書き出し後に、元の `.drawio` とともに次を実行する。スクリプトは uv 0.8.0 以上を優先し、利用できない場合は Python 3.9 以上、さらに Node.js 20 以上（`./scripts` で `npm ci` 済み）の順に探す。`-Runtime auto|python|node` で実行環境を指定できる。uv は必要に応じ Python を取得するため、未導入時はネットワークが必要。Python 版の検証本体に追加パッケージは不要。

```powershell
pwsh -NoProfile -File ./scripts/validate.ps1 ./architecture.drawio.png -Source ./architecture.drawio
pwsh -NoProfile -File ./scripts/validate.ps1 ./architecture.drawio.png -Source ./architecture.drawio -Requirements ./requirements.json -LibraryDir ~/.cache/aws-diagram/libraries -Json
drawio -x -f svg -e -o ./architecture.drawio.svg ./architecture.drawio
pwsh -NoProfile -File ./scripts/validate.ps1 ./architecture.drawio.png -Source ./architecture.drawio -RenderedSvg ./architecture.drawio.svg
```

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
- [multi-az-web.drawio](examples/multi-az-web.drawio) には、`s3` ↔ `cloudwatch` 間が 18 gdot の `service_whitespace` `WARN` が基準図由来で含まれる。VPC 幅に由来する意図された配置のため、基準図をそのまま使う場合は許容してよい。

`-RenderedSvg` は同一図の XML 埋め込み SVG を検証し、線や矢じりがサービス・標準グループアイコンを通過したり、その辺に沿ったりする場合を不合格とする。線同士やグループ境界に沿う重なりも検出する。サービスに接続する矢じりは、描画された先端と形状から、接続先アイコンの辺に垂直に内向きかを判定する。classic・block 系以外で向きを判定できない場合は `UNKNOWN` とし、描画結果を目視確認する。SVG のラベル画像を利用できる場合は、その不透明領域からサービス名とグループ見出しの矩形を求める。線・矢じりとの重なり、ラベルと境界の余白、見出しと子図形の重なり、下側の矢じり全体がサービス名の下にあるかを検査する。XML ではラベル付きサービスの下辺への矢じりの直接接続も不合格とする。ラベル画像を解釈できない場合は未確認とする。境界を横切る接続や直交する交差は重複と区別し、曲線は標本点を使って近似する。未対応のパス、複数ページ、図との不一致は未確認またはエラーとする。グループの点線、位置・寸法と境界間隔の gdot 単位、Route 53 から CloudFront への直接接続、WAF を通信の中継先にする接続も検査する。検査後に修正し、SVG・PNG を再書き出しして再検査する。

XML では、AWS グループと直下のサービスアイコンの間に四辺とも 1 gdot 以上を求める。過大な余白は、同じ親の下に並ぶサービスアイコン間の水平・垂直の隙間と、グループ境界から直接の子図形群までの余白を矩形で測定する。既定では 8 gdot を超えた箇所を `WARN` にする。`-MaxWhitespace 6` のように gdot 単位でしきい値を変えられる。この過大余白の測定にはラベルや配線を含めない。異なる親に属する図形間や画像外周の余白は目視で判断する。SVG では、描画された線の余分な長さが 1 gdot を超えるか、端点間マンハッタン距離の 25% と 2 dot の両方を超える場合に、遠回りの候補として警告する。始点から最初の曲がりまで、または最後の曲がりから矢じりまでの見えている直線が 1 dot 未満なら不合格とする。

400% の確認、対応しない形式のラベルと線の重なり、経路の最短性、AWS 構成の意味、認識できなかった図形や公式素材との対応は自動判定しない。`UNKNOWN` と `WARN` を含め、下記の納品前判定と目視確認を実施する。

サービスアイコンの下側に矢じりを置くときは、アイコンに紐づく透明な子接続点をラベルの下に置き、矢じりを真上に向ける。ラベルは所定の位置に保ち、矢じり全体と線をラベルから離す。クライアントが Route 53 の下、CloudFront が WAF の下にある図もこの規則に従う。次の補助スクリプトは、対象サービスの透明な子接続点を作成し、指定した矢印の終点を接続する。

```powershell
uv run --no-project python ./scripts/standoff.py ./architecture.drawio ./architecture-edited.drawio --edge EDGE_ID --service SERVICE_ID --offset-y 19 --fraction 0.5 --waypoint 540,780
```

uv が利用できない場合は Python 3.9 以上の `python` で同じスクリプトを実行する。Node.js 版の `standoff.py` は未提供のため、**Python が無い環境では下側接続点の自動追加はできない**（基準図の `dns-anchor` / `waf-anchor` / `metrics-anchor` / `secret-anchor` を流用するか、XML を手動編集して後で描画結果を確認する）。入力は単一ページの非圧縮 XML とし、出力は別ファイルにする。`--offset-y` はアイコン下端から透明接続点上端までの図面単位であり、19 は例にすぎない。ラベルの描画位置を確認して決める。`--fraction` は辺の 1/4・1/2・3/4 を指定し、同じ辺の矢印の本数に応じた接続位置の規則に従う。途中点はエッジの親からの相対座標で `--waypoint X,Y` を必要な回数指定する。編集後は SVG を書き出して検証し、矢じりとラベルの間隔、線の重なり、実際の経路を確認する。不要な遠回りを避け、アイコンに入る直前の角丸と矢じりの間にも十分な直線区間を確保する。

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
| `-MaxWhitespace N` | `--max-whitespace N` |
| `-Json` | `--json` |

- [scripts/validate.mjs](scripts/validate.mjs) — `validate.py` と同等のオプション・出力形式・終了コードを持つ CLI エントリポイント
- [scripts/diagram-io.mjs](scripts/diagram-io.mjs) — PNG/XML の読み書き、`canonical` 比較、`labelAlphaBounds` によるラベル PNG の不透明領域取得、`libraryHashes` による公式 SVG ライブラリのハッシュ収集
- [scripts/diagram-graph.mjs](scripts/diagram-graph.mjs) — `checkGraph`・`checkRequirements` による XML・座標・余白・接続の検証、およびスタイル・境界・経路計算ヘルパー
- [scripts/diagram-rendered.mjs](scripts/diagram-rendered.mjs) — `checkRenderedSvg` による XML 埋め込み SVG の線・矢じり・ラベル・グループ見出しの交差検証

依存定義は [scripts/package.json](scripts/package.json) と [scripts/package-lock.json](scripts/package-lock.json) を参照。

## Multi-AZ Web の基準図

CloudFront と ALB を入口にし、2 つの AZ に EC2・NAT Gateway と RDS MySQL を配置する構成では、[編集可能な基準図](examples/multi-az-web.drawio)を複製して始める。DNS と WAF は短い縦線、ALB は 2 つの AZ の間、EC2 と DB は AZ ごとに同じ列にある。Auto Scaling の枠は EC2 の列だけを囲む。まず要件との差分を確認し、AZ・リージョンの識別子、必要なサービス、矢印の向きを合わせる。**要件と一致し、機械検証（`validate.ps1` / `validate.mjs`）と目視確認を通過した場合は、複製した図をそのまま使える。**

基準図の収録内容（XML を毎回読まずに差分判定するための対応表）:

- **グループ（11）**: `region` (`Region (ap-northeast-1)`), `vpc` (`VPC`), `az1` (`Availability Zone (ap-northeast-1a)`), `pub1` (`Public Subnet`), `priv1` (`Private Subnet`), `az2` (`Availability Zone (ap-northeast-1c)`), `pub2` (`Public Subnet`), `priv2` (`Private Subnet`), `db-primary` (`RDS MySQL (primary)`), `db-standby` (`RDS MySQL (standby)`), `asg` (`Auto Scaling Group`, `awsGroupMembers="ec2a,ec2c"`)
- **サービス（16）**:
  - リージョン外: `client`（クライアント）, `cloudfront`（CloudFront）, `route53`（Route 53）, `waf`（WAF）, `iam`（IAM）
  - リージョン内 VPC 外: `s3`（S3）, `cloudwatch`（CloudWatch）, `secrets`（Secrets Manager）
  - VPC 直下: `alb`（ALB）, `igw`（Internet Gateway）
  - サブネット内: `nat1` / `nat2`（NAT Gateway）, `ec2a` / `ec2c`（インスタンス）, `rdsprimary` / `rdsstandby`（RDS）
- **透明な子接続点（4）**: `dns-anchor` (`route53`), `waf-anchor` (`waf`), `metrics-anchor` (`cloudwatch`), `secret-anchor` (`secrets`)
- **接続（17）**: `dns` (`client`→`dns-anchor`, 破線), `waf-association` (`cloudfront`→`waf-anchor`, 破線), `https` (`client`→`cloudfront`), `static-origin` (`cloudfront`→`s3`), `dynamic-origin` (`cloudfront`→`alb`), `web-a` (`alb`→`ec2a`), `web-c` (`alb`→`ec2c`), `egress-a` (`ec2a`→`nat1`, 破線), `egress-c` (`ec2c`→`nat2`, 破線), `nat-route-a` (`nat1`→`igw`, 破線), `nat-route-c` (`nat2`→`igw`, 破線), `database-a` (`ec2a`→`rdsprimary`), `database-c` (`ec2c`→`rdsprimary`), `replication` (`rdsprimary`→`rdsstandby`, 破線), `monitoring` (`ec2a`→`metrics-anchor`, 破線), `secrets-access` (`ec2a`→`secret-anchor`, 破線), `instance-role` (`ec2c`→`iam`, 破線)
- **既知の `WARN`**: `s3` ↔ `cloudwatch` 間の水平間隔 18 gdot（`service_whitespace`、しきい値 8）。基準図由来の意図的な配置のため、そのまま利用する場合は許容する。

同じ構成を変更するときは、接続点と途中点を持つコネクタを維持する。全体の自動整列・自動配線をかけると、明示した通路や枠の余白が消える。経路が混み始めたら主通信を先に通し、補助線を追加するごとに SVG を確認する。サブネット見出しを別グループの枠が横切る、Auto Scaling 枠に DB が入る、矢じりが外れた場合は、図の配置を直して再書き出しする。

## 作図前に確定すること

1. 依頼文からサービス・役割・個数・所属境界・接続元と先を一覧にし、各項目を図形 ID またはグループ ID に対応付ける。DNS、リクエスト、管理・権限、監視、同期を区別する。基準図に含まれない構成では、以下の手順で入れ子、余白、経路を決める。
2. クライアントは AWS の外、Route 53・CloudFront・IAM はリージョンの外に置く。CloudFront 用 WAF は CloudFront に関連付ける。クライアントの DNS 問い合わせと CloudFront への HTTPS 接続を分け、静的・動的オリジンへの矢印は CloudFront から出す。Route 53 や WAF を中継サーバーとして直列に並べない。
3. S3、CloudWatch、Secrets Manager のリージョンサービス本体はリージョン内かつ VPC 外に置く。VPC エンドポイントを描く場合は本体と区別する。EC2 の IAM ロール、ログ送信、シークレット取得などは実際の利用主体と対象を結ぶ。管理上の関連は黒破線、通信は黒実線などで区別し、全サービス間を機械的に結ばない。
4. インターネット向け ALB は単一の論理 ALB と各 AZ のパブリックサブネットとの対応を示す。Auto Scaling グループは対象のインスタンス全体を囲み、NAT や DB を含めない。複数 AZ をまたぐ境界は透過させ、インスタンスの親は所属サブネットとする。枠の `mxCell` に `awsGroupMembers="ec2a,ec2c"` のようにメンバー ID を列挙し、検証で所属サブネットとは別に枠内の余白を計測できるようにする。単一 AZ でインスタンスを直接内包する場合、検証は子アイコンを使える。RDS が MySQL の場合は DB グループ名に MySQL と役割を示す。

## 配置と余白

1. 主通信の流れに沿って入口・処理・DB を並べ、対応する AZ の列を揃える。各 AZ へ分岐する ALB は分岐先に近い共通の位置に置く。監視や権限の補助線は主通信とは別の通路を使い、分岐の多い側に先に配線スペースを取る。
2. draw.io の小グリッドを 1 dot、4 dot を 1 gdot とする。サービスアイコンは 1 gdot 四方とし、アイコンとグループの絶対位置およびグループの寸法を 1 gdot の格子に揃える。隣接アイコン、入れ子または隣接するグループ境界、グループとその直下のアイコンの間は 1 gdot 以上とする。グループ境界は点線で表示する。Private Subnet の見出しは左上のアイコンのすぐ右に左揃えで置く。標準の AWS グループ図形では `align=left;verticalAlign=top;spacingLeft=30;` を基本とし、枠の右側に見出しを寄せない。
3. 各グループを内側から寸法決めする。上側に見出しアイコンとテキストの全行分の高さを取り、その下に少なくとも 1 dot 空けて内容を始める。Auto Scaling Group や RDS の役割名が折り返す場合は、見出しの幅を広げるか行数分の高さを確保する。サービス名は幅と高さを含め、境界から 1 dot 以上内側に収める。枠は内容・見出し・余白・配線を含む寸法を格子単位で切り上げる。AZ をまたぐ Auto Scaling の枠も、すべてのメンバーのアイコンから四辺で 1 gdot 以上、サービス名から四辺で 1 dot 以上の余白を取る。最上段のアイコンは見出しの全行と見出しアイコンの下に置く。最下段のアイコンに枠の下辺を合わせず、その下のサービス名まで含めて高さを決める。
4. 線が別アイコンの中心を通る場合は、行・列の間に通路を確保する。例えば ALB や Internet Gateway から複数 AZ に伸びる線は、NAT の列を貫く高さを避ける。ポートの前後や分岐に必要な幅を取ってから枠を確定する。

## 配線

1. 主通信を先に、管理・監視・同期を後に引く。実際の依存元・依存先を `source` / `target` でつなぎ、応答向きの線は要件にある場合に加える。相手に面する辺の間で直線、次に L 字を試す。クライアントの真上に Route 53、CloudFront の真上に WAF を置ける場合は、同じ列に揃え、送信元上辺の中央から対象ラベル下の子接続点まで上向きの直線で結ぶ。横に回って側面に入る経路が出力されたら、ポートまたは配置を直してから納品する。
2. 線と矢じりはアイコン・サービス名・グループ見出しを通過せず、アイコンの辺にも沿わせない。線の太さ、角丸、矢じりを含めて、接続箇所を除き文字やアイコンから少なくとも 1 dot の視覚的な間隔を見込む。無関係なサブネット・AZ 内部も障害物にする。両端は接続面に垂直な直線で出入りし、各矢じりは接続先アイコンの内側を必ず向く。最初と最後の曲がりは端点から 2 dot を目安に離し、角丸や矢じりの描画後も少なくとも 1 dot の直線を残す。ALB 上辺への接続などで直線が取れない場合は、通路を上にずらすか、流れに合う別の辺へ接続する。枠を横切ることは許し、枠に沿った重なりや線同士の区間共有は避ける。
3. 直線や L 字が塞がるときは、ポートの組ごとに通路を比較する。格子探索を使う場合は、例えば 1 dot 進むたびに 1、曲がりに 4、既存線との直交交差に 12 を加え、直前の進行方向も探索状態に含める。遠回りだけが残る場合は、接続先や所属を保ったままアイコンの位置やグループ間の通路を調整し、再探索する。
4. 角丸の直交コネクタを使い、避けられない直交交差はジャンプ表示にする。自動経路に遠回りや重なりがある場合は、接続点を `exitX`・`exitY` と `entryX`・`entryY` で指定し、必要な折れ点だけを `mxGeometry` 内の `<Array as="points">` に入れる。途中点はエッジの親からの相対座標に変換する。計算した経路を XML に反映し、描画後の始点・折れ点・矢じりを確認する。

## 図形スタイルと書き出し

- タイトルと副題は表示しない。AWS のサービスアイコンと、リージョン・VPC・サブネットなどのグループ境界には [AWS 公式のアーキテクチャ素材](https://aws.amazon.com/architecture/icons/) を使う。最新版の公式パッケージか、公式素材に対応すると確認できる draw.io の AWS グループ図形・ライブラリを用いる。グループも単なる汎用矩形で代用しない。図形の識別子やスタイルは実際のライブラリで確認する。
- 同じアイコンの同じ辺に接続する矢印は、1 本なら辺の中央（3 番目）、2 本なら 2・4 番目、3 本なら 2・3・4 番目を使う。各辺は独立して数え、複数の辺への接続を認める。ラベル下の透明な子接続点も、接続先アイコンの下辺の接続として数える。
- サービスアイコンの左上座標を 1 gdot の格子に揃える。アイコンの下にはサービス名のみを標準の 12px で記載し、Amazon・AWS は省略する。EC2 の表記は「インスタンス」、Amazon RDS は「RDS」、Network Load Balancer は「NLB」とする。他の分かりやすい略称も使える。説明・番号・装飾的な文字を付けない。リージョン、VPC、サブネット等を区別するためのグループ名は境界に表示する。すべてのラベルが所属するグループ内に収まるようにする。
- Internet Gateway は VPC の内側に配置する。
- AZ の数は構成要件に応じて決め、1 つに限定しない。特別な理由がない限り、各 AZ にはパブリックサブネットとプライベートサブネットを各 1 つ配置する。同種のグループは同じ行または列に整列し、空のグループは削除する。サブネットとその内側のセキュリティグループの境界には 1 gdot の余白を確保する。Internet Gateway のラベルも他のグループと 1 gdot 以上離す。必要な AWS サービスの配置要件を満たすための例外は維持する。
- リージョンと AZ のラベルには識別子を含める（例: `Region (ap-northeast-1)`、`Availability Zone (ap-northeast-1a)`）。識別子が未指定なら適切な例を採用する。
- 矢印の線と矢じりは黒にする。各サービスアイコンの上下左右それぞれの辺に、両端と 1/4・1/2・3/4 の位置の計 5 箇所の接続点を設ける。四隅は隣り合う辺で共有するため、接続点は計 16 個。draw.io XML では `points=[[0,0,0],[0.25,0,0],[0.5,0,0],[0.75,0,0],[1,0,0],[1,0.25,0],[1,0.5,0],[1,0.75,0],[1,1,0],[0.75,1,0],[0.5,1,0],[0.25,1,0],[0,1,0],[0,0.75,0],[0,0.5,0],[0,0.25,0]];outlineConnect=0;` と指定できる。矢じりは接続する辺に垂直にアイコンの内側を向け、矢印が 1 本の場合は辺の中点を使う。経路は可能な限り gdot の格子線または gdot の中心線に揃える。途中点を指定する場合も角丸の直交コネクタを使う。
- draw.io の編集可能な図を埋め込んだ `.drawio.png` を 400%（CLI の `--scale 4`）で書き出す。図の保存前にグリッド、ラベル、矢印の向き、埋め込みと画像を確認する。書き出し手段が使えない場合、形式を偽装せず制約を伝える。
- draw.io の利用方法は利用可能な drawio スキルに従う。公式アイコンの所在を検証し、見つからないアイコン名を推測しない。
- CLI やアイコン検索に失敗しても作業を打ち切らず、ローカルの draw.io インストール先や公式素材、利用できる描画・書き出し手段を調べる。対応する AWS 図形が確認できる場合は、ネットワーク検索が使えなくても編集可能な図の生成を進める。画像書き出しや表示を実行できない場合は、確認できた範囲の編集用 `.drawio` を残し、未達の形式・確認事項と具体的な障害を明示する。外部サービスへの読み込みは適用される権限と承認に従う。

## 納品前の判定

以下を順に確認し、不合格なら該当工程からやり直す。XML の構文と ID の一意性だけでは合格にしない。

1. **要件と所属** — 作図前の一覧と生成後の XML を照合する。親の相対座標を累積し、アイコンとラベルの実際の矩形が意図した境界内にあり、無関係な境界に入っていないことを確認する。全図形の親がレイヤーになっている場合は入れ子を修正する。アイコンの幅・高さと左上座標を `4 × gridSize` で検査する。配線や長いラベルで間隔を広げる場合は必要な箇所に限り、格子単位で広げる。
2. **図形** — インストール済みライブラリまたは公式配布元で、各図形の完全なスタイルを照合する。`mxgraph.aws4` の文字列一致では存在を確認できない。特に IAM のような背景色だけのタイル、グループ左上の空の色枠、汎用 ELB に ALB とだけ記した代用を見逃さない。背景と内部の記号を別々に確認する。
3. **配線** — SVG 検証のエラーを修正する。遠回りの警告は、近いポートや少ない曲がりで引ける経路と比較し、短くできる場合は引き直す。残る場合は避ける必要がある障害物を特定する。書き出した線を端点から一本ずつ追い、最初と最後の区間、意図しない折り返し、アイコンの辺に沿う区間、矢じりの向き、ラベル下の間隔を確認する。経路を修正したら再書き出しして検査する。
4. **画像** — 原則として白背景で出力する。透明な PNG は白背景に重ねて確認する。全体で余白と境界を確認し、拡大して矢印を一本ずつ始点から終点まで追う。ALB から EC2 の線が NAT を貫通する、IAM の線が RDS を横切る、矢じりがサービス名に重なる場合は不合格。PNG 内の図データを復元し、図形と接続が元の XML と一致することも確認する。
5. **確認できない場合（draw.io 不在時の報告テンプレート）** — 画像がなくても要件・所属・座標・経路の確認を実施する。未確認の図形や経路、未達の要件を具体的に列挙し、編集用 `.drawio` を暫定版として渡す。後から PNG が提供されたらその画像を使って目視確認を再開する。draw.io 不在で PNG を書き出せない場合は、以下の形式で報告する。

```markdown
- 成果物: `<ファイル名>.drawio`（暫定版。`.drawio.png` / `.drawio.svg` は未生成）
- 実行環境: ランタイム `<uv / python / node>`、draw.io Desktop `<未導入 / 障害内容>`
- XML 検証結果: `FAIL <件数>` / `WARN <件数>` / `UNKNOWN <件数>`（`PASS` 済み項目を記載）
- 未検証の範囲:
  - 描画後の線とアイコン・ラベル・グループ境界の干渉、および矢じりの向きと位置（`-RenderedSvg` 未実施）
  - 400% PNG の書き出し・埋め込み XML 一致・目視確認
  - `icon_origin`（`-LibraryDir` 未指定のため公式 SVG とのバイト一致は未照合）
  - その他環境固有の未確認事項（例: Python 不在のため `standoff.py` 未実行）
- 既知の許容事項: （例: 基準図由来の `s3` ↔ `cloudwatch` 18 gdot の `service_whitespace` WARN）
- 次のアクション: draw.io Desktop 導入（`./scripts/install-drawio.ps1`）後に PNG/SVG を書き出し、`-RenderedSvg` 検証と目視確認を実施する。
```

## RDS Multi-AZ

- AZ を上下に並べ、DB を同じ列に置く。DB の役割を見分けられるよう、各グループ名に primary / standby を明記する。両 AZ のアプリケーションから primary への接続と、primary から standby への同期を別々に追跡できることを確認する。

- 単一スタンバイの Multi-AZ DB インスタンスは、別 AZ のプライマリとスタンバイをそれぞれのサブネット内に配置し、双方のアイコン下の表記は `RDS` とする。役割の区別が必要ならグループ名に `primary` / `standby` を付ける。異なるロールの AZ 間でも、対応する RDS を同じ列に揃える。
- 通常時のアプリケーション接続はプライマリへ向け、待機系への直接の読み書きとして描かない。プライマリとスタンバイの関係を線で示し、同期レプリケーションを矢印で表す場合はプライマリからスタンバイへ向ける。両方向矢印で相互関係やフェイルオーバーを示す場合は、逆方向への通常時のレプリケーションや読み書きを意味しないようにする。Multi-AZ DB クラスタやリードレプリカは別の構成として扱う。
- RDS 間の接続は、アイコン自体または対象に紐づくラベル下の透明接続点に接続する。縦一列に置いた場合もサービス名やグループ名を通さない。必要ならアイコンの側面の接続点と角丸の直交コネクタを使い、グループとネットワークの空き領域を通す。画像を拡大して矢先とラベルの重なりを確認する。
