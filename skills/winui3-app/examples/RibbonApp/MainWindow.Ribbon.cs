using System;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Automation;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Input;

namespace RibbonApp;

public sealed partial class MainWindow
{
    bool ribbonCollapsed;

    void InitializeRibbon()
    {
        RibbonTabs.SelectedItem = HomeTab;
        RibbonTabs.SelectionChanged += RibbonTabs_SelectionChanged;
        UpdateRibbon();
        UpdateEditCommands();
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

    void UpdateEditCommands()
    {
        bool hasSelection = Editor.SelectionLength > 0;
        CutButton.IsEnabled = hasSelection;
        CopyButton.IsEnabled = hasSelection;
        UndoButton.IsEnabled = Editor.CanUndo;
        RedoButton.IsEnabled = Editor.CanRedo;
    }

    void Editor_SelectionChanged(object sender, RoutedEventArgs e) => UpdateEditCommands();

    void Paste_Click(object sender, RoutedEventArgs e) => Editor.PasteFromClipboard();

    void Cut_Click(object sender, RoutedEventArgs e) => Editor.CutSelectionToClipboard();

    void Copy_Click(object sender, RoutedEventArgs e) => Editor.CopySelectionToClipboard();

    void Undo_Click(object sender, RoutedEventArgs e) => Editor.Undo();

    void Redo_Click(object sender, RoutedEventArgs e) => Editor.Redo();

    void SelectAll_Click(object sender, RoutedEventArgs e)
    {
        Editor.Focus(FocusState.Programmatic);
        Editor.SelectAll();
    }

    void Wrap_Click(object sender, RoutedEventArgs e) =>
        Editor.TextWrapping = WrapToggle.IsChecked == true ? TextWrapping.Wrap : TextWrapping.NoWrap;

    void Smaller_Click(object sender, RoutedEventArgs e) => ChangeFontSize(-2);

    void Larger_Click(object sender, RoutedEventArgs e) => ChangeFontSize(2);

    void ChangeFontSize(double delta)
    {
        const double minimum = 10;
        const double maximum = 40;

        Editor.FontSize = Math.Clamp(Editor.FontSize + delta, minimum, maximum);
        SmallerButton.IsEnabled = Editor.FontSize > minimum;
        LargerButton.IsEnabled = Editor.FontSize < maximum;
        SetStatus($"文字サイズ {Editor.FontSize:0}");
    }
}
