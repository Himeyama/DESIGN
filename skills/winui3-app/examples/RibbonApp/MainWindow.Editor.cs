using System;
using System.IO;
using System.Text.Json;
using System.Threading.Tasks;
using Microsoft.UI.Xaml;
using Microsoft.Web.WebView2.Core;

namespace RibbonApp;

public sealed partial class MainWindow
{
    const string EditorUrl = "https://editor.example/index.html";

    CoreWebView2? editorCore;
    bool editorReady;
    bool windowClosed;
    string? pendingText;
    int documentId;
    long editorRevision;
    long editorVersion;
    long savedVersion;

    // Windows での Monaco の既定値。拡大と縮小の起点にする。
    double editorFontSize = 14;

    sealed record EditorDocument(string Text, long Version);

    void InitializeEditor()
    {
        EditorView.Loaded += EditorView_Loaded;
        Closed += Editor_WindowClosed;
        RootGrid.ActualThemeChanged += (sender, args) => SendEditorOptions();
    }

    async void EditorView_Loaded(object sender, RoutedEventArgs e)
    {
        EditorView.Loaded -= EditorView_Loaded;
        try
        {
            // 既定の保存先は EXE の隣。インストール先に書き込めない場合があるため、ユーザー領域を使う。
            string userData = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "RibbonApp", "WebView2");
            CoreWebView2Environment environment = await CoreWebView2Environment.CreateWithOptionsAsync(
                null, userData, new CoreWebView2EnvironmentOptions());
            await EditorView.EnsureCoreWebView2Async(environment);
            if (windowClosed)
            {
                return;
            }

            editorCore = EditorView.CoreWebView2;

            // 再読み込みすると本文が失われるため、ブラウザーのキーとメニューを無効にする。
            editorCore.Settings.AreBrowserAcceleratorKeysEnabled = false;
            editorCore.Settings.AreDefaultContextMenusEnabled = false;
            editorCore.Settings.IsZoomControlEnabled = false;
            editorCore.Settings.IsStatusBarEnabled = false;
            editorCore.SetVirtualHostNameToFolderMapping(
                "editor.example", Path.Combine(AppContext.BaseDirectory, "Web"), CoreWebView2HostResourceAccessKind.Deny);
            editorCore.NavigationStarting += (core, args) => args.Cancel = editorReady || args.Uri != EditorUrl;
            editorCore.NewWindowRequested += (core, args) => args.Handled = true;
            editorCore.NavigationCompleted += Editor_NavigationCompleted;
            editorCore.WebMessageReceived += Editor_WebMessageReceived;
            editorCore.ProcessFailed += Editor_ProcessFailed;
            editorCore.Navigate(EditorUrl);
        }
        catch (Exception ex)
        {
            if (!windowClosed)
            {
                SetStatus($"エディターを開始できませんでした: {ex.Message}");
            }
        }
    }

    void Editor_NavigationCompleted(CoreWebView2 sender, CoreWebView2NavigationCompletedEventArgs args)
    {
        if (!args.IsSuccess && !editorReady)
        {
            SetStatus($"エディターを読み込めませんでした: {args.WebErrorStatus}");
        }
    }

    void Editor_ProcessFailed(CoreWebView2 sender, CoreWebView2ProcessFailedEventArgs args)
    {
        // GPU などの補助プロセスは自動で復旧する。本文を持つプロセスの終了だけを扱う。
        if (args.ProcessFailedKind is not (CoreWebView2ProcessFailedKind.BrowserProcessExited
            or CoreWebView2ProcessFailedKind.RenderProcessExited))
        {
            return;
        }

        editorReady = false;
        AutoSaveToggle.IsOn = false;
        UpdateEditCommands(false, false, false);
        SetStatus("エディターが停止しました。アプリを開き直してください");
    }

    void Editor_WebMessageReceived(CoreWebView2 sender, CoreWebView2WebMessageReceivedEventArgs args)
    {
        if (args.Source != EditorUrl)
        {
            return;
        }

        using JsonDocument message = JsonDocument.Parse(args.WebMessageAsJson);
        JsonElement root = message.RootElement;
        switch (root.GetProperty("type").GetString())
        {
            case "ready":
                editorReady = true;
                SendEditorOptions();
                SendPendingDocument();
                break;
            case "opened":
                ApplyEditorState(root, opened: true);
                break;
            case "state":
                ApplyEditorState(root);
                break;
            case "shortcut":
                RunShortcut(root.GetProperty("name").GetString());
                break;
        }
    }

    void ApplyEditorState(JsonElement state, bool opened = false)
    {
        // 切り替え前の文書や、順番が前後した古い通知を無視する。
        long revision = state.GetProperty("revision").GetInt64();
        if (state.GetProperty("documentId").GetInt32() != documentId || (!opened && revision < editorRevision))
        {
            return;
        }

        editorRevision = revision;
        editorVersion = state.GetProperty("version").GetInt64();
        if (opened)
        {
            savedVersion = editorVersion;
        }

        UpdateDirty();
        UpdateEditCommands(
            state.GetProperty("hasSelection").GetBoolean(),
            state.GetProperty("canUndo").GetBoolean(),
            state.GetProperty("canRedo").GetBoolean());
    }

    void SetEditorDocument(string text)
    {
        documentId++;
        pendingText = text;
        SendPendingDocument();
    }

    void SendPendingDocument()
    {
        if (editorReady && pendingText is not null)
        {
            PostToEditor(new { type = "setDocument", documentId, text = pendingText });
            pendingText = null;
        }
    }

    void SendEditorOptions() => PostToEditor(new
    {
        type = "setOptions",
        fontSize = editorFontSize,
        wordWrap = WrapToggle.IsChecked == true,
        dark = RootGrid.ActualTheme == ElementTheme.Dark
    });

    void RunEditorCommand(string name)
    {
        EditorView.Focus(FocusState.Programmatic);
        PostToEditor(new { type = "command", name });
    }

    void ReplaceEditorSelection(string text)
    {
        EditorView.Focus(FocusState.Programmatic);
        PostToEditor(new { type = "replaceSelection", text });
    }

    void PostToEditor(object message)
    {
        if (editorReady)
        {
            editorCore?.PostWebMessageAsJson(JsonSerializer.Serialize(message));
        }
    }

    async Task<EditorDocument> ReadEditorDocumentAsync()
    {
        using JsonDocument result = JsonDocument.Parse(await RunEditorScriptAsync("host.getDocument()"));
        JsonElement root = result.RootElement;

        // 取り出せなかった内容を空の文書として保存しない。
        if (root.ValueKind != JsonValueKind.Object || root.GetProperty("documentId").GetInt32() != documentId)
        {
            throw new InvalidOperationException("本文を取得できませんでした。");
        }

        ApplyEditorState(root);
        string text = root.GetProperty("text").GetString() ?? throw new InvalidOperationException("本文を取得できませんでした。");
        return new EditorDocument(text, root.GetProperty("version").GetInt64());
    }

    async Task<string> ReadSelectedTextAsync() =>
        JsonSerializer.Deserialize<string>(await RunEditorScriptAsync("host.getSelectedText()")) ?? "";

    async Task<string> RunEditorScriptAsync(string script)
    {
        if (!editorReady || editorCore is null)
        {
            throw new InvalidOperationException("エディターを使用できません。");
        }

        return await editorCore.ExecuteScriptAsync(script);
    }

    void Editor_WindowClosed(object sender, WindowEventArgs args)
    {
        windowClosed = true;
        editorReady = false;
        editorCore = null;
        EditorView.Close();
    }
}
