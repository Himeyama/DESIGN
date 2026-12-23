---
name: winui3-app
description: Build or modify C# WinUI 3 Windows desktop apps using a title-free custom title bar, a status bar, DPI-aware sizing, the user's C# style, and HSIS installers when requested.
---

# WinUI 3 アプリ作成

C# と WinUI 3 で Windows デスクトップアプリを作る。ユーザーの今回の指示は、以下の既定ルールより優先する。

## スキルとサンプルのダウンロード

**作業開始前に、サンプルを含む `skills/winui3-app/` 一式をダウンロードし、ローカルに展開したファイルを使う。** 必要な版の一式がすでに手元にある場合は、下のチェックで内容を確認して再利用する。

未取得の場合は、保存先の親フォルダーで次を実行する。生成される `DESIGN` フォルダーには未使用の名前を指定する。

~~~powershell
git clone --depth 1 --filter=blob:none --sparse https://github.com/Himeyama/DESIGN.git DESIGN
if ($LASTEXITCODE -ne 0) { throw "Clone failed" }
git -C DESIGN sparse-checkout set skills/winui3-app
if ($LASTEXITCODE -ne 0) { throw "Skill download failed" }
Set-Location -LiteralPath .\DESIGN
~~~

取得した `skills/winui3-app/` をスキルのルートとして使う。[サンプル一覧](examples/README.md) から目的に合う BlankApp、WebViewApp、EditorApp、RibbonApp を選び、ローカルのプロジェクトを開いて実装を参照する。動作を試す場合は各プロジェクトのフォルダーで一覧の手順に従ってビルド・実行する。

## 展開・実行前チェック

別の場所（例 `.skill`）に複製する場合は、リポジトリ直下からスキル全体をコピーする。展開先には既存の親フォルダーと未使用のフォルダー名を指定する。

~~~powershell
$root = 'C:\Projects\.skill'
if (Test-Path -LiteralPath $root) { throw "Already exists: $root" }
$files = git -C skills/winui3-app ls-files -- .
if ($LASTEXITCODE -ne 0 -or !$files) { throw "Cannot list skill files" }
foreach ($file in $files) {
    $target = Join-Path $root $file
    New-Item -ItemType Directory -Path (Split-Path $target) -Force -ErrorAction Stop | Out-Null
    Copy-Item -LiteralPath "skills/winui3-app/$file" -Destination $target -ErrorAction Stop
}
~~~

SKILL.md と同じ階層に次の一式があることを確認する。欠落時は同じ版の完全なスキルを直接使うか、別の空きパスに再展開する。

- assets/WinUI3Template/ のプロジェクト、マニフェスト、App と MainWindow の XAML・コードビハインド、Assets/AppIcon.ico
- scripts/ 直下の New-WinUI3App.ps1、pngs_to_ico.py、test-launch.ps1、capture-window.ps1、uia-click.ps1
- references/ の coding-standards、troubleshooting、winui-blank-template、xaml-init-events、webview2、monaco-editor、ribbon-ui、auto-save、hsis-installer の各 Markdown
- examples/ の README.md、.gitignore と BlankApp、WebViewApp、EditorApp、RibbonApp の各プロジェクト一式

C# の実装・変更前に [コーディング規約](references/coding-standards.md) を読み、適用する。必要に応じて BlankApp の AppContent や WebView2・Monaco のサンプルと比較する。

新規生成前に `-Destination`（既存の親）と `-Name`（新しい子）を合わせた最終パスが未作成であることを確認する。初回から対象の `-Platform` を明示する。

## 作業手順

