using System;
using System.Threading.Tasks;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Automation;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Input;
using Windows.ApplicationModel.DataTransfer;

namespace RibbonApp;

public sealed partial class MainWindow
{
    bool ribbonCollapsed;

    void InitializeRibbon()
    {
        RibbonTabs.SelectedItem = HomeTab;
        RibbonTabs.SelectionChanged += RibbonTabs_SelectionChanged;
        UpdateRibbon();
        UpdateEditCommands(false, false, false);
    }

    void RibbonTabs_SelectionChanged(SelectorBar sender, SelectorBarSelectionChangedEventArgs args)
    {
        // 折りたたみ中に別のタブを選んだら、操作が見えるように展開する。
        ribbonCollapsed = false;
        UpdateRibbon();
    }

    void RibbonToggle_Click(object sender, RoutedEventArgs e) => ToggleRibbon();

    void RibbonAccelerator_Invoked(KeyboardAccelerator sender, KeyboardAcceleratorInvokedEventArgs args)
    {
        args.Handled = true;
        ToggleRibbon();
    }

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

    void UpdateEditCommands(bool hasSelection, bool canUndo, bool canRedo)
    {
        CutButton.IsEnabled = hasSelection;
        CopyButton.IsEnabled = hasSelection;
        UndoButton.IsEnabled = canUndo;
        RedoButton.IsEnabled = canRedo;
    }

    async void Paste_Click(object sender, RoutedEventArgs e)
    {
        try
        {
            DataPackageView content = Clipboard.GetContent();
            if (content.Contains(StandardDataFormats.Text))
            {
                ReplaceEditorSelection(await content.GetTextAsync());
            }
        }
        catch (Exception ex)
        {
            SetStatus($"貼り付けできませんでした: {ex.Message}");
        }
    }

    async void Cut_Click(object sender, RoutedEventArgs e)
    {
        if (await CopySelectionAsync())
        {
            ReplaceEditorSelection("");
        }
    }

    async void Copy_Click(object sender, RoutedEventArgs e) => await CopySelectionAsync();

    async Task<bool> CopySelectionAsync()
    {
        try
        {
            DataPackage content = new();
            content.SetText(await ReadSelectedTextAsync());
            Clipboard.SetContent(content);
            return true;
        }
        catch (Exception ex)
        {
            SetStatus($"コピーできませんでした: {ex.Message}");
            return false;
        }
    }

    void Undo_Click(object sender, RoutedEventArgs e) => RunEditorCommand("undo");

    void Redo_Click(object sender, RoutedEventArgs e) => RunEditorCommand("redo");

    void SelectAll_Click(object sender, RoutedEventArgs e) => RunEditorCommand("selectAll");

    void Wrap_Click(object sender, RoutedEventArgs e) => SendEditorOptions();

    void Smaller_Click(object sender, RoutedEventArgs e) => ChangeFontSize(-2);

    void Larger_Click(object sender, RoutedEventArgs e) => ChangeFontSize(2);

    void ChangeFontSize(double delta)
    {
        const double minimum = 10;
        const double maximum = 40;

        editorFontSize = Math.Clamp(editorFontSize + delta, minimum, maximum);
        SmallerButton.IsEnabled = editorFontSize > minimum;
        LargerButton.IsEnabled = editorFontSize < maximum;
        SendEditorOptions();
        SetStatus($"文字サイズ {editorFontSize:0}");
    }

    async void RunShortcut(string? name)
    {
        switch (name)
        {
            case "new":
                await NewAsync();
                break;
            case "open":
                await OpenAsync();
                break;
            case "save":
                await SaveAsync();
                break;
            case "saveAs":
                await SaveAsAsync();
                break;
            case "toggleRibbon":
                ToggleRibbon();
                break;
        }
    }
}
