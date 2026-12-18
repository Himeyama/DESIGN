using System;
using System.Diagnostics;
using System.IO;
using Microsoft.UI.Xaml;

namespace WinUI3Template;

public partial class App : Application
{
    Window? _window;

    public App()
    {
        UnhandledException += OnUnhandledException;
        InitializeComponent();
    }

    void OnUnhandledException(object sender, Microsoft.UI.Xaml.UnhandledExceptionEventArgs args)
    {
        string message = $"{DateTimeOffset.Now:O} {args.Message}{Environment.NewLine}{args.Exception}";
        try
        {
            string folder = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "WinUI3Template");
            Directory.CreateDirectory(folder);
            File.AppendAllText(Path.Combine(folder, "startup-errors.log"), message + Environment.NewLine);
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            Debug.WriteLine(message);
            Debug.WriteLine(error);
        }
    }

    protected override void OnLaunched(LaunchActivatedEventArgs args)
    {
        _window = new MainWindow();
        _window.Activate();
    }
}