1. 依頼された機能、入力、操作、結果を確認し、「開発中のメモ」に従って記録する。既存プロジェクトがある場合は、まず構成と対象バージョンを確認し、既存の機能や配布方式を維持する。
2. 新規の単一画面アプリには [同梱テンプレート](assets/WinUI3Template/) を使う。スキルのディレクトリから次のように実行する。

   ```powershell
   .\scripts\New-WinUI3App.ps1 -Name MyApp -Destination C:\Projects -Platform x64
   ```

   この例では `C:\Projects\MyApp\MyApp.csproj` ができる。`-Destination` を省くと現在地の直下に生成される。ビルド後は `obj/` がロックされることがあるため、スキル内で生成して移動する手順を避ける。名前は各部分が英大文字で始まる英数字・アンダースコアの識別子とし、ドット区切りも使える。同名フォルダーがあれば停止する。既定は x64 で、x86 と ARM64 も指定できる。非パッケージ構成で Windows App SDK を同梱する。アプリの表示名は生成後に Window.Title で調整する。

   Frame を使う場合は [公式 WinUI Blank App の生成と調整](references/winui-blank-template.md) を参照する。Windows App SDK 1.7 以降、.NET 8 以降、C# 12 以降を使う。次の項目をプロジェクトの `PropertyGroup` に設定する。既存プロジェクトでは互換性を確認し、必要な場合だけ変更する。

   ```xml
   <Nullable>enable</Nullable>
   <Platform Condition="'$(Platform)' == '' Or '$(Platform)' == 'AnyCPU'">x64</Platform>
   ```

上の `Platform` は x64 環境での既定例。新規アプリは対象環境に合う x86・x64・ARM64 の値を使い、プラットフォームを明示しない `dotnet run` が AnyCPU にならないよう設定する。明示された別のプラットフォームを維持し、既存の条件や RID と整合させる。自己完結構成では単数の `RuntimeIdentifier` も確認し、[トラブルシューティング](references/troubleshooting.md) に従って `Platform` と整合させる。起動プロファイルの `platform` だけに依存しない。既存アプリでも通常の `dotnet run` が失敗する場合は、配布方式と他の構成を維持して修正する。

3. 生成済みのウィンドウと起動処理を維持する。既存アプリや Frame を使うアプリでは、既存画面を残して必要な変更だけを統合する。
4. 単一画面なら `AppContent`、`Frame` を使う場合は `MainPage.xaml` 内に、依頼された機能の UI と処理を実装する。ひな形だけで完了としない。状態を知らせる必要があるときはステータスバーに表示する。
5. 「バージョン管理」に従い、新規アプリの初回バージョンを設定する。コミットまたはリリースに向けて変更する場合も、ビルド前にバージョンを揃える。
6. テンプレートの既定アイコンまたは既存のアイコンのまま依存関係を復元し、対象アーキテクチャでビルドする。成功後、プロジェクトフォルダーから追加オプションなしの `dotnet run` で起動し、ウィンドウが表示され、起動直後に終了せず、依頼された主要操作が動くことを確認する。問題があれば修正と再確認を優先する。動作確認ができない場合は理由と未確認項目を報告し、専用アイコンの作成は保留する。
7. ビルドと動作確認が両方成功してから、新規アプリまたはアイコン未設定の既存アプリに専用アイコンを作成する。実行ファイルと実行中のウィンドウに設定し、再ビルド・再起動して表示と主要操作を確認する。既存の専用アイコンは維持する。ユーザーが作成を不要とした場合は「作成を省略する場合」に従う。
8. インストーラーの作成を依頼された場合は [HSIS 0.11.2 によるインストーラー作成](references/hsis-installer.md) に従う。既存の配布方式やユーザーデータを確認し、生成した成果物と未確認事項を伝える。
9. Git 管理しているアプリでコミットを作る場合は、「バージョン管理」に従い、そのコミットにバージョンタグを付け、ブランチとタグを push する。

## 開発中のメモ

- 作業開始時にアプリの既存の開発メモやトラブル記録を確認する。作業中に遭遇したビルド・起動・発行・UI 検証などの問題や、再利用できる判断・回避策は、解決を待たずにその都度記録し、進展があれば更新する。
- プロジェクトに既存の記録先・ルールがあればそれに従う。なければアプリの `docs/development-notes.md` を作り、既存内容を消さずに追記・整理する。記録する問題等がなければ空ファイルは作らない。
- 各項目に日付、症状・エラー、再現条件と関連する OS・SDK・構成、調査結果、対処、検証方法と結果、未解決事項を必要に応じて簡潔に残す。確認した事実と推測を区別し、未検証の対処を解決済みと書かない。機密情報、個人情報、トークン、環境固有の秘密は記録しない。
- 作業完了時に記録を見直し、未解決事項とメモの場所を報告する。汎用的な知見はアプリ固有の事実と区別し、スキル自体を無断で変更せず、改善候補として伝える。

