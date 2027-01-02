using System.Diagnostics;
using System.Drawing.Imaging;
using System.Net.Http;
using System.Net;
using System.Runtime.InteropServices;
using System.Text;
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
    private readonly HttpClient http = CreateHttpClient();
    private IntPtr aicoinHandle = IntPtr.Zero;
    private string captureDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "GateSmartTrader", "captures");

    public MainForm()
    {
        Text = "Gate Smart Trader Local 6.0.1 · 本地采集器（诊断修正版）";
        MinimumSize = new Size(1050, 720);
        Size = new Size(1380, 900);
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Color.FromArgb(11, 18, 32);
        ForeColor = Color.White;
        Font = new Font("Microsoft YaHei UI", 9F);
        Directory.CreateDirectory(captureDir);

        var top = new FlowLayoutPanel { Dock = DockStyle.Top, Height = 92, Padding = new Padding(12), WrapContents = true, BackColor = Color.FromArgb(17, 28, 46) };
        top.Controls.Add(new Label { Text = "AiCoin API 地址：", AutoSize = true, Margin = new Padding(3, 9, 3, 3) });
        top.Controls.Add(apiBox); top.Controls.Add(apiButton); top.Controls.Add(captureButton); top.Controls.Add(openFolderButton);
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
        Log("HTTPS诊断版启动：使用Windows默认代理设置（如有）；保留系统TLS与证书验证；请求优先HTTP/1.1；记录完整TLS异常。");
    }

    private void FindAiCoinWindow()
    {
        aicoinHandle = IntPtr.Zero;
        string found = "";
        Native.EnumWindows((h, _) =>
        {
            if (!Native.IsWindowVisible(h)) return true;
            var titleBuf = new StringBuilder(Math.Max(256, Native.GetWindowTextLength(h) + 1));
            Native.GetWindowText(h, titleBuf, titleBuf.Capacity);
            string title = titleBuf.ToString();
            Native.GetWindowThreadProcessId(h, out uint pid);
            string processName = "";
            try { processName = Process.GetProcessById((int)pid).ProcessName; } catch { }
            bool match = processName.Contains("aicoin", StringComparison.OrdinalIgnoreCase)
                || processName.Contains("ai_coin", StringComparison.OrdinalIgnoreCase)
                || title.Contains("aicoin", StringComparison.OrdinalIgnoreCase);
            if (!match) return true;
            if (!Native.GetWindowRect(h, out var rect) || rect.Right - rect.Left < 300 || rect.Bottom - rect.Top < 200) return true;
            aicoinHandle = h;
            found = $"标题「{(string.IsNullOrWhiteSpace(title) ? "(无标题)" : title)}」，进程「{processName}」，PID {pid}";
            return false;
        }, IntPtr.Zero);

        if (aicoinHandle != IntPtr.Zero)
        {
            windowStatus.Text = "AiCoin 窗口：已找到";
            Log("找到 AiCoin 窗口：" + found);
        }
        else
        {
            windowStatus.Text = "AiCoin 窗口：未找到";
            Log("未找到窗口。请确认客户端未最小化；下一步可根据任务管理器中的进程名称增加精确匹配。");
        }
    }

    private void CaptureNow()
    {
        try
        {
            if (aicoinHandle == IntPtr.Zero || !Native.IsWindow(aicoinHandle)) FindAiCoinWindow();
            if (aicoinHandle == IntPtr.Zero) { captureStatus.Text = "采集：等待 AiCoin 窗口"; return; }
            if (Native.IsIconic(aicoinHandle)) { captureStatus.Text = "采集暂停：AiCoin 已最小化"; return; }
            if (!Native.GetWindowRect(aicoinHandle, out var rect)) { captureStatus.Text = "采集失败：无法读取窗口尺寸"; return; }
            int left = Math.Max(0, rect.Left), top = Math.Max(0, rect.Top);
            int width = Math.Min(rect.Right, Screen.PrimaryScreen!.Bounds.Right) - left;
            int height = Math.Min(rect.Bottom, Screen.PrimaryScreen.Bounds.Bottom) - top;
            if (width < 300 || height < 200) { captureStatus.Text = "采集失败：窗口不在可见桌面范围"; return; }

            // 用户已选择保持窗口打开，因此先采集真实桌面可见区域，避免 PrintWindow 返回黑屏/空白帧。
            using var bmp = new Bitmap(width, height, PixelFormat.Format32bppArgb);
            using (var g = Graphics.FromImage(bmp))
                g.CopyFromScreen(left, top, 0, 0, new Size(width, height), CopyPixelOperation.SourceCopy);

            var path = Path.Combine(captureDir, "latest.png");
            bmp.Save(path, ImageFormat.Png);
            var old = preview.Image; preview.Image = new Bitmap(bmp); old?.Dispose();
            captureStatus.Text = $"采集正常：{width}×{height} · {DateTime.Now:HH:mm:ss}";
        }
        catch (Exception ex) { captureStatus.Text = "采集异常：" + ex.Message; Log("屏幕采集异常：" + ex); }
    }

    private async Task CheckApiAsync()
    {
        apiButton.Enabled = false;
        try
        {
            var baseUrl = apiBox.Text.Trim().TrimEnd('/');
            if (!Uri.TryCreate(baseUrl, UriKind.Absolute, out var uri) || (uri.Scheme != "https" && uri.Scheme != "http"))
                throw new InvalidOperationException("API 地址格式不正确");
            using var response = await http.GetAsync(baseUrl + "?type=status");
            var body = await response.Content.ReadAsStringAsync();
            Log($"API HTTP {(int)response.StatusCode} {response.ReasonPhrase}；响应：{body}");
            if (!response.IsSuccessStatusCode)
            {
                apiStatus.Text = $"API失败：HTTP {(int)response.StatusCode}";
                return;
            }
            using var doc = JsonDocument.Parse(body);
            var root = doc.RootElement;
            bool configured = root.TryGetProperty("configured", out var c) && c.ValueKind == JsonValueKind.True;
            string plan = root.TryGetProperty("plan", out var p) ? p.ToString() : "未知";
            apiStatus.Text = configured ? $"AiCoin API：连接正常 · {plan} 套餐" : "API连接正常，但服务端密钥未配置";
            if (configured) await LoadMarketListAsync(baseUrl);
        }
        catch (TaskCanceledException ex) { apiStatus.Text = "API连接超时"; Log("API超时：" + ex.Message); }
        catch (HttpRequestException ex) { apiStatus.Text = "API网络/TLS连接失败"; Log("API网络/TLS异常完整信息：" + ex.ToString()); Log("请重点查看上述异常中的最内层 InnerException（例如认证失败、证书链、连接被重置或名称解析错误）。"); }
        catch (JsonException ex) { apiStatus.Text = "API响应不是JSON"; Log("API JSON解析失败：" + ex.Message); }
        catch (Exception ex) { apiStatus.Text = "API检测失败"; Log("API检测异常：" + ex.ToString()); }
        finally { apiButton.Enabled = true; }
    }

    private async Task LoadMarketListAsync(string baseUrl)
    {
        try
        {
            using var response = await http.GetAsync(baseUrl + "?type=coins");
            var body = await response.Content.ReadAsStringAsync();
            Log($"市场列表 HTTP {(int)response.StatusCode}；响应前800字符：{body[..Math.Min(800, body.Length)]}");
            if (!response.IsSuccessStatusCode) return;
            using var doc = JsonDocument.Parse(body);
            int count = CountArrays(doc.RootElement);
            Log($"市场列表接口可用；响应中检测到 {count} 个数组元素。");
        }
        catch (Exception ex) { Log("市场列表读取失败：" + ex.ToString()); }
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
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] internal static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);
        [DllImport("user32.dll")] internal static extern int GetWindowTextLength(IntPtr hWnd);
        [DllImport("user32.dll")] internal static extern bool IsWindowVisible(IntPtr hWnd);
        [DllImport("user32.dll")] internal static extern bool IsWindow(IntPtr hWnd);
        [DllImport("user32.dll")] internal static extern bool IsIconic(IntPtr hWnd);
        [DllImport("user32.dll")] internal static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
        [DllImport("user32.dll")] internal static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
    }
}
