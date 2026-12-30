using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Text;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("次日流量预报 · 闽江与特拉华河")]
[assembly: AssemblyProduct("第5组水情预报课堂演示")]

internal sealed partial class ForecastWindow : Form, IMessageFilter
{
    private static readonly Color Ink = Color.FromArgb(19, 52, 60);
    private static readonly Color Muted = Color.FromArgb(74, 101, 108);
    private static readonly Color Teal = Color.FromArgb(0, 110, 105);
    private static readonly Color Copper = Color.FromArgb(182, 76, 18);
    private static readonly Color Pale = Color.FromArgb(220, 240, 236);
    private static readonly Color Paper = Color.FromArgb(241, 246, 246);
    private static readonly Color Line = Color.FromArgb(215, 227, 229);
    private static readonly Color White = Color.White;
    private static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
    private static readonly string[] Names = {
        "模型 1    CycleNet / Linear", "模型 2    支流分歧惩罚岭回归",
        "模型 3    手写全连接网络", "模型 4    相似历史日局部回归"
    };
    private static readonly Color Blue = Color.FromArgb(48, 82, 151);
    private static readonly Color Ice = Color.FromArgb(226, 236, 254);
    private static readonly Color Peach = Color.FromArgb(255, 239, 219);
    private static readonly Color Header = Color.FromArgb(17, 45, 54);
    private static readonly Color Secondary = Color.FromArgb(40, 72, 81);
    private static readonly string[] TabNames = { "CycleNet", "支流惩罚回归", "全连接网络", "相似日回归" };
    private readonly RiverModels models;
    private readonly DelawareModels extra;
    private DailyModels active;
    private bool Supplement { get { return active == extra; } }
    private string StationName { get { return Supplement ? "特伦顿站" : "南平断面"; } }
    private Color Accent { get { return Supplement ? Blue : Teal; } }
    private Color Tint { get { return Supplement ? Ice : Pale; } }
    private DateTime RisingDay { get { return Supplement ? new DateTime(2023, 12, 19) : new DateTime(2022, 6, 14); } }
    private string LabelName
    {
        get
        {
            if (!Supplement) return "GloFAS 模拟值";
            // Hide the target's qualifier until the value itself has been revealed.
            if (revealed && extra.Qualifier(Index) == 1) return "USGS 估算值";
            if (revealed && extra.Qualifier(Index) == 2) return "USGS 插值";
            return "USGS 站点值";
        }
    }
    private readonly Random random = new Random();
    private readonly DateTimePicker calendar = new DateTimePicker();
    private readonly Button next, compare, reset, example, rise, shuffle, full, mainSite, extraSite, scores;
    private readonly Button[] tabs = new Button[4];
    private readonly int[] lastModel = { 3, 2 };
    private int selected { get { return lastModel[Supplement ? 1 : 0]; } set { lastModel[Supplement ? 1 : 0] = value; } }
    private bool revealed, comparing, fullscreen, calendarOpen, overview;
    private Prediction result;
    private Rectangle savedBounds;
    private FormWindowState savedState;
    private float zoom, dx, dy;
    private const int W = 1180, H = 760;
    private int Index { get { return (calendar.Value.Date - DailyModels.Start).Days; } }
    private DateTime Date { get { return calendar.Value.Date; } }
    private double Observed(int day) { return active.Observed(day); }
    private double Error(int i) { return Math.Abs(result.Values[i] - Observed(Index)); }

