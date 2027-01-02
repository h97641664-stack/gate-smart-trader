using System.Diagnostics;
using System.Drawing.Imaging;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Text.Json;

namespace GateSmartTrader.Local;

public sealed class MainForm : Form
{
    private readonly TextBox apiBox = new() { Text = "https://gate-smart-trader.pages.dev/api/aicoin", Width = 520 };
    private readonly Label windowStatus = new() { AutoSize = true, Text = "正在查找 AiCoin 窗口…" };
    private readonly Label apiStatus = new() { AutoSize = true, Text = "API 尚未检测" };
    private readonly Label captureStatus = new() { AutoSize = true, Text = "尚未采集" };
    private readonly PictureBox preview = new() { Dock = DockStyle.Fill, SizeMode = PictureBoxSizeMode.Zoom, BackColor = Color.FromArgb(13, 20, 33) };
    private readonly TextBox logBox = new() { Dock = DockStyle.Fill, Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical, BackColor = Color.FromArgb(15, 24, 39), ForeColor = Color.Gainsboro };
    private readonly Button apiButton = new() { Text = "检测 AiCoin API", AutoSize = true };
    private readonly Button captureButton = new() { Text = "立即采集屏幕", AutoSize = true };
    private readonly Button openFolderButton = new() { Text = "打开截图目录", AutoSize = true };
    private readonly System.Windows.Forms.Timer captureTimer = new() { Interval = 2500 };
    private readonly HttpClient http = new() { Timeout = TimeSpan.FromSeconds(12) };
    private IntPtr aicoinHandle = IntPtr.Zero;
    private string captureDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "GateSmartTrader", "captures");

    public MainForm()
    {
        Text = "Gate Smart Trader Local 6.0.1 · 本地采集器";
        MinimumSize = new Size(1050, 720);
        Size = new Size(1380, 900);
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Color.FromArgb(11, 18, 32);
        ForeColor = Color.White;
        Font = new Font("Microsoft YaHei UI", 9F);
        Directory.CreateDirectory(captureDir);

        var top = new FlowLayoutPanel { Dock = DockStyle.Top, Height = 92, Padding = new Padding(12), WrapContents = true, BackColor = Color.FromArgb(17, 28, 46) };
        top.Controls.Add(new Label { Text = "AiCoin API 地址：", AutoSize = true, Margin = new Padding(3, 9, 3, 3) });
        top.Controls.Add(apiBox);
        top.Controls.Add(apiButton);
        top.Controls.Add(captureButton);
        top.Controls.Add(openFolderButton);
        var state = new FlowLayoutPanel { Dock = DockStyle.Top, Height = 58, Padding = new Padding(12, 8, 12, 4), BackColor = Color.FromArgb(22, 35, 56) };
        state.Controls.Add(windowStatus); state.Controls.Add(new Label { Text = "     " }); state.Controls.Add(apiStatus); state.Controls.Add(new Label { Text = "     " }); state.Controls.Add(captureStatus);
        var split = new SplitContainer { Dock = DockStyle.Fill, SplitterDistance = 900, BackColor = Color.FromArgb(11, 18, 32) };
        split.Panel1.Padding = new Padding(10); split.Panel1.Controls.Add(preview);
        split.Panel2.Padding = new Padding(10); split.Panel2.Controls.Add(logBox);
        Controls.Add(split); Controls.Add(state); Controls.Add(top);

        apiButton.Click += async (_, _) => await CheckApiAsync();
        captureButton.Click += (_, _) => CaptureNow();
        openFolderButton.Click += (_, _) => Process.Start(new ProcessStartInfo("explorer.exe", captureDir) { UseShellExecute = true });
        captureTimer.Tick += (_, _) => CaptureNow();
        Shown += async (_, _) => { FindAiCoinWindow(); CaptureNow(); await CheckApiAsync(); captureTimer.Start(); };
        FormClosing += (_, _) => { captureTimer.Stop(); http.Dispose(); };
        Log("程序已启动。第一版只验证窗口采集和 API 连通性，不产生交易信号。");
    }

    private void FindAiCoinWindow()
    {
        aicoinHandle = IntPtr.Zero;
        Native.EnumWindows((h, _) =>
        {
            if (!Native.IsWindowVisible(h)) return true;
            var len = Native.GetWindowTextLength(h);
            if (len <= 0) return true;
            var sb = new System.Text.StringBuilder(len + 1);
            Native.GetWindowText(h, sb, sb.Capacity);
            var title = sb.ToString();
            if (title.Contains("AiCoin", StringComparison.OrdinalIgnoreCase) || title.Contains("AICoin", StringComparison.OrdinalIgnoreCase))
            {
                aicoinHandle = h;
                windowStatus.Text = $"AiCoin 窗口：已找到 · {title}";
                return false;
            }
            return true;
        }, IntPtr.Zero);
        if (aicoinHandle == IntPtr.Zero) windowStatus.Text = "AiCoin 窗口：未找到（请保持客户端打开）";
    }

    private void CaptureNow()
    {
        try
        {
            if (aicoinHandle == IntPtr.Zero || !Native.IsWindow(aicoinHandle))
                FindAiCoinWindow();
            if (aicoinHandle == IntPtr.Zero) { captureStatus.Text = "采集：等待 AiCoin 窗口"; return; }
            if (Native.IsIconic(aicoinHandle)) { captureStatus.Text = "采集暂停：AiCoin 已最小化"; return; }
            if (!Native.GetWindowRect(aicoinHandle, out var rect)) { captureStatus.Text = "采集失败：无法读取窗口尺寸"; return; }
            int width = rect.Right - rect.Left, height = rect.Bottom - rect.Top;
            if (width < 300 || height < 200) { captureStatus.Text = "采集失败：窗口尺寸异常"; return; }
            using var bmp = new Bitmap(width, height, PixelFormat.Format32bppArgb);
            using (var g = Graphics.FromImage(bmp))
            {
                var ok = Native.PrintWindow(aicoinHandle, g.GetHdc(), 2);
                g.ReleaseHdc();
                if (!ok) g.CopyFromScreen(rect.Left, rect.Top, 0, 0, new Size(width, height), CopyPixelOperation.SourceCopy);
            }
            var path = Path.Combine(captureDir, "latest.png");
            bmp.Save(path, ImageFormat.Png);
            var old = preview.Image; preview.Image = new Bitmap(bmp); old?.Dispose();
            captureStatus.Text = $"采集正常：{width}×{height} · {DateTime.Now:HH:mm:ss}";
        }
        catch (Exception ex) { captureStatus.Text = "采集异常：" + ex.Message; Log("屏幕采集异常：" + ex.Message); }
    }

    private async Task CheckApiAsync()
    {
        apiButton.Enabled = false;
        try
        {
            var baseUrl = apiBox.Text.Trim().TrimEnd('/');
            if (!Uri.TryCreate(baseUrl, UriKind.Absolute, out var uri) || (uri.Scheme != "https" && uri.Scheme != "http"))
                throw new InvalidOperationException("API 地址格式不正确");
            var response = await http.GetStringAsync(baseUrl + "?type=status");
            using var doc = JsonDocument.Parse(response);
            var root = doc.RootElement;
            bool configured = root.TryGetProperty("configured", out var c) && c.ValueKind == JsonValueKind.True;
            string plan = root.TryGetProperty("plan", out var p) ? p.ToString() : "未知";
            apiStatus.Text = configured ? $"AiCoin API：连接成功 · {plan} 套餐" : "AiCoin API：服务可达，但密钥未配置";
            Log("API 状态：" + response);
            if (configured) await LoadMarketListAsync(baseUrl);
        }
        catch (Exception ex) { apiStatus.Text = "AiCoin API：连接失败"; Log("API 检测失败：" + ex.Message); }
        finally { apiButton.Enabled = true; }
    }

    private async Task LoadMarketListAsync(string baseUrl)
    {
        try
        {
            var response = await http.GetStringAsync(baseUrl + "?type=coins");
            using var doc = JsonDocument.Parse(response);
            int count = CountArrays(doc.RootElement);
            Log($"市场列表接口可用；响应中检测到 {count} 个数组元素（结构将在下一阶段适配）。");
        }
        catch (Exception ex) { Log("市场列表读取失败：" + ex.Message); }
    }

    private static int CountArrays(JsonElement e)
    {
        if (e.ValueKind == JsonValueKind.Array) return e.GetArrayLength();
        if (e.ValueKind == JsonValueKind.Object)
        {
            int total = 0;
            foreach (var p in e.EnumerateObject()) total += CountArrays(p.Value);
            return total;
        }
        return 0;
    }

    private void Log(string message)
    {
        if (logBox.IsDisposed) return;
        logBox.AppendText($"[{DateTime.Now:HH:mm:ss}] {message}{Environment.NewLine}");
    }

    private static class Native
    {
        [StructLayout(LayoutKind.Sequential)] internal struct RECT { public int Left, Top, Right, Bottom; }
        internal delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
        [DllImport("user32.dll")] internal static extern bool EnumWindows(EnumWindowsProc callback, IntPtr lParam);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] internal static extern int GetWindowText(IntPtr hWnd, System.Text.StringBuilder text, int count);
        [DllImport("user32.dll")] internal static extern int GetWindowTextLength(IntPtr hWnd);
        [DllImport("user32.dll")] internal static extern bool IsWindowVisible(IntPtr hWnd);
        [DllImport("user32.dll")] internal static extern bool IsWindow(IntPtr hWnd);
        [DllImport("user32.dll")] internal static extern bool IsIconic(IntPtr hWnd);
        [DllImport("user32.dll")] internal static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
        [DllImport("user32.dll")] internal static extern bool PrintWindow(IntPtr hwnd, IntPtr hdcBlt, uint flags);
    }
}