## バージョン管理

- バージョンは `メジャー.マイナー.パッチ` の 3 つの数値で表す。新規アプリの初回バージョンは `0.1.0`、対応する Git タグは `v0.1.0` とする。
- メジャーバージョンは開発者自身が明示的に引き上げる。AI は引き上げない。メジャーの変更が必要な場合は開発者に依頼し、開発者が設定したバージョンを確認してから、他の設定やタグにも同じ番号を反映する。
- 機能追加などアプリの仕様に変更がある場合は、AI がマイナーバージョンを 1 つ上げ、パッチを `0` にする。例: `0.1.2` → `0.2.0`。
- バグ修正、セキュリティ向上、リファクタリングなど、大きな機能変更がない場合は、AI がパッチバージョンを 1 つ上げる。例: `0.1.2` → `0.1.3`。機能追加と修正を同じコミットに含める場合は、マイナーを上げる。
- 1 コミットに 1 バージョンを割り当てる。新規アプリの最初のコミットには `v0.1.0` を使い、それ以降はドキュメントやビルド設定だけのコミットもパッチを上げる。すでに開発者がメジャーを引き上げたコミットには、その番号を使う。
- 新規の .NET プロジェクトでは `.csproj` の `PropertyGroup` に `<Version>0.1.0</Version>` を設定する。既存アプリでは現在のバージョンや管理場所を確認し、初回バージョンに戻さない。バージョンの設定元が不明な場合は開発者に確認する。
- `.csproj`、バージョン表示、インストーラーと Git タグは同じ番号に揃える。設定値の `0.1.0` とタグの `v0.1.0` は同じバージョンで、`v` はタグに付ける。

### Git 管理しているアプリをコミットする場合

1. 変更内容、現在のバージョン、対象のブランチと push 先を確認する。既存のローカル・リモートタグも確認し、同じバージョンのタグが別のコミットに存在する場合は上書きしない。
2. 上のルールに従ってバージョンを決め、アプリの変更とバージョン変更を同じコミットに含める。ユーザーの無関係な変更は含めない。
3. コミットに `v` とバージョンを組み合わせたタグを作る。対象ブランチを push してから、そのタグを同じリモートへ push する。他のタグをまとめて push しない。
4. 各操作の結果を確認する。リモートや対象ブランチが不明な場合は確認する。push が失敗した場合は成功したと報告せず、失敗した操作と残ったローカルのコミット・タグを伝える。既存タグの付け替えや強制 push はしない。

例えば、対象がリモート `origin` の `main` ブランチで、作成したコミットが `0.1.1` の場合:

```powershell
git tag v0.1.1
git push origin HEAD:refs/heads/main
git push origin refs/tags/v0.1.1
```

各コマンドが成功したことを確認してから次へ進む。リモート、ブランチ、タグは実際の対象に置き換える。Git で管理しないよう指定されたアプリは、Git の初期化・コミット・タグ付け・push を行わない。その場合もアプリのバージョンは上のルールで管理する。

## ウィンドウの既定仕様

- タイトルバーにはタイトル文字列とアイコンを表示しない。ドラッグ領域と Windows 標準の最小化・最大化・閉じるボタンを残す。`Window.Title` はタスクバーや Alt+Tab のウィンドウ名であり、タイトルバーにテキストを置くこととは別。リボンのタブ、自動保存スイッチ、編集中のファイル名は、この既定の例外として置ける。
- アプリ下端にテキスト 1 行分のステータスバーを置く。主コンテンツと別の行にし、必要な状態や操作結果だけを表示する。長文は省略表示する。
- 初期サイズは **960 × 640 有効ピクセル**を目安にする。同梱テンプレートはウィンドウの DPI から物理ピクセルに変換し、モニターの作業領域に収める。処理するのは初期化時だけとし、ユーザーのリサイズを妨げない。保存済みのサイズや起動状態がある場合はそれを優先する。
- `app.manifest` の `<assembly>` 内に、既存の同じ設定がなければ次を追加し、Per-Monitor V2 を有効にする。既存の `<application>` や `<windowsSettings>` がある場合は中へ統合し、重複させない。

