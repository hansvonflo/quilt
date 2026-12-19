// Thin WebView2 host. Each window owns its local Python server through a pipe.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: AssemblyTitle("Quilt")]
[assembly: AssemblyProduct("Quilt")]
[assembly: AssemblyDescription("Local project wiki")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]
[assembly: AssemblyInformationalVersion("1.0.0")]

internal sealed class Quilt : Form
{
    private readonly WebView2 web = new WebView2();
    private readonly Process server = new Process();
    private readonly Label status = new Label();
    private bool running;
    private bool ready;
    private bool closing;
    private bool asking;
    private bool confirmed;
    private Uri home;

    [STAThread]
    private static void Main()
    {
        try
        {
            // A second launch should restore the first window, even while it starts.
            bool first;
            string name = @"Local\Quilt.Desktop." + WindowsIdentity.GetCurrent().User.Value;
            using (var signal = new EventWaitHandle(false, EventResetMode.AutoReset, name, out first))
            {
                if (!first)
                {
                    signal.Set();
                    return;
                }
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                using (var form = new Quilt())
                {
                    form.Load += delegate
                    {
                        var wait = ThreadPool.RegisterWaitForSingleObject(signal, form.OnActivateRequested,
                                                                        null, Timeout.Infinite, false);
                        form.FormClosed += delegate { wait.Unregister(null); };
                    };
                    Application.Run(form);
                }
            }
        }
        catch (Exception error)
        {
            MessageBox.Show("Quilt could not start. Extract the entire package before opening it.\n\n" + error.Message,
                            "Quilt", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    private Quilt()
    {
        Text = "Opening Quilt…";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition = FormStartPosition.CenterScreen;
        AutoScaleDimensions = new SizeF(96, 96);
        AutoScaleMode = AutoScaleMode.Dpi;
        MinimumSize = new Size(640, 450);
        Size = new Size(1240, 820);
        BackColor = Color.Black;
        status.Dock = DockStyle.Fill;
        status.TextAlign = ContentAlignment.MiddleCenter;
        status.Text = Text;
        status.ForeColor = Color.Gainsboro;
        status.Font = SystemFonts.MessageBoxFont;
        web.Dock = DockStyle.Fill;
        web.DefaultBackgroundColor = BackColor;
        web.AllowExternalDrop = false;
        Controls.Add(status);
        Controls.Add(web);
        status.BringToFront();
    }

    [DllImport("dwmapi.dll")]
    private static extern int DwmSetWindowAttribute(IntPtr window, int attribute, ref int value, int size);

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        if (SystemInformation.HighContrast) return;

        // Older versions of Windows ignore unsupported frame attributes.
        const int DarkMode = 20, CornerPreference = 33, CaptionColor = 35, TextColor = 36;
        int enabled = 1, rounded = 2, black = 0, white = 0xffffff;
        DwmSetWindowAttribute(Handle, DarkMode, ref enabled, sizeof(int));
        DwmSetWindowAttribute(Handle, CornerPreference, ref rounded, sizeof(int));
        DwmSetWindowAttribute(Handle, CaptionColor, ref black, sizeof(int));
        DwmSetWindowAttribute(Handle, TextColor, ref white, sizeof(int));
    }

    protected override void OnLoad(EventArgs e)
    {
        base.OnLoad(e);
        Rectangle area = Screen.FromControl(this).WorkingArea;
        Width = Math.Min(Width, area.Width);
        Height = Math.Min(Height, area.Height);
        CenterToScreen();
    }

    private void OnActivateRequested(object state, bool timedOut)
    {
        try
        {
            BeginInvoke(new Action(delegate
            {
                if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
                Activate();
                web.Focus();
            }));
        }
        catch (InvalidOperationException) { } // The window has already closed.
    }

    private async Task<Uri> StartServer()
    {
        string directory = AppDomain.CurrentDomain.BaseDirectory;
        // The installed edition has absolute paths. Portable builds resolve only
        // the two known files next to the executable, independent of PATH or cwd.
        string runtime = Path.Combine(directory, "runtime.txt");
        string[] paths = File.Exists(runtime) ? File.ReadAllLines(runtime, Encoding.UTF8)
            : new[] { Path.Combine(directory, "bin", "python.exe"), Path.Combine(directory, "bin", "quilt.pyz") };
        if (paths.Length != 2 || !Path.IsPathRooted(paths[0]) || !Path.IsPathRooted(paths[1]) ||
            !File.Exists(paths[0]) || !File.Exists(paths[1]))
            throw new InvalidDataException("The Quilt runtime is missing. Extract the entire ZIP or reinstall Quilt.");

        server.StartInfo = new ProcessStartInfo
        {
            FileName = paths[0],
            Arguments = "-I -B \"" + paths[1] + "\" desktop",
            WorkingDirectory = directory,
            CreateNoWindow = true,
            UseShellExecute = false,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8
        };
        server.SynchronizingObject = this;
        server.EnableRaisingEvents = true;
        server.Exited += delegate
        {
            if (ready && !closing) Fail("The local reader stopped. Please open Quilt again.");
        };
        running = server.Start();
        server.BeginErrorReadLine();
        Task<string> line = server.StandardOutput.ReadLineAsync();
        if (await Task.WhenAny(line, Task.Delay(15000)) != line)
            throw new TimeoutException("The local reader did not respond.");

        Uri address;
        if (!Uri.TryCreate(await line, UriKind.Absolute, out address) ||
            address.Scheme != Uri.UriSchemeHttp || address.Host != "127.0.0.1" ||
            address.UserInfo.Length != 0 || address.Fragment.Length != 0 || address.Query.Length != 0 ||
            address.AbsolutePath == "/" || !address.AbsolutePath.EndsWith("/", StringComparison.Ordinal))
            throw new InvalidDataException("The local reader could not start.");
        return address;
    }

    protected override async void OnShown(EventArgs e)
    {
        base.OnShown(e);
        try
        {
            home = await StartServer();
            if (closing) return;
            ready = true;
            if (server.HasExited) throw new InvalidOperationException("The local reader stopped.");

            string userData = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                           "Quilt", "WebView2");
            // Quilt needs only its own loopback origin. Keep crash reports local
            // and prevent background DNS or proxy connections from this profile.
            var options = new CoreWebView2EnvironmentOptions
            {
                IsCustomCrashReportingEnabled = true,
                AdditionalBrowserArguments = "--disable-background-networking --disable-component-update " +
                    "--disable-sync --no-proxy-server --host-resolver-rules=\"MAP * ~NOTFOUND, EXCLUDE 127.0.0.1\""
            };
            var environment = await CoreWebView2Environment.CreateAsync(null, userData, options);
            if (closing) return;
            await web.EnsureCoreWebView2Async(environment);
            if (closing) return;
            CoreWebView2 core = web.CoreWebView2;
            core.Settings.AreHostObjectsAllowed = false;
            core.Settings.IsWebMessageEnabled = false;
            core.Settings.IsStatusBarEnabled = false;
            core.Settings.IsPasswordAutosaveEnabled = false;
            core.Settings.IsGeneralAutofillEnabled = false;
            core.Settings.AreDevToolsEnabled = false;
            core.Settings.IsReputationCheckingRequired = false;
            core.AddWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All,
                                                CoreWebView2WebResourceRequestSourceKinds.All);
            core.WebResourceRequested += (s, args) =>
            {
                if (!IsLocal(args.Request.Uri))
                    args.Response = environment.CreateWebResourceResponse(null, 403, "Local only", "");
            };
            core.FrameNavigationStarting += (s, args) => args.Cancel = true;
            core.DownloadStarting += (s, args) => args.Cancel = true;
            core.PermissionRequested += (s, args) => args.State = CoreWebView2PermissionState.Deny;
            core.NavigationStarting += OnNavigate;
            core.NewWindowRequested += (s, args) =>
            {
                args.Handled = true;
                if (args.IsUserInitiated) OpenInBrowser(args.Uri);
            };
            core.NavigationCompleted += (s, args) =>
            {
                if (closing) return;
                if (!args.IsSuccess)
                {
                    if (status.Visible && args.WebErrorStatus != CoreWebView2WebErrorStatus.OperationCanceled)
                        BeginInvoke(new Action(delegate { Fail("The project library could not load."); }));
                    return;
                }
                Text = "Quilt";
                status.Hide();
                web.Focus();
            };
            core.Navigate(home.AbsoluteUri);
        }
        catch (WebView2RuntimeNotFoundException)
        {
            Fail("Quilt needs a current Microsoft Edge WebView2 Runtime. Install it and reopen Quilt.");
        }
        catch (Exception error)
        {
            Fail("Quilt could not open.\n\n" + error.Message);
        }
    }