    internal ForecastWindow(RiverModels data, DelawareModels supplement)
    {
        models = data;
        extra = supplement;
        active = models;
        AutoScaleMode = AutoScaleMode.None;
        Text = "次日流量预报  ·  机器学习导论第 5 组";
        StartPosition = FormStartPosition.CenterScreen;
        DoubleBuffered = true;
        ResizeRedraw = true;
        KeyPreview = true;
        BackColor = Paper;
        MinimumSize = new Size(830, 535);
        var area = Screen.PrimaryScreen.WorkingArea;
        ClientSize = new Size(Math.Min(W, area.Width - 28), Math.Min(H, area.Height - 58));
        mainSite = AddButton("主数据集   ·   闽江南平", delegate { SwitchSite(models); });
        extraSite = AddButton("额外数据集   ·   特拉华河", delegate { SwitchSite(extra); });
        compare = AddButton("当日对比", ToggleComparison);
        scores = AddButton("实验总览", ToggleOverview);
        full = AddButton("全屏 F11", FullScreen);
        calendar.MinDate = DailyModels.Start;
        calendar.MaxDate = DailyModels.Start.AddDays(DailyModels.Days - 1);
        calendar.Format = DateTimePickerFormat.Custom;
        calendar.CustomFormat = "yyyy-MM-dd";
        calendar.Value = calendar.MinDate;
        calendar.AccessibleName = "选择测试期目标日";
        calendar.DropDown += delegate { calendarOpen = true; };
        calendar.CloseUp += delegate { calendarOpen = false; };
        calendar.ValueChanged += delegate { ClearPrediction(); };
        Controls.Add(calendar);
        example = AddButton("默认日期", delegate { Choose(DailyModels.Start); });
        rise = AddButton("涨水日", delegate { Choose(RisingDay); });
        shuffle = AddButton("随机一天", delegate {
            Choose(DailyModels.Start.AddDays((Index + random.Next(1, DailyModels.Days)) % DailyModels.Days));
        });
        for (int i = 0; i < tabs.Length; i++)
        {
            int number = i;
            tabs[i] = AddButton(TabNames[i], delegate { SelectModel(number); });
        }
        reset = AddButton("重置", ClearPrediction);
        next = AddButton("生成预报", Advance);
        SizeChanged += delegate { ScaleLayout(); };
        ScaleLayout();
        ClearPrediction();
        ActiveControl = next;
    }

    private Button AddButton(string caption, Action action)
    {
        var button = new Button {
            Text = caption, FlatStyle = FlatStyle.Flat, Cursor = Cursors.Hand,
            UseVisualStyleBackColor = false, BackColor = White, ForeColor = Ink,
            TextAlign = ContentAlignment.MiddleCenter
        };
        button.FlatAppearance.BorderSize = 0;
        button.Click += delegate { action(); };
        Controls.Add(button);
        return button;
    }

    private void Place(Control control, float x, float y, float w, float h, float px, bool bold)
    {
        if (control == null) return;
        control.Bounds = new Rectangle((int)(dx + x * zoom), (int)(dy + y * zoom),
            (int)(w * zoom), (int)(h * zoom));
        float size = (float)Math.Round(px * zoom, 1);
        if (control.Font.Unit == GraphicsUnit.Pixel && Math.Abs(control.Font.Size - size) < .05) return;
        Font old = control.Font;
        control.Font = new Font("Microsoft YaHei UI", size, bold ? FontStyle.Bold : FontStyle.Regular, GraphicsUnit.Pixel);
        if (old.Unit == GraphicsUnit.Pixel) old.Dispose();
    }

    private void ScaleLayout()
    {
        if (ClientSize.Width < 10 || ClientSize.Height < 10) return;
        zoom = Math.Min(ClientSize.Width / (float)W, ClientSize.Height / (float)H);
        dx = (ClientSize.Width - W * zoom) / 2;
        dy = (ClientSize.Height - H * zoom) / 2;
        Place(mainSite, 277, 16, 210, 50, 17, true);
        Place(extraSite, 491, 16, 235, 50, 17, true);
        Place(compare, 768, 19, 125, 44, 17, true);
        Place(scores, 903, 19, 125, 44, 17, true);
        Place(full, 1038, 19, 104, 44, 16, false);
        Place(calendar, 120, 107, 187, 40, 21, true);
        Place(example, 326, 103, 108, 42, 17, false);
        Place(rise, 443, 103, 108, 42, 17, false);
        Place(shuffle, 560, 103, 108, 42, 17, false);
        int width = 1116 / Scores.Models.Length;
        for (int j = 0; j < Scores.Models.Length; j++)
            Place(tabs[Scores.Models[j]], 36 + width * j, 161, width - 10, 51, 17, true);
        Place(next, 869, 677, 272, 58, 22, true);
        Place(reset, 744, 677, 110, 58, 19, false);
        Invalidate();
    }