```xml
<application xmlns="urn:schemas-microsoft-com:asm.v3">
  <windowsSettings>
    <dpiAwareness xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">PerMonitorV2</dpiAwareness>
  </windowsSettings>
</application>
```

### ウィンドウの実装

[MainWindow.xaml](assets/WinUI3Template/MainWindow.xaml) と [MainWindow.xaml.cs](assets/WinUI3Template/MainWindow.xaml.cs) を共通の実装とする。[App.xaml.cs](assets/WinUI3Template/App.xaml.cs) は未処理例外を記録する。[初期化時の注意点](references/xaml-init-events.md) も参照する。

このコードは Windows App SDK 1.7 以降の `TitleBar` を使う。対象環境でタイトルバーのカスタマイズが利用できない場合は、通常のタイトルバーへフォールバックし、タイトルとアイコンの非表示を保証できないことを報告する。対話コントロールをタイトルバーに追加する場合は、標準ボタンと重ねず、ドラッグ領域と入力領域を分ける。

## UI の作り方

- 操作と状態が見て分かるコントロールを使う。画面タイトル、重複する見出し、説明しなくても分かる操作説明は置かない。必要なラベル、空状態、アクセシビリティ情報は残す。
- 画面の内容は左から自然に並べ、利用できる幅を使う。根拠のない `MaxWidth` や中央寄せで大きな左余白を作らない。
- 一覧などが残りの高さを使う場合は、親に `Grid` の `*` 行を用意する。画面全体を `ScrollViewer` で包み、その中にスクロールする一覧を重ねない。
- 内容が収まるときはスクロールバーを出さない。あふれる場合は該当する領域だけスクロール可能にする。バーを隠して内容に到達できなくしない。
- Windows の標準コントロールとテーマリソースを使い、キーボードとスクリーンリーダーでも操作できるようにする。
- 長文を編集する欄には、原則として [Monaco Editor](references/monaco-editor.md) を使う。文章、コード、ログなど、文書そのものを編集する画面が対象。検索、名前、短いメモなどの入力欄は `TextBox` のままにする。文字ごとの書式が必要な場合は `RichEditBox` など別の方法を選ぶ。
- 編集操作が多く、タブに分けて上部へ並べる場合は [リボン UI](references/ribbon-ui.md) に従う。
- ファイルを編集するアプリに自動保存を付ける場合は [自動保存スイッチ](references/auto-save.md) に従う。

## アイコンの選択と作成

画面内のアイコンには Segoe フォントアイコンを使う。アプリの識別用アイコンは別に作成し、タイトルバーにはどちらも表示しない。

### アプリのアイコンを作る手順

アプリ開発時は、作業手順 6 のビルドと主要操作の確認が成功してから、デザイン案の検討や画像生成に着手する。

1. アイコンの用途、表したい操作やモチーフ、使用サイズを決める。アプリの識別用アイコンは、機能や対象から着想し、抽象化した図柄全体のシルエットで表す。例えばカウンターなら、数の積み重なりを太い形の重なりとして表す。この手順はアプリの識別用アイコンに適用する。
2. 画像生成が利用可能なら、最初にデザイン案を生成する。アプリアイコンは用途から着想した抽象的な形を描き、太く丸みのあるシルエット、透明な背景、淡いグラデーション、控えめな立体感を指示する。現実の機械や物をそのまま細かく描くことは避ける。汎用の角丸四角や丸いタイルの上に記号を置くだけの構図は既定にしない。文字、細かい模様や複雑な影は避ける。生成画像はデザインの参考画像であり、そのまま SVG ではない。
3. 案の輪郭と色を参考に、パスや基本図形と `linearGradient` などで編集可能な SVG を作る。ビットマップを SVG に埋め込むだけで済ませない。必要なら手で輪郭を描き直し、形を簡略化する。画像生成を使えない場合は同じ条件で直接 SVG を作り、その旨を伝える。
4. 生成案と SVG を見比べ、形や色を調整する。透明背景、意図した描画範囲、20・24 ピクセルなど実際の大きさ、明暗テーマを確認する。細く消える部分やつぶれる隙間があれば太さと余白を調整する。ハイコントラストではシステム色を使う代替表示を用意し、色だけで状態を伝えない。
5. 利用先に合わせて WinUI の図形や画像として組み込み、対象サイズで実際の表示と操作を確認する。参照した第三者の素材をコピー・配布する場合はライセンスを確認する。

