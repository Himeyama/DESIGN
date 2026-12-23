# 自動保存スイッチ

ファイルを編集するアプリに、タイトルバーの「自動保存」スイッチ、未保存マーク、遅延保存を付ける。動く実装は [RibbonApp](../examples/RibbonApp/) の `MainWindow.AutoSave.cs` と `MainWindow.Files.cs`。設計は [Chlorella](https://github.com/Himeyama/Chlorella) の自動保存を基にしている。

設定画面のように変更を即時に確定する画面や、保存先のファイルを持たないアプリには付けない。

## 動作の決まり

| 場面 | 動作 |
| --- | --- |
| 起動、新規作成、別のファイルを開く | オフ。スイッチは開いている文書だけに効く |
| 保存先がない状態でオンにする | 「名前を付けて保存」を開く。キャンセルや失敗ならオフに戻す |
| 未保存の変更がある状態でオンにする | 保存を予約する |
| オンの間に編集する | 最初の変更から 5 秒後に保存する。編集が続いても延長しない |
| 保存中にさらに編集する | 未保存のままにし、次の保存を予約する |
| 自動保存に失敗する | オフにし、理由をステータスバーに出す。未保存マークは残す |
| ファイルが外部で変更・削除された | 上書きせず、失敗と同じ扱いにする |
| オフにする | 予約を取り消す。変更は破棄しない |
| 閉じる、新規作成、別のファイルを開く | 未保存なら、オンのときは保存してから進む。オフのときは確認する。保存に失敗したら進まない |

- 手動の保存は残す。`Ctrl+S` はスイッチの状態に関係なく保存する。
- 成功の通知は短くステータスバーに出す。ダイアログは使わない。
- 失敗してもオンのままにすると、保存されていると誤解される。必ずオフに戻す。

## スイッチと未保存マーク

タイトルバーの左端の `TitleBar.LeftHeader` に、ラベル、スイッチ、（あれば）リボンのタブの順に並べる。ファイル名と未保存マークは中央に置く（[配置の方法](ribbon-ui.md#中央のファイル名)）。

```xml
<TextBlock x:Name="AutoSaveLabel" Text="自動保存"
           Style="{ThemeResource CaptionTextBlockStyle}" VerticalAlignment="Center" />
<ToggleSwitch x:Name="AutoSaveToggle" MinWidth="0" Width="40"
              OnContent="" OffContent="" VerticalAlignment="Center"
              Toggled="AutoSaveToggle_Toggled"
              AutomationProperties.LabeledBy="{x:Bind AutoSaveLabel}" />
```

- `ToggleSwitch` の既定の `MinWidth` は広いので `0` にする。オン・オフの文字を消す代わりに、ラベルは常に表示する。
- アイコンの `ToggleButton` やチェックボックスで代用しない。すぐに効くオン・オフの設定なのでスイッチを使う。
- ファイル名は「タイトルバーにタイトルを表示しない」既定の例外とする。アプリ名ではなく、編集中の文書と未保存の状態を示すため。
- 未保存は `●` で示し、読み上げ用の名前にも「未保存の変更あり」を含める。

## 実装

主な状態は、保存先、未保存か、変更番号、文書番号。変更番号は保存中に加わった編集を、文書番号は保存中の文書の切り替えを見分けるために使う。文書番号は、新規作成と読み込みのたびに 1 つ増やす。

```csharp
readonly DispatcherTimer autoSaveTimer = new() { Interval = TimeSpan.FromSeconds(5) };
readonly SemaphoreSlim saveGate = new(1, 1);
string? savedPath;
DateTime savedWriteTime;
long changeVersion;
int documentId;
bool isDirty;

void MarkChanged()
{
    changeVersion++;
    SetDirty(true);
    ScheduleAutoSave();
}

void ScheduleAutoSave()
{
    // 動いているタイマーを延長しない。入力し続けても一定時間で保存する。
    if (AutoSaveToggle.IsOn && savedPath is not null && !autoSaveTimer.IsEnabled)
    {
        autoSaveTimer.Start();
    }
}

async void AutoSaveTimer_Tick(object? sender, object e)
{
    autoSaveTimer.Stop();
    if (AutoSaveToggle.IsOn && isDirty && savedPath is not null)
    {
        await TryAutoSaveAsync();
    }
}

async Task<bool> TryAutoSaveAsync()
{
    try
    {
        if (savedPath is null) return false;
        await WriteDocumentAsync(savedPath, overwriteExternalChange: false);
        SetStatus("自動保存しました");
        return true;
    }
    catch (Exception ex)
    {
        AutoSaveToggle.IsOn = false;
        SetStatus($"自動保存できませんでした: {ex.Message}");
        return false;
    }
}
```

保存処理は手動と自動で共有し、`SemaphoreSlim` で 1 つずつ実行する。順番を待った後に内容と変更番号を取り、書き終えたときに番号が同じ場合だけ未保存を解除する。

```csharp
async Task WriteDocumentAsync(string path, bool overwriteExternalChange)
{
    int savingDocumentId = documentId;
    await saveGate.WaitAsync();
    try
    {
        // 順番を待つ間に別の文書へ切り替わっていたら、その内容を元のパスへ書かない。
        if (documentId != savingDocumentId) return;
        if (!overwriteExternalChange && File.GetLastWriteTimeUtc(path) != savedWriteTime)
        {
            throw new IOException("ファイルが他のアプリで変更または削除されています。");
        }

        long version = changeVersion;
        byte[] content = EncodeDocument();
        DateTime writeTime = await Task.Run(() => ReplaceFile(path, content));

        // 保存中に別の文書へ切り替わった場合、新しい文書の状態に触れない。
        if (documentId != savingDocumentId) return;
        savedPath = path;
        savedWriteTime = writeTime;
        if (changeVersion == version) SetDirty(false);
        else ScheduleAutoSave();
    }
    finally
    {
        saveGate.Release();
    }
}

static DateTime ReplaceFile(string path, byte[] content)
{
    string temporary = $"{path}.{Guid.NewGuid():N}.tmp";
    try
    {
        File.WriteAllBytes(temporary, content);
        if (File.Exists(path)) File.Replace(temporary, path, null);
        else File.Move(temporary, path);
        return File.GetLastWriteTimeUtc(path);
    }
    finally
    {
        File.Delete(temporary);
    }
}
```

- 元のファイルへ直接書かない。途中で失敗すると文書が壊れるため、同じフォルダーの一時ファイルに書いてから置き換える。
- 編集内容は UI スレッドで取り出し、書き込みだけを別スレッドで行う。
- 入力の確定待ちなどで保存を見送る場合は、その場で `ScheduleAutoSave()` を呼び直す。予約し直さないと、次の編集まで保存されない。

スイッチの切り替え:

```csharp
async void AutoSaveToggle_Toggled(object sender, RoutedEventArgs e)
{
    if (!AutoSaveToggle.IsOn)
    {
        autoSaveTimer.Stop();
        return;
    }

    if (savedPath is null && !await SaveAsAsync())
    {
        AutoSaveToggle.IsOn = false;
        return;
    }

    if (isDirty) ScheduleAutoSave();
}
```

`SaveAsAsync` は中で例外を処理し、保存できたかどうかを返す。`async void` のハンドラーから例外を漏らすとアプリが終了する。

### 変更の検出

`TextBox.TextChanged` は `Text` の代入より後に非同期で発生する。読み込み中フラグを代入の前後で切り替えても、読み込みを編集と誤判定する。直前に把握した内容と比べる。

```csharp
void Editor_TextChanged(object sender, TextChangedEventArgs e)
{
    if (Editor.Text == knownText) return;
    knownText = Editor.Text;
    MarkChanged();
}
```

読み込み時は `Editor.Text` に代入した直後に `knownText = Editor.Text` とする。`TextBox` は改行を `\r` に変えるので、読み込んだ文字列とは比べない。保存時は元の改行と BOM の有無に戻す。

### 閉じる前の保存

`AppWindow.Closing` は `await` を待たない。最初の `await` より前に `args.Cancel = true` とし、保存や確認が済んでから閉じ直す。

```csharp
async void AppWindow_Closing(AppWindow sender, AppWindowClosingEventArgs args)
{
    if (closeConfirmed || !isDirty) return;
    args.Cancel = true;
    if (await ConfirmLeaveAsync())
    {
        closeConfirmed = true;
        Close();
    }
}
```

`ConfirmLeaveAsync` は、自動保存がオンなら `TryAutoSaveAsync` を実行し、オフなら「保存」「保存しない」「キャンセル」を出す。保存に失敗した場合は `false` を返す。`ContentDialog` は同時に 1 つしか開けないので、表示中に再び呼ばれた場合も `false` を返す。

## 確認

- 保存先がない状態でオンにし、キャンセルするとオフに戻る。
- オンにして編集すると未保存マークが付き、約 5 秒後にファイルが更新されてマークが消える。
- 入力を続けても 5 秒ごとに保存される。
- 読み取り専用にするか外部で書き換えると、スイッチがオフになり、理由とマークが残り、外部の内容は上書きされない。
- オンのまま編集直後に閉じると、内容が保存されている。オフなら確認が出る。
- ファイルを開いただけでは未保存にならない。改行と文字コードが変わらない。
- 保存先に `.tmp` ファイルが残らない。
