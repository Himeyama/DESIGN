using System;
using System.IO;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Input;
using Windows.Storage;
using Windows.Storage.Pickers;
using WinRT.Interop;

namespace RibbonApp;

public sealed partial class MainWindow
{
    const string DefaultFileName = "無題.txt";

    readonly SemaphoreSlim saveGate = new(1, 1);
    string? savedPath;
    DateTime savedWriteTime;
    bool hasByteOrderMark;
    bool isDirty;
    bool dialogOpen;
    bool closeConfirmed;

    void InitializeFiles()
    {
        AppWindow.Closing += AppWindow_Closing;
        SetDocument(null, "");
    }

    void UpdateDirty()
    {
        SetDirty(editorVersion != savedVersion);
        if (isDirty)
        {
            ScheduleAutoSave();
        }
    }

    void SetDirty(bool value)
    {
        isDirty = value;
        FileNameText.Text = savedPath is null ? DefaultFileName : Path.GetFileName(savedPath);
        UnsavedMark.Visibility = value ? Visibility.Visible : Visibility.Collapsed;
    }

    void SetDocument(string? path, string text)
    {
        savedPath = path;
        AutoSaveToggle.IsOn = false;
        SetEditorDocument(text);
        SetDirty(false);
        UpdateEditCommands(false, false, false);
    }

    async Task<bool> OpenDocumentAsync(string path)
    {
        try
        {
            DateTime writeTime = File.GetLastWriteTimeUtc(path);
            byte[] content = await File.ReadAllBytesAsync(path);
            byte[] mark = Encoding.UTF8.GetPreamble();
            bool marked = content.AsSpan().StartsWith(mark);

            // UTF-8 として読めないファイルは例外にし、壊れた内容で上書きしない。
            UTF8Encoding strict = new(encoderShouldEmitUTF8Identifier: false, throwOnInvalidBytes: true);
            string text = strict.GetString(content.AsSpan(marked ? mark.Length : 0));

            SetDocument(path, text);
            hasByteOrderMark = marked;
            savedWriteTime = writeTime;
            SetStatus("開きました");
            return true;
        }
        catch (Exception ex)
        {
            SetStatus($"開けませんでした: {ex.Message}");
            return false;
        }
    }

    byte[] EncodeDocument(string text)
    {
        // 改行は Monaco が読み込み時の種類を保つ。
        byte[] body = Encoding.UTF8.GetBytes(text);
        return hasByteOrderMark ? [.. Encoding.UTF8.GetPreamble(), .. body] : body;
    }

    async Task WriteDocumentAsync(string path, bool overwriteExternalChange)
    {
        int savingDocumentId = documentId;
        await saveGate.WaitAsync();
        try
        {
            // 順番を待つ間に別の文書へ切り替わっていたら、その内容を元のパスへ書かない。
            if (documentId != savingDocumentId)
            {
                return;
            }

            EditorDocument document = await ReadEditorDocumentAsync();
            if (!overwriteExternalChange && HasExternalChange(path))
            {
                throw new IOException("ファイルが他のアプリで変更または削除されています。");
            }

            byte[] content = EncodeDocument(document.Text);
            DateTime writeTime = await Task.Run(() => ReplaceFile(path, content));
            if (documentId != savingDocumentId)
            {
                return;
            }

            savedPath = path;
            savedWriteTime = writeTime;
            savedVersion = document.Version;
            UpdateDirty();
        }
        finally
        {
            saveGate.Release();
        }
    }

    bool HasExternalChange(string path) => File.GetLastWriteTimeUtc(path) != savedWriteTime;

    static DateTime ReplaceFile(string path, byte[] content)
    {
        string temporary = $"{path}.{Guid.NewGuid():N}.tmp";
        try
        {
            File.WriteAllBytes(temporary, content);
            if (File.Exists(path))
            {
                File.Replace(temporary, path, null);
            }
            else
            {
                File.Move(temporary, path);
            }

            return File.GetLastWriteTimeUtc(path);
        }
        finally
        {
            File.Delete(temporary);
        }
    }

    async Task<bool> SaveAsync()
    {
        if (savedPath is null)
        {
            return await SaveAsAsync();
        }

        try
        {
            string path = savedPath;
            if (HasExternalChange(path))
            {
                ContentDialogResult answer = await ShowDialogAsync(
                    "ファイルを上書きしますか？", "開いた後に、他のアプリで変更または削除されています。", "上書き保存", null);
                if (answer != ContentDialogResult.Primary)
                {
                    return false;
                }
            }

            await WriteDocumentAsync(path, overwriteExternalChange: true);
            SetStatus("保存しました");
            return true;
        }
        catch (Exception ex)
        {
            SetStatus($"保存できませんでした: {ex.Message}");
            return false;
        }
    }

