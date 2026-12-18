## 配布と UI 検証のトラブルシューティング

- `WindowsAppSDKSelfContained=true` のアプリで `dotnet run` 時に AnyCPU に関する MSBuild エラーが出た場合は、評価された `Platform` を確認し、対象環境に合う `x86`、`x64`、`ARM64` を指定する。既定値はプロジェクト構成によって異なる。例えば x64 で起動する場合は次を試し、ビルドと起動を確認する。

  ```powershell
  dotnet run --property:Platform=x64
  ```

  SDK のバージョンやプロジェクト構成によってコマンドのプロパティがビルドに反映されない場合は、アプリの `.csproj` で既定の `Platform` を対象アーキテクチャに設定し、再度ビルド・起動を確認する。既存のプラットフォーム選択や複数アーキテクチャの構成を壊さないよう条件と優先順位を確認する。

  `Properties/launchSettings.json` のプロファイルに次のような `platform` を追加する場合も、他の設定を維持し、利用する IDE で実際の動作を確認する。`dotnet run` は起動プロファイルの `platform` を MSBuild の `Platform` に設定するとは限らないため、これだけを CLI の対処としない。

  ```json
  {
    "profiles": {
      "CounterApp (Unpackaged)": {
        "commandName": "Project",
        "platform": "x64"
      }
    }
  }
  ```


### 自己完結時の RID と publish 後の起動

- `WindowsAppSDKSelfContained requires a supported Windows architecture` が出る場合、評価された `Platform` と **単数形の** `RuntimeIdentifier` を確認する。`RuntimeIdentifiers` は復元対象の一覧であり、選択された単一の RID の代わりにはならない。例えば x64 の非パッケージ自己完結アプリでは、既存の条件と RID の上書き関係を確認したうえで、アプリの `.csproj` の `PropertyGroup` に次を設定し、引数なしの `dotnet run` を試す。別の対象では対応する `win-x86` や `win-arm64` を使い、`Platform` と一致させる。複数アーキテクチャをサポートする場合は固定せず構成ごとに選択する。

  ```xml
  <WindowsPackageType>None</WindowsPackageType>
  <WindowsAppSDKSelfContained>true</WindowsAppSDKSelfContained>
  <RuntimeIdentifier>win-x64</RuntimeIdentifier>
  ```

  これは非パッケージ自己完結を意図する場合の例であり、既存の MSIX やフレームワーク依存の配布方式を無断で変更しない。`EnableMsixTooling` は既存の設定と使用するテンプレート・ツールの要件を確認する。評価結果は例えば `dotnet msbuild MyApp.csproj -getProperty:Platform,RuntimeIdentifier,WindowsPackageType,WindowsAppSDKSelfContained` で調べ、SDK の対応状況に合わせて診断ログも使う。

- ビルド版は正常で publish 版だけが `Microsoft.UI.Xaml.dll` の `0xc000027b` などで終了する場合、ビルドと publish の評価済みプロパティ、RID、パッケージ方式、ランタイム・リソースの配置、初期化、トリミングの差を調査する。非パッケージ自己完結を意図するのに `WindowsPackageType=None` または `WindowsAppSDKSelfContained=true` が欠落していた事例があるが、同じ例外の原因と断定しない。
- 非パッケージ自己完結を発行する例（x64、空の発行先）: `dotnet publish MyApp.csproj -c Release -r win-x64 --self-contained true -p:Platform=x64 -p:WindowsPackageType=None -p:WindowsAppSDKSelfContained=true -o <空の発行先>`。実際の用途に合わせてプロジェクト名・RID・出力先を変更し、既存の発行プロファイルと設定を確認する。Windows App SDK の自己完結と .NET の自己完結は別々の設定。発行した EXE をその発行先から起動し、ウィンドウと主要操作を確認する。実機やクリーンな対象環境での確認も必要に応じて行う。
- `runtimeconfig.json` の Windows App SDK フレームワーク項目の有無だけで成否を判定しない。`NETSDK1198` は指定された発行プロファイルが見つからない警告であり、そのプロファイルの設定が適用されていない可能性がある。意図した設定が別途適用されているか確認し、一律に無害とみなさない。

- `REGDB_E_CLASSNOTREG` や起動失敗では、配布方式、対象アーキテクチャ、必要なランタイムの配置・登録と初期化を確認する。Windows App SDK は既定でフレームワーク依存であり、ランタイムの存在だけで自己完結が無効になると決めつけない。既存の配布方式を維持する。自己完結が必要なアプリではアプリの `.csproj` に `<WindowsAppSDKSelfContained>true</WindowsAppSDKSelfContained>` を設定し、対象構成の出力に `Microsoft.WindowsAppRuntime.dll` など必要なファイルがあるかと、実際の起動を確認する。.NET 自体の自己完結は別途 publish の設定が必要。機能によって追加の依存関係もある。詳細は [Windows App SDK 自己完結配布](https://learn.microsoft.com/windows/apps/package-and-deploy/self-contained-deploy/deploy-self-contained-apps) を参照する。
- スクリーンショット取得が失敗した場合は、対話セッションで対象ウィンドウを開き、[capture-window.ps1](../scripts/capture-window.ps1) を試す。`PrintWindow` は環境や描画方式によって空白・不完全な画像になることがあるため、保存後に画像を目視確認し、失敗時は別の利用可能な画面キャプチャ手段を使う。保存した PNG はローカルで直接開く。画像を確認できなければ、UIA で確認した機能と、未確認の外観・DPI・テーマやタイトルバー操作を分けて報告する。
- WinUI のコントロールは一般に Win32 子ウィンドウとして列挙できない。[uia-click.ps1](../scripts/uia-click.ps1) で UI Automation ツリーのテキスト取得やボタンの Invoke を試す。`AutomationProperties.Name` が設定された要素の UIA Name は表示テキストと異なりうる。例えばカウント表示の TextBlock に固定の Name を付けると値を取得できない場合がある。識別には `AutomationProperties.AutomationId` を使い、必要な読み上げ情報を保ちながら、表示テキストをそのまま読ませるか値を含む名前に更新する。操作後はアプリの状態変化を確認する。

## WinUI 3 で迷いやすい点

- `SelectedIndex="0"` などの XAML 初期値が `InitializeComponent()` 中に `SelectionChanged` を発火させることがある。ハンドラーがまだ初期化されていない `x:Name` フィールドを参照すると `NullReferenceException` が発生する。初期値の設定とイベント購読は、参照先の準備ができてから行う。`combase.dll` や `0xC0000005` が記録された起動クラッシュも、例外のスタックから調べる。[XAML 初期化中のイベント発火](xaml-init-events.md) を参照する。

- アプリの名前空間と .NET の型名は衝突しうる。例えば `Stopwatch` 名前空間で時間計測型を使う場合は `global::System.Diagnostics.Stopwatch stopwatch = new();` のように型を明示する。
- UI 用の `DispatcherTimer` は `Microsoft.UI.Xaml.DispatcherTimer` を使う。WPF や UWP の API を WinUI 3 に移すときは、対象の Windows App SDK の API と名前空間を確認する。
- WinUI 3 の `TextBlock` に `FontVariant` はない。数字を等幅に揃える場合は、対応フォントで `Typography.NumeralAlignment="Tabular"` を使い、実際の表示を確認する。
- WinUI 3 の `WebView2` を使う場合は、[WebView2 の依存関係、初期化、ローカルコンテンツ](webview2.md) を参照する。
- WinUI 3 にコードエディタを埋め込む場合は、[Monaco Editor の組み込み](monaco-editor.md) を参照する。