    private bool IsLocal(string uri)
    {
        Uri target;
        return Uri.TryCreate(uri, UriKind.Absolute, out target) && target.Scheme == home.Scheme &&
            target.Host == home.Host && target.Port == home.Port && target.UserInfo.Length == 0 &&
            target.AbsolutePath.StartsWith(home.AbsolutePath, StringComparison.Ordinal);
    }

    private void OnNavigate(object sender, CoreWebView2NavigationStartingEventArgs args)
    {
        if (IsLocal(args.Uri)) return;
        args.Cancel = true;
        if (args.IsUserInitiated && !args.IsRedirected) OpenInBrowser(args.Uri);
    }

    private void OpenInBrowser(string value)
    {
        Uri target;
        if (!Uri.TryCreate(value, UriKind.Absolute, out target) || target.UserInfo.Length != 0 ||
            (target.Scheme != Uri.UriSchemeHttps && target.Scheme != Uri.UriSchemeHttp)) return;
        try
        {
            Process.Start(new ProcessStartInfo(target.AbsoluteUri) { UseShellExecute = true });
        }
        catch (System.ComponentModel.Win32Exception)
        {
            MessageBox.Show(this, "The default browser could not open the link.", "Quilt");
        }
    }

    private void Fail(string message)
    {
        if (closing) return;
        closing = true;
        MessageBox.Show(this, message, "Quilt", MessageBoxButtons.OK, MessageBoxIcon.Error);
        Close();
    }