    async Task<bool> SaveAsAsync()
    {
        try
        {
            FileSavePicker picker = new()
            {
                SuggestedFileName = savedPath is null ? DefaultFileName : Path.GetFileName(savedPath)
            };
            picker.FileTypeChoices.Add("テキスト", [".txt"]);
            InitializeWithWindow.Initialize(picker, WindowNative.GetWindowHandle(this));
            StorageFile? file = await picker.PickSaveFileAsync();
            if (file is null)
            {
                return false;
            }

            await WriteDocumentAsync(file.Path, overwriteExternalChange: true);
            SetStatus("保存しました");
            return true;
        }
        catch (Exception ex)
        {
            SetStatus($"保存できませんでした: {ex.Message}");
            return false;
        }
    }

    async Task OpenAsync()
    {
        try
        {
            if (!await ConfirmLeaveAsync())
            {
                return;
            }

            FileOpenPicker picker = new();
            picker.FileTypeFilter.Add(".txt");
            picker.FileTypeFilter.Add("*");
            InitializeWithWindow.Initialize(picker, WindowNative.GetWindowHandle(this));
            StorageFile? file = await picker.PickSingleFileAsync();
            if (file is not null)
            {
                await OpenDocumentAsync(file.Path);
            }
        }
        catch (Exception ex)
        {
            SetStatus($"開けませんでした: {ex.Message}");
        }
    }

    async Task NewAsync()
    {
        if (!await ConfirmLeaveAsync())
        {
            return;
        }

        SetDocument(null, "");
        hasByteOrderMark = false;
        SetStatus("準備完了");
    }

    async Task<bool> ConfirmLeaveAsync()
    {
        if (!isDirty)
        {
            return true;
        }

        if (AutoSaveToggle.IsOn)
        {
            return await TryAutoSaveAsync() && !isDirty;
        }

        ContentDialogResult answer = await ShowDialogAsync(
            "変更を保存しますか？", FileNameText.Text, "保存", "保存しない");
        return answer switch
        {
            ContentDialogResult.Primary => await SaveAsync() && !isDirty,
            ContentDialogResult.Secondary => true,
            _ => false
        };
    }

    async Task<ContentDialogResult> ShowDialogAsync(string title, string content, string primary, string? secondary)
    {
        // ContentDialog は同時に 1 つしか開けない。
        if (dialogOpen)
        {
            return ContentDialogResult.None;
        }

        dialogOpen = true;
        try
        {
            ContentDialog dialog = new()
            {
                XamlRoot = Content.XamlRoot,
                Title = title,
                Content = content,
                PrimaryButtonText = primary,
                SecondaryButtonText = secondary ?? "",
                CloseButtonText = "キャンセル",
                DefaultButton = ContentDialogButton.Primary
            };
            return await dialog.ShowAsync();
        }
        finally
        {
            dialogOpen = false;
        }
    }

    async void AppWindow_Closing(AppWindow sender, AppWindowClosingEventArgs args)
    {
        if (closeConfirmed || !isDirty)
        {
            return;
        }

        // Closing は await を待たないため、先に閉じる操作を取り消す。
        args.Cancel = true;
        if (await ConfirmLeaveAsync())
        {
            closeConfirmed = true;
            Close();
        }
    }

    async void New_Click(object sender, RoutedEventArgs e) => await NewAsync();

    async void Open_Click(object sender, RoutedEventArgs e) => await OpenAsync();

    async void Save_Click(object sender, RoutedEventArgs e) => await SaveAsync();

    async void SaveAs_Click(object sender, RoutedEventArgs e) => await SaveAsAsync();

    async void NewAccelerator_Invoked(KeyboardAccelerator sender, KeyboardAcceleratorInvokedEventArgs args)
    {
        args.Handled = true;
        await NewAsync();
    }

    async void OpenAccelerator_Invoked(KeyboardAccelerator sender, KeyboardAcceleratorInvokedEventArgs args)
    {
        args.Handled = true;
        await OpenAsync();
    }

    async void SaveAccelerator_Invoked(KeyboardAccelerator sender, KeyboardAcceleratorInvokedEventArgs args)
    {
        args.Handled = true;
        await SaveAsync();
    }

    async void SaveAsAccelerator_Invoked(KeyboardAccelerator sender, KeyboardAcceleratorInvokedEventArgs args)
    {
        args.Handled = true;
        await SaveAsAsync();
    }
}
