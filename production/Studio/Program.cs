using Microsoft.UI.Xaml;

namespace Deskpet.Studio;

public partial class App : Application
{
    private Window? studio;

    public App()
    {
        InitializeComponent();
    }

    protected override void OnLaunched(LaunchActivatedEventArgs args)
    {
        studio = new StudioWindow(Environment.GetCommandLineArgs().Skip(1).FirstOrDefault());
        studio.Activate();
    }
}