画像生成への指示例: 「Windows アプリの［用途］から着想した［抽象的な形］全体のシルエットで表すアイコン。実物の細密な描写ではなく、形の重なりで意味を暗示する。太く丸みのある形、［色］の控えめなグラデーションと柔らかな立体感、透明背景。四角いタイルやバッジを背景に置かない。文字と細かい装飾なし。小さいサイズでも識別できる形」

### 画面内のアイコン

- UI 内の操作、ナビゲーション、状態表示などのアイコンには Segoe フォントアイコンを使う。対象の Windows バージョンで使用できる Segoe Fluent Icons のグリフを選び、WinUI 3 の `FontIcon` で表示する。
- 意味が伝わるグリフを選び、標準の前景色やテーマリソースを使用する。明暗テーマとハイコントラストで視認できることを確認する。
- アイコンだけのボタンには `AutomationProperties.Name` とツールチップを付ける。必要に応じて短いテキストも添え、クリック・タッチ領域を十分に確保する。

追加ボタンの例:

```xml
<Button Width="40" Height="40" Padding="0"
        AutomationProperties.Name="追加" ToolTipService.ToolTip="追加">
    <FontIcon FontFamily="Segoe Fluent Icons" Glyph="&#xE710;" />
</Button>
```

### アプリのアイコン

- アプリの用途から着想した抽象的なモチーフを選び、その全体のシルエットや形の重なりでアプリを表す。角丸四角の背景に記号を載せた汎用タイルを既定にせず、モチーフ自体に太さ・淡いグラデーション・柔らかな立体感を持たせる。Microsoft の製品アイコンやロゴを流用しない。
- 編集可能な SVG を元データにする。SVG から透明背景の **16・32・48・256 ピクセルの PNG** をそれぞれ書き出し、各サイズの見え方を確認する。特に小さいサイズでつぶれる細部は SVG 側で調整する。
- 4 枚の PNG を 1 個の ICO にまとめ、各サイズと透明度を確認する。以下の手順と [scripts/pngs_to_ico.py](scripts/pngs_to_ico.py) を使用できる。画像生成した参考画像を ICO に直接使わず、SVG から書き出す。
- 非パッケージアプリは、作成した ICO を `Assets/AppIcon.ico` に置き、次を `.csproj` に設定する。実行ファイルに埋め込み、実行時にも ICO を出力フォルダへコピーする。既存の `Content` 定義と重複する場合は、既存項目を更新する。

  ```xml
  <PropertyGroup>
    <ApplicationIcon>Assets\AppIcon.ico</ApplicationIcon>
  </PropertyGroup>
  <ItemGroup>
    <Content Include="Assets\AppIcon.ico"
             CopyToOutputDirectory="PreserveNewest"
             CopyToPublishDirectory="PreserveNewest" />
  </ItemGroup>
  ```

