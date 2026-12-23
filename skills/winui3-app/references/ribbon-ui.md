# リボン UI

操作をタブとグループに分けて画面上部に並べる。WinUI 3 に標準のリボンコントロールはないため、`SelectorBar` と通常のボタンで作る。動く実装は [RibbonApp](../examples/RibbonApp/)。タブの構成と折りたたみは [Chlorella](https://github.com/Himeyama/Chlorella)、ボタンの形と大きさは [hpdf](https://github.com/Himeyama/hpdf) を基にしている。

## 使う場面

- 文書や画像などを編集し、操作がおおむね 10 個以上あって用途ごとに分けられるアプリに使う。
- 操作が数個なら `CommandBar` を 1 本置く。画面の切り替えが目的なら `NavigationView` を使う。リボンのタブで主コンテンツを切り替えない。

## 構成

| 行 | 高さ | 内容 |
| --- | --- | --- |
| 0 | `Auto` | タイトルバー。左に自動保存（任意）、タブ、折りたたみボタン。中央にファイル名（任意） |
| 1 | `Auto` | リボン本体。選択中のタブの操作だけを表示 |
| 2 | `*` | 主コンテンツ |
| 3 | `Auto` | ステータスバー |

- タブをタイトルバーに入れ、縦の領域を節約する。タブと標準ボタンの間に、ドラッグできる空きを残す。
- 起動時は最もよく使うタブ（多くは「ホーム」）を選ぶ。「ファイル」を左端に置く。
- タブを切り替えても本体の高さが変わらないよう、すべてのボタンを同じ高さにする。高さが変わると主コンテンツが上下に動く。
- タイトルバーをカスタマイズできない環境でも `AppTitleBar` を隠さない。テンプレートの `else` で `Collapsed` にするとタブごと消えるため、その処理を外す。

### タイトルバー

```xml
<TitleBar x:Name="AppTitleBar">
    <TitleBar.LeftHeader>
        <StackPanel x:Name="TitleBarCommands" Orientation="Horizontal" Margin="16,0,0,0">
            <SelectorBar x:Name="RibbonTabs" VerticalAlignment="Center">
                <SelectorBarItem x:Name="FileTab" Text="ファイル" />
                <SelectorBarItem x:Name="HomeTab" Text="ホーム" />
                <SelectorBarItem x:Name="ViewTab" Text="表示" />
            </SelectorBar>
            <Button x:Name="RibbonToggle" Style="{StaticResource TitleBarButtonStyle}"
                    VerticalAlignment="Center" Click="RibbonToggle_Click">
                <FontIcon x:Name="RibbonToggleIcon" FontSize="12" />
            </Button>
        </StackPanel>
    </TitleBar.LeftHeader>
</TitleBar>
```

`AppWindow.TitleBar.PreferredHeightOption = TitleBarHeightOption.Tall;` を設定し、最小化・最大化・閉じるボタンの高さを `TitleBar` に揃える。

タブが標準ボタンに重ならないよう、`OverlappedPresenter` の `PreferredMinimumWidth` に最小幅を設定する。値は物理ピクセルなので DPI の倍率を掛ける。

### 中央のファイル名

編集中のファイル名と未保存マークを出す場合は、ウィンドウの中央に置く。`TitleBar.Content` に入れると左の操作を除いた残りの中央になるため、同じ行に別の要素を重ねる。

```xml
<StackPanel x:Name="DocumentTitle" Orientation="Horizontal" Spacing="6"
            HorizontalAlignment="Left" VerticalAlignment="Center" IsHitTestVisible="False">
    <TextBlock x:Name="FileNameText" TextTrimming="CharacterEllipsis"
               Style="{ThemeResource CaptionTextBlockStyle}" />
    <TextBlock x:Name="UnsavedMark" Text="●" Visibility="Collapsed"
               Style="{ThemeResource CaptionTextBlockStyle}"
               AutomationProperties.Name="未保存の変更あり" />
</StackPanel>
```

位置は、タイトルバー、左の操作、ファイル名のどれかの幅が変わるたびに計算する。幅が足りないときは中央からずらし、左の操作と標準ボタンに重ねない。それでも入らない名前は省略表示する。計算は RibbonApp の `PositionDocumentTitle` を使う。

### ボタン

すべての操作を、上にアイコン、下に文字の同じ形にする。

| 項目 | 値 |
| --- | --- |
| 大きさ | 高さ 56、最小幅 56。文字が長ければ幅だけを広げる |
| アイコン | `FontIcon` の既定（20） |
| 文字 | 12。2～5 文字程度の短い操作名 |
| アイコンと文字の間隔 | 4 |
| ボタンの間隔 | 4 |
| 本体の余白 | 左右 8、上下 2 |

枠はどの状態でも表示しない。ホバーと押下は背景色で示す。

```xml
<Grid.Resources>
    <ResourceDictionary>
        <ResourceDictionary.ThemeDictionaries>
            <ResourceDictionary x:Key="Light">
                <StaticResource x:Key="ButtonBackgroundPointerOver" ResourceKey="SubtleFillColorSecondaryBrush" />
                <StaticResource x:Key="ButtonBackgroundPressed" ResourceKey="SubtleFillColorTertiaryBrush" />
                <StaticResource x:Key="ButtonBackgroundDisabled" ResourceKey="SubtleFillColorTransparentBrush" />
            </ResourceDictionary>
            <!-- Default（ダーク）にも同じ 3 つを書く。ToggleButton を使う場合は ToggleButton～ も加える。 -->
            <ResourceDictionary x:Key="HighContrast" />
        </ResourceDictionary.ThemeDictionaries>
        <Style x:Key="RibbonButtonStyle" TargetType="Button" BasedOn="{StaticResource DefaultButtonStyle}">
            <Setter Property="Background" Value="Transparent" />
            <Setter Property="BorderThickness" Value="0" />
            <Setter Property="MinWidth" Value="56" />
            <Setter Property="Height" Value="56" />
            <Setter Property="FontSize" Value="12" />
            <Setter Property="Padding" Value="4,2" />
            <Setter Property="AllowFocusOnInteraction" Value="False" />
        </Style>
    </ResourceDictionary>
</Grid.Resources>
```

- `Background="Transparent"` だけでは足りない。標準のテンプレートは、ホバー、押下、無効のときに別の背景に切り替える。無効時の背景も透明にしないと、使えないボタンだけ灰色の四角が残る。
- 独自の `ControlTemplate` は作らない。標準のフォーカス表示とハイコントラストの配色をそのまま使う。`HighContrast` は空にし、上書きしない。
- `AllowFocusOnInteraction="False"` により、マウスで押しても編集領域のフォーカスが残る。`Tab` キーでは移動できる。
- オン・オフの状態を持つ操作は、同じ寸法の `ToggleButton` にする。オンのときはアクセント色の背景になる。

### 本体

```xml
<Grid x:Name="RibbonHost" Grid.Row="1" MinHeight="60"
      Background="{ThemeResource LayerFillColorDefaultBrush}">
    <ScrollViewer x:Name="HomeRibbon" Visibility="Collapsed"
                  HorizontalScrollMode="Auto" HorizontalScrollBarVisibility="Auto"
                  VerticalScrollMode="Disabled" VerticalScrollBarVisibility="Disabled">
        <StackPanel Orientation="Horizontal" Padding="8,2" Spacing="4">
            <Button x:Name="CutButton" Style="{StaticResource RibbonButtonStyle}" Click="Cut_Click"
                    AutomationProperties.Name="切り取り" ToolTipService.ToolTip="切り取り (Ctrl+X)">
                <StackPanel Spacing="4">
                    <FontIcon Glyph="&#xE8C6;" />
                    <TextBlock Text="切り取り" HorizontalAlignment="Center" />
                </StackPanel>
            </Button>
            <Border Width="1" Margin="4,8" Background="{ThemeResource DividerStrokeColorDefaultBrush}" />
            <!-- 次のグループ -->
        </StackPanel>
    </ScrollViewer>
    <!-- 他のタブの ScrollViewer を重ねる -->
</Grid>
```

- 関連する操作を隣り合わせ、グループの間に縦線を入れる。グループ名は表示しない。
- 幅が足りないときは、本体だけを横にスクロールする。
- 今は使えない操作は隠さず `IsEnabled="False"` にする。位置を変えない。
- 種類を選ぶ操作は、`DropDownButton` や `ComboBox` にする。
## 動作

`x:Name` の準備が済んでから、イベントを購読して最初のタブを選ぶ。XAML の `IsSelected` と `SelectionChanged` を併用すると、初期化中にイベントが発生する（[詳細](xaml-init-events.md)）。

```csharp
bool ribbonCollapsed;

void InitializeRibbon()
{
    RibbonTabs.SelectedItem = HomeTab;
    RibbonTabs.SelectionChanged += RibbonTabs_SelectionChanged;
    UpdateRibbon();
}

void RibbonTabs_SelectionChanged(SelectorBar sender, SelectorBarSelectionChangedEventArgs args)
{
    // 折りたたみ中に別のタブを選んだら、操作が見えるように展開する。
    ribbonCollapsed = false;
    UpdateRibbon();
}

void RibbonToggle_Click(object sender, RoutedEventArgs e) => ToggleRibbon();

void ToggleRibbon()
{
    ribbonCollapsed = !ribbonCollapsed;
    UpdateRibbon();
}

void UpdateRibbon()
{
    RibbonHost.Visibility = ribbonCollapsed ? Visibility.Collapsed : Visibility.Visible;
    ShowRibbon(FileRibbon, FileTab);
    ShowRibbon(HomeRibbon, HomeTab);
    ShowRibbon(ViewRibbon, ViewTab);

    string label = ribbonCollapsed ? "リボンを展開" : "リボンを折りたたむ";
    RibbonToggleIcon.Glyph = ribbonCollapsed ? "\uE70D" : "\uE70E";
    AutomationProperties.SetName(RibbonToggle, label);
    ToolTipService.SetToolTip(RibbonToggle, $"{label} (Ctrl+F1)");
}

void ShowRibbon(UIElement panel, SelectorBarItem tab) =>
    panel.Visibility = RibbonTabs.SelectedItem == tab ? Visibility.Visible : Visibility.Collapsed;
```

### ショートカット

`KeyboardAccelerator` はリボンのボタンではなくルートの `Grid` に付ける。非表示のタブにあるボタンのショートカットは動かない。`KeyboardAcceleratorPlacementMode="Hidden"` を付け、画面全体にショートカットのツールチップが出ないようにする。キーはボタンのツールチップに書く。`Ctrl+F1` でリボンを折りたたむ。

```xml
<Grid KeyboardAcceleratorPlacementMode="Hidden">
    <Grid.KeyboardAccelerators>
        <KeyboardAccelerator Key="S" Modifiers="Control" Invoked="SaveAccelerator_Invoked" />
        <KeyboardAccelerator Key="F1" Modifiers="Control" Invoked="RibbonAccelerator_Invoked" />
    </Grid.KeyboardAccelerators>
```

ハンドラーでは `args.Handled = true` にする。コピーなど、入力欄が標準で処理するキーは登録しない。

主コンテンツが WebView2（Monaco など）の場合は、その中にフォーカスがある間のキーを JavaScript でも受け取り、同じ処理へ転送する（[長文エディターの構成](monaco-editor.md#長文エディターの構成)）。

### 選択に応じて現れるタブ

図形など特定の対象を選んだときだけ使うタブは、右端に置いて `Visibility` で切り替える。対象の選択が解除されたら、タブを隠す前に常設のタブへ選択を戻す。戻さないと、本体が空のまま残る。選んだだけで勝手にそのタブへ移らない。RibbonApp にはこの機能がないので、実装は Chlorella の `ShapeTab` を参照する。

## 確認

- すべてのタブをマウスのクリックで切り替えられ、タイトルバーの空きでウィンドウを動かせる。
- タブを切り替えても主コンテンツの位置が変わらない。
- 折りたたみ、展開、折りたたみ中のタブ選択、`Ctrl+F1` が動く。
- ボタンの枠がどの状態でも出ない。ホバーと押下で背景色が変わる。
- ボタンを押した後も、編集領域の選択範囲とフォーカスが残る。
- 別のタブを表示していてもショートカットが動く。
- 最小幅でもタブ、ファイル名、標準ボタンが重ならず、すべての操作に到達できる。
- 各ボタンに読み上げ用の名前とツールチップがある。明暗テーマで状態を見分けられる。