    private void Choose(DateTime date)
    {
        if (Date == date) ClearPrediction();
        else calendar.Value = date;
    }

    private void ClearPrediction()
    {
        result = null;
        revealed = comparing = overview = false;
        RefreshMode();
    }

    private void SwitchSite(DailyModels site)
    {
        if (active == site)
        {
            if (overview) ToggleOverview();
            return;
        }
        // Keep only the selected date and per-site model preference. Never reuse the other site's forecast.
        active = site;
        ClearPrediction();
    }

    private void SelectModel(int index)
    {
        if (!Scores.Models.Contains(index)) return;
        selected = index;
        overview = comparing = false;
        RefreshMode();
    }

    private void ToggleComparison()
    {
        if (result == null) result = active.Predict(Index);
        if (overview) comparing = true;
        else comparing = !comparing;
        overview = false;
        RefreshMode();
    }

    private void ToggleOverview()
    {
        overview = !overview;
        RefreshMode();
    }

    private void Advance()
    {
        if (overview) { ToggleOverview(); return; }
        if (result == null) result = active.Predict(Index);
        else if (!revealed) revealed = true;
        else if (!comparing) comparing = true;
        else overview = true;
        RefreshMode();
    }

    // A presentation remote can step backwards without having to draw a new random date.
    private void Previous()
    {
        if (overview) overview = false;
        else if (comparing) comparing = false;
        else if (revealed) revealed = false;
        else result = null;
        RefreshMode();
    }

    private void StyleSite(Button button, bool current, Color background)
    {
        button.BackColor = current && !overview ? background : Secondary;
        button.ForeColor = current && !overview ? Header : White;
        button.FlatAppearance.BorderSize = 1;
        button.FlatAppearance.BorderColor = current && !overview ? background : Color.FromArgb(86, 118, 128);
    }

    private void RefreshMode()
    {
        hover = -1;
        StyleSite(mainSite, !Supplement, Color.FromArgb(148, 232, 211));
        StyleSite(extraSite, Supplement, Color.FromArgb(181, 211, 255));
        next.Text = result == null ? "生成预报" : !revealed ? (Supplement ? "揭晓站点值" : "揭晓模拟值")
            : comparing ? "两地实验总览" : (Supplement ? "两模型对比" : "四模型对比");
        next.BackColor = result != null && !revealed ? Copper : Accent;
        next.ForeColor = White;
        compare.Text = comparing && !overview ? "返回模型 " + (selected + 1) : "当日对比";
        scores.Text = overview ? "返回演示" : "实验总览";
        scores.BackColor = overview ? White : Secondary;
        scores.ForeColor = overview ? Ink : White;
        full.BackColor = Secondary;
        full.ForeColor = White;
        compare.BackColor = comparing && !overview ? Tint : Secondary;
        compare.ForeColor = comparing && !overview ? Accent : White;
        foreach (var item in new Control[] { calendar, example, rise, shuffle, reset, next })
            item.Visible = !overview;
        for (int i = 0; i < tabs.Length; i++)
        {
            bool available = Scores.Models.Contains(i);
            tabs[i].Visible = available && !overview;
            if (!available) { tabs[i].Text = ""; continue; }
            string name = (result == null || Supplement ? "模型 " : "") + (i + 1) + "  " + TabNames[i];
            string number = result == null ? "" : Num(result.Values[i]);
            if (Supplement) number = result == null ? "测试 RMSE  " + Num(Scores.At(i, 1)) : "当日预报  " + number;
            tabs[i].Text = name + (number.Length > 0 ? (Supplement ? "          " : "    ") + number : "");
            bool chosen = !comparing && i == selected;
            tabs[i].BackColor = chosen ? Accent : White;
            tabs[i].ForeColor = chosen ? White : Ink;
        }
        example.BackColor = Index == 0 ? Tint : White;
        rise.BackColor = Date == RisingDay ? Tint : White;
        reset.Enabled = result != null;
        ScaleLayout();
    }

