using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;
using Windows.Foundation;
using Windows.Graphics;
using WinRT.Interop;

namespace RibbonApp;

public sealed partial class MainWindow : Window
{
    public MainWindow()
    {
        InitializeComponent();
        if (AppWindowTitleBar.IsCustomizationSupported())
        {
            ExtendsContentIntoTitleBar = true;
            SetTitleBar(AppTitleBar);
            AppWindow.TitleBar.PreferredHeightOption = TitleBarHeightOption.Tall;
        }

        // タイトルバーをカスタマイズできない環境でも、リボンのタブを含む AppTitleBar は表示する。
        SetAppIcon();
        SetInitialWindowSize();
        SetStatus("準備完了");
        InitializeDocumentTitle();
        InitializeRibbon();
        InitializeAutoSave();
        InitializeEditor();
        InitializeFiles();
        _ = OpenStartupFileAsync();
    }

    async Task OpenStartupFileAsync()
    {
        string[] arguments = Environment.GetCommandLineArgs();
        if (arguments.Length > 1)
        {
            await OpenDocumentAsync(Path.GetFullPath(arguments[1]));
        }
    }

    void InitializeDocumentTitle()
    {
        AppTitleBar.SizeChanged += (sender, args) => PositionDocumentTitle();
        TitleBarCommands.SizeChanged += (sender, args) => PositionDocumentTitle();
        DocumentTitle.SizeChanged += (sender, args) => PositionDocumentTitle();
    }

    void PositionDocumentTitle()
    {
        const double gap = 16;
        const double markWidth = 20;
        const double maximumNameWidth = 240;

        if (AppTitleBar.XamlRoot is null)
        {
            return;
        }

        // ウィンドウの中央に置く。幅が足りないときは、左の操作に重ならない位置までずらす。
        double commandsRight = TitleBarCommands.TransformToVisual(AppTitleBar)
            .TransformPoint(new Point(TitleBarCommands.ActualWidth, 0)).X;
        double captionButtons = ExtendsContentIntoTitleBar
            ? AppWindow.TitleBar.RightInset / AppTitleBar.XamlRoot.RasterizationScale
            : 0;
        double left = commandsRight + gap;
        double right = AppTitleBar.ActualWidth - captionButtons - gap;
        FileNameText.MaxWidth = Math.Clamp(right - left - markWidth, 0, maximumNameWidth);

        double centered = (AppTitleBar.ActualWidth - DocumentTitle.ActualWidth) / 2;
        double x = Math.Max(left, Math.Min(centered, right - DocumentTitle.ActualWidth));
        DocumentTitle.Margin = new Thickness(x, 0, 0, 0);
    }

    void SetAppIcon()
    {
        string iconPath = Path.Combine(AppContext.BaseDirectory, "Assets", "AppIcon.ico");
        if (File.Exists(iconPath))
        {
            AppWindow.SetIcon(iconPath);
        }
    }

    void SetStatus(string message) => StatusText.Text = message;

    void SetInitialWindowSize()
    {
        const int baseDpi = 96;
        const int defaultWidth = 960;
        const int defaultHeight = 640;

        IntPtr handle = WindowNative.GetWindowHandle(this);
        uint dpi = GetDpiForWindow(handle);
        double scale = dpi > 0 ? (double)dpi / baseDpi : 1;
        SetMinimumWindowSize(scale);
        int width = (int)Math.Round(defaultWidth * scale);
        int height = (int)Math.Round(defaultHeight * scale);
        DisplayArea? display = DisplayArea.GetFromWindowId(AppWindow.Id, DisplayAreaFallback.Nearest);

        if (display is null)
        {
            AppWindow.Resize(new SizeInt32(width, height));
            return;
        }

        RectInt32 workArea = display.WorkArea;
        width = Math.Min(width, workArea.Width);
        height = Math.Min(height, workArea.Height);
        int x = workArea.X + (workArea.Width - width) / 2;
        int y = workArea.Y + (workArea.Height - height) / 2;
        AppWindow.MoveAndResize(new RectInt32(x, y, width, height));
    }

    void SetMinimumWindowSize(double scale)
    {
        if (AppWindow.Presenter is OverlappedPresenter presenter)
        {
            presenter.PreferredMinimumWidth = (int)Math.Round(640 * scale);
            presenter.PreferredMinimumHeight = (int)Math.Round(400 * scale);
        }
    }

    [DllImport("user32.dll")]
    static extern uint GetDpiForWindow(IntPtr handle);
}