    protected override async void OnFormClosing(FormClosingEventArgs e)
    {
        base.OnFormClosing(e);
        if (e.Cancel || confirmed || closing || e.CloseReason != CloseReason.UserClosing || web.CoreWebView2 == null)
            return;
        // WebView2 skips beforeunload when the host window closes, so ask the editor first.
        // A missing or failing page check counts as no changes. A page that cannot answer
        // within 1.5 seconds, for example behind its own open dialog, may hold edits: ask.
        e.Cancel = true;
        if (asking) return;
        asking = true;
        bool unsaved = false, answered = false;
        try
        {
            Task<string> check = web.CoreWebView2.ExecuteScriptAsync(
                "(function(){try{return window.quiltHasUnsavedChanges()===true}catch(e){return false}})()");
            answered = await Task.WhenAny(check, Task.Delay(1500)) == check;
            unsaved = answered && check.Result == "true";
        }
        catch (Exception) { answered = true; }
        asking = false;
        if (closing || IsDisposed) return;
        string question = unsaved ? "Your edits are not saved. Close Quilt and discard them?"
            : answered ? null : "Quilt could not check for unsaved edits. Close anyway?";
        if (question != null && MessageBox.Show(this, question, "Quilt", MessageBoxButtons.YesNo,
                                                MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes)
            return;
        if (closing || IsDisposed) return;
        confirmed = true;
        Close();
    }

    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        closing = true;
        if (running)
        {
            // EOF lets the server finish cleanly and also handles an unexpected host exit.
            try { server.StandardInput.Close(); }
            catch (IOException) { }
            if (!server.WaitForExit(2000))
            {
                try { server.Kill(); }
                catch (InvalidOperationException) { }
            }
        }
        server.Dispose();
        base.OnFormClosed(e);
    }
}