    private void FullScreen()
    {
        if (fullscreen)
        {
            WindowState = FormWindowState.Normal;
            FormBorderStyle = FormBorderStyle.Sizable;
            Bounds = savedBounds;
            WindowState = savedState;
        }
        else
        {
            savedState = WindowState;
            savedBounds = WindowState == FormWindowState.Normal ? Bounds : RestoreBounds;
            var screen = Screen.FromControl(this);
            WindowState = FormWindowState.Normal;
            FormBorderStyle = FormBorderStyle.None;
            Bounds = screen.Bounds;
        }
        fullscreen = !fullscreen;
        full.Text = fullscreen ? "退出  Esc" : "全屏  F11";
        ScaleLayout();
    }

    // Intercept the shortcut before a focused date field or button can consume Space.
    public bool PreFilterMessage(ref Message msg)
    {
        const int keyDown = 0x100;
        if (msg.Msg != keyDown || calendarOpen || ModifierKeys != Keys.None) return false;
        var target = Control.FromChildHandle(msg.HWnd);
        if (target == null || target.FindForm() != this) return false;
        Keys key = (Keys)msg.WParam.ToInt32();
        bool repeat = (msg.LParam.ToInt64() & (1L << 30)) != 0;
        switch (key)
        {
            case Keys.F11: if (!repeat) FullScreen(); return true;
            case Keys.Escape: if (overview) { ToggleOverview(); return true; } if (fullscreen) { FullScreen(); return true; } break;
            case Keys.Space: if (!repeat) Advance(); return true;
            case Keys.PageDown: case Keys.Right:
                if (calendar.Focused && key == Keys.Right) return false;
                if (!repeat && !overview) Advance();
                return true;
            case Keys.PageUp: case Keys.Left:
                if (calendar.Focused && key == Keys.Left) return false;
                if (!repeat) Previous();
                return true;
            case Keys.C: if (!repeat) ToggleComparison(); return true;
            case Keys.R: if (!repeat) ClearPrediction(); return true;
            case Keys.D: if (!repeat) SwitchSite(Supplement ? (DailyModels)models : extra); return true;
            case Keys.S: if (!repeat) ToggleOverview(); return true;
            case Keys.D1: case Keys.D2: case Keys.D3: case Keys.D4:
                if (calendar.Focused) return false;
                if (!repeat) SelectModel((int)key - (int)Keys.D1);
                return true;
        }
        return false;
    }

    private static void TextAt(Graphics g, string text, float x, float y, float w, float h, float size,
        Color color, bool bold = false, StringAlignment align = StringAlignment.Near)
    {
        using (var font = new Font("Microsoft YaHei UI", size, bold ? FontStyle.Bold : FontStyle.Regular, GraphicsUnit.Pixel))
        using (var brush = new SolidBrush(color))
        using (var format = new StringFormat { Alignment = align, LineAlignment = StringAlignment.Center,
            FormatFlags = StringFormatFlags.NoWrap, Trimming = StringTrimming.EllipsisCharacter })
            g.DrawString(text, font, brush, new RectangleF(x, y, w, h), format);
    }

    private static void Fill(Graphics g, Color color, float x, float y, float w, float h)
    {
        using (var brush = new SolidBrush(color)) g.FillRectangle(brush, x, y, w, h);
    }

    private static void Rule(Graphics g, float x, float y, float x2, float y2, Color color, float thickness = 1)
    {
        using (var pen = new Pen(color, thickness)) g.DrawLine(pen, x, y, x2, y2);
    }

    private static void PointMark(Graphics g, float x, float y, Color color, float radius)
    {
        using (var brush = new SolidBrush(color)) g.FillEllipse(brush, x-radius, y-radius, radius*2, radius*2);
    }

    private static string Num(double value) { return value.ToString("N2", Inv); }
    private static string Signed(double value) { return value.ToString("+0.000;-0.000;0.000", Inv); }