- `MainWindow` のひな形の `SetAppIcon()` は、コピーされた ICO のフルパスを `AppWindow.SetIcon` に渡して実行中のウィンドウにも設定する。アイコンが見つからずアプリを起動できない事態を避けるため存在を確認するが、欠落したまま完了としない。出力先の ICO の存在と、エクスプローラー・タスクバーの表示を確認する。カスタムタイトルバー内にアイコン要素は追加しない。
- MSIX では `Package.appxmanifest` が参照する画像と必要なスケール・ターゲットサイズを用意する。既存の配布方式を変えずに適用を確認する。詳細は [Windows アプリのアイコン](https://learn.microsoft.com/windows/apps/design/iconography/app-icon-construction) を参照する。

#### 作成を省略する場合

ユーザーが新規アイコンの作成を不要とした場合は、テンプレートまたは既存アプリのアイコンをそのまま使う。SVG・PNG・ICO の新規作成や ICO 内のサイズ・透明度の検査は不要。アイコンを設定する場合は参照先の存在、出力先へのコピー、実行ファイルやタスクバーでの表示を確認する。アイコン自体も不要と指定された場合は作成・設定・表示確認を省き、タイトルバーにアイコンを表示しないことは確認する。

#### SVG から ICO を作る例

Inkscape が利用可能な場合、アプリのルートで次を実行する。`Assets/AppIcon.svg` は自作 SVG とし、書き出し先はあらかじめ作成する。4 枚とも 8 ビット RGBA の透明 PNG にする。

```powershell
New-Item -ItemType Directory -Force Assets | Out-Null
foreach ($size in @(16, 32, 48, 256)) {
    & inkscape Assets/AppIcon.svg --export-area-page --export-filename="Assets/AppIcon-$size.png" --export-width=$size --export-height=$size
    if ($LASTEXITCODE -ne 0) { throw "SVG の書き出しに失敗しました: $size" }
}
```

Inkscape がない場合は、利用可能な SVG レンダラーで同名・同サイズの RGBA PNG を作る。次に Python 3.10 以降で、スキルに付属する `pngs_to_ico.py` を実行する。実際のスキルフォルダのパスに置き換える。追加の Python ライブラリは不要。

```powershell
python "<スキルフォルダ>/scripts/pngs_to_ico.py" Assets
```

`Assets/AppIcon.ico` が作られる。入力が欠けている、サイズが異なる、または RGBA でない場合はエラーになるので、PNG を修正して再実行する。配布方式に合わせてアプリアイコンを設定し、必要なら各サイズのデザインを個別に調整する。

## トラブルシューティングと動作確認

- 起動確認には [test-launch.ps1](scripts/test-launch.ps1) に `-Project`、`-ExePath`、`-ExpectedTitle` を渡せる。テスト終了時にプロセスを終了するので、UI 操作と撮影には別途起動する。
- 問題の調査時は [トラブルシューティング](references/troubleshooting.md) を読み、該当する手順を適用する。WinUI 3 固有の注意点と関連資料もここにまとめている。

## 完了前の確認

- 自己完結を選択した場合は、対象のビルド・発行出力に必要なランタイムが含まれることを確認する。発行する場合は通常の `dotnet run` とは別に、実際の発行フォルダーの EXE から起動し、ウィンドウと主要操作を確認する。未検証の場合は理由を報告する。
- 可能なら UI Automation で主要操作と状態変化を確認し、スクリーンショットを取得して目視確認する。自動化できない場合は別の手段を使い、未確認事項を報告する。数値操作がある場合は仕様に応じた境界値、負数の可否、リセットを確認する。

- プロジェクトフォルダーから追加オプションなしの `dotnet run` でビルド・起動が成功する。実行不能な環境では未検証と理由を報告する。生成した実行ファイルを実際に起動し、ウィンドウが表示され、起動直後に終了せず、依頼された主要操作が動く。出力フォルダを別にした場合は、その実行ファイルを確認する。
- 起動時の初期値やイベント処理を追加・変更した場合は、初期選択と手動での選択変更を試す。新規アプリと起動時クラッシュを修正するアプリでは、`App.UnhandledException` で受け取った例外の情報がログに残ることも確認する。既存の例外ログがあれば利用する。
- タイトルバーにタイトル・アイコンがなく、ドラッグ、最小化、最大化／復元、閉じるができる。
- 内容が左から表示され、不要な説明や大きな左余白がない。収まる内容にスクロールバーが出ず、あふれた内容には到達できる。
- ステータスバーはリサイズ後も下端にあり、文字が収まる。
- 作成したアイコンは実際の表示サイズで判別でき、明暗・ハイコントラストでも見える。新規作成したアプリアイコンの PNG と ICO は 16・32・48・256 ピクセルと透明度を確認する。既定アイコンを流用した場合は「作成を省略する場合」の確認範囲を使う。アイコンだけのボタンには操作名があり、必要な素材ライセンスを満たしている。
- 可能なら表示倍率 100% と 150% 以上、異なる DPI の画面間移動、明暗テーマでも確認する。倍率は Windows の「設定」→「システム」→「ディスプレイ」で、アプリを表示しているモニターを選び「拡大縮小」を確認する。Per-Monitor 対応ウィンドウの `GetDpiForWindow` の値でも確認でき、96 DPI は 100%、144 DPI は 150%。DPI 非対応ウィンドウでは 96 が返るため、設定画面で確認する。設定を変更できない場合は現在の倍率と未確認の倍率を報告する。
