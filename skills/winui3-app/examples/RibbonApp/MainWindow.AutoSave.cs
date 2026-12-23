using System;
using System.Threading.Tasks;
using Microsoft.UI.Xaml;

namespace RibbonApp;

public sealed partial class MainWindow
{
    readonly DispatcherTimer autoSaveTimer = new() { Interval = TimeSpan.FromSeconds(5) };

    void InitializeAutoSave()
    {
        autoSaveTimer.Tick += AutoSaveTimer_Tick;
        Closed += (sender, args) => autoSaveTimer.Stop();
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
            if (savedPath is null)
            {
                return false;
            }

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

        if (isDirty)
        {
            ScheduleAutoSave();
        }
    }
}