    protected override void OnPaint(PaintEventArgs e)
    {
        base.OnPaint(e);
        Graphics g = e.Graphics;
        if (zoom <= 0) return;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
        g.TranslateTransform(dx, dy);
        g.ScaleTransform(zoom, zoom);
        Fill(g, Header, 0, 0, W, 82);
        using (var pen = new Pen(Color.FromArgb(142, 230, 210), 3.1f) { StartCap = LineCap.Round, EndCap = LineCap.Round })
        {
            for (int row = 0; row < 3; row++)
            {
                int y = 33 + row * 9;
                g.DrawBezier(pen, 36, y, 49, y - 13, 56, y + 11, 70, y - 1);
            }
        }
        TextAt(g, "次日流量预报", 82, 13, 190, 53, 27, White, true);
        if (overview) { DrawOverview(g); return; }
        TextAt(g, "目标日", 36, 103, 77, 42, 19, Ink, true);
        TextAt(g, "输入截至  " + Date.AddDays(-1).ToString("yyyy-MM-dd", Inv), 695, 103, 445, 42, 19,
            Muted, false, StringAlignment.Far);
        g.TranslateTransform(0, 62);
        if (comparing) DrawComparison(g);
        else
        {
            Fill(g, White, 36, 165, 684, 428);
            Fill(g, White, 736, 165, 406, 428);
            DrawChart(g);
            if (selected == 3 && result != null) DrawExplanation(g);
            else DrawInputs(g);
        }
        string source = Supplement ? "补充实验    美国特拉华河 · 特伦顿站    /    USGS 01463500"
                                   : "主实验    闽江流域 · 南平断面    /    GloFAS 模拟日均流量";
        TextAt(g, source, 36, 611, 700, 34, 17, Accent, true);
        TextAt(g, (Supplement ? "模型 1、3 用本站数据重训" : "四个模型独立预报") +
            "    ·    2022–2023 年历史测试    ·    730 天    ·    m³/s", 36, 645, 700, 31, 16, Muted);
    }

    private void DrawInputs(Graphics g)
    {
        TextAt(g, Names[selected], 755, 183, 377, 36, 21, Ink, true);
        TextAt(g, "主要输入", 756, 230, 166, 30, 17, Accent, true);
        string descriptor = selected == 0 ? "前 7 天" : selected == 1 ? "4 个断面" :
            selected == 2 ? (Supplement ? "单站流量与日期" : "流量、降雨与气象") : "流量与降雨";
        TextAt(g, descriptor, 906, 230, 212, 30, 16, Muted, false, StringAlignment.Far);
        Rule(g, 758, 269, 1118, 269, Line);
        var f = active.Features[Index];
        string[] labels, values;
        double prior = Observed(Index - 1);
        if (selected == 0)
        {
            labels = Enumerable.Range(1, 7).Reverse().Select(i => Date.AddDays(-i).ToString("MM/dd", Inv) + (Supplement ? "   特伦顿流量" : "   南平流量")).ToArray();
            values = Enumerable.Range(1, 7).Reverse().Select(i => Num(Observed(Index-i)) + " m³/s").ToArray();
        }
        else if (Supplement)
        {
            labels = new[] { "前一日流量", "近 3 天平均流量", "近 7 天平均流量", "近 14 天平均流量", "近 28 天平均流量" };
            values = new[] { 0, 9, 10, 11, 12 }.Select(i => Num(f[i]) + " m³/s").ToArray();
        }
        else if (selected == 1)
        {
            labels = new[] { "南平流量", "南平日变化", "建瓯日变化", "邵武日变化", "三明日变化" };
            values = new[] { Num(prior) + " m³/s", Signed(prior - Observed(Index-2)) + " m³/s",
                Signed(f[0]) + " m³/s", Signed(f[1]) + " m³/s", Signed(f[2]) + " m³/s" };
        }
        else if (selected == 2)
        {
            labels = new[] { "南平流量", "流域日降雨量", "近 7 天累计降雨量", "日均气温", "平均相对湿度" };
            values = new[] { Num(prior) + " m³/s", Num(f[6]) + " mm", Num(f[7]) + " mm",
                Num(f[8]) + " °C", Num(f[9]) + " %" };
        }
        else
        {
            labels = new[] { "南平流量", "建瓯流量", "邵武流量", "三明流量", "建溪日降雨量" };
            values = new[] { Num(prior) + " m³/s", Num(f[3]) + " m³/s", Num(f[4]) + " m³/s",
                Num(f[5]) + " m³/s", Num(f[10]) + " mm" };
        }
        int spacing = labels.Length == 7 ? 43 : 58;
        for (int i = 0; i < labels.Length; i++)
        {
            int y = 276 + i * spacing;
            TextAt(g, labels[i], 755, y, 188, spacing, 17, Muted);
            TextAt(g, values[i], 936, y, 182, spacing, 18, Ink, true, StringAlignment.Far);
        }
    }

    private void DrawExplanation(Graphics g)
    {
        TextAt(g, Names[selected], 755, 183, 377, 36, 21, Ink, true);
        TextAt(g, "全局估计", 756, 236, 160, 34, 18, Muted);
        TextAt(g, result.Global.ToString("N3", Inv), 907, 232, 210, 40,
            25, Ink, true, StringAlignment.Far);
        TextAt(g, "局部修正", 756, 281, 160, 34, 18, Muted);
        TextAt(g, Signed(result.Correction), 907, 277, 210, 40,
            25, Teal, true, StringAlignment.Far);
        Rule(g, 758, 331, 1118, 331, Line);
        TextAt(g, "450 个相似日中的前 3 个", 756, 347, 239, 37, 17, Ink, true);
        TextAt(g, "全局残差", 980, 347, 138, 37, 16, Muted, false, StringAlignment.Far);
        for (int rank = 0; rank < 3; rank++)
        {
            int entry = result.Nearest[rank];
            int y = 386 + rank * 42;
            TextAt(g, RiverModels.TrainingStart.AddDays(entry).ToString("yyyy-MM-dd", Inv), 756, y, 200, 35, 18, Ink);
            TextAt(g, models.TrainingResidual(entry).ToString("+0.00;-0.00;0.00", Inv), 950, y, 168, 35,
                18, Teal, true, StringAlignment.Far);
        }
        TextAt(g, "残差 = 当天模拟值 − 全局拟合值", 756, 533, 375, 32, 15, Muted);
    }

}

internal static class Program
{
    [STAThread]
    private static int Main(string[] args)
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        bool check = args.Length == 2 && args[0] == "--self-test";
        if (check) Directory.CreateDirectory(args[1]);
        try
        {
            var models = new RiverModels();
            var extra = new DelawareModels();
            using (var window = new ForecastWindow(models, extra))
            {
                if (!check)
                {
                    Application.AddMessageFilter(window);
                    try { Application.Run(window); }
                    finally { Application.RemoveMessageFilter(window); }
                    return 0;
                }
                window.ShowInTaskbar = false;
                window.Opacity = 0;
                window.Show();
                window.Check(args[1]);
                extra.WriteValidation(args[1]);
                using (var writer = new StreamWriter(Path.Combine(args[1], "evaluated.csv")))
                {
                    writer.WriteLine("date,1,2,3,4,observed");
                    for (int i = 0; i < RiverModels.Days; i++)
                    {
                        var result = models.Predict(i);
                        writer.Write(RiverModels.Start.AddDays(i).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture));
                        foreach (double value in result.Values)
                            writer.Write("," + value.ToString("R", CultureInfo.InvariantCulture));
                        writer.WriteLine("," + models.Observed(i).ToString("R", CultureInfo.InvariantCulture));
                    }
                }
            }
            return 0;
        }
        catch (Exception exception)
        {
            if (check) File.WriteAllText(Path.Combine(args[1], "error.txt"), exception.ToString());
            else MessageBox.Show(exception.Message, "预报程序打开失败");
            return 1;
        }
    }
}
