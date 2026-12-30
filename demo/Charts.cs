using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Linq;
using System.Windows.Forms;

internal sealed partial class ForecastWindow
{
    private const float PlotLeft = 128, PlotRight = 666, PlotTop = 248, PlotBottom = 410;
    private const float StepX = (PlotRight - PlotLeft) / DailyModels.History;
    private int hover = -1;

    // The target's slot is never selectable, even with a mouse at the right edge.
    protected override void OnMouseMove(MouseEventArgs e)
    {
        base.OnMouseMove(e);
        if (zoom <= 0 || overview || comparing) return;
        float x = (e.X - dx) / zoom, y = (e.Y - dy) / zoom - 62;
        int slot = (int)Math.Round((x - PlotLeft) / StepX);
        if (slot < 0 || slot >= DailyModels.History || y < PlotTop - 7 || y > PlotBottom + 6) slot = -1;
        if (slot != hover) { hover = slot; Invalidate(); }
    }

    protected override void OnMouseLeave(EventArgs e)
    {
        base.OnMouseLeave(e);
        if (hover >= 0) { hover = -1; Invalidate(); }
    }

    private void DrawChart(Graphics g)
    {
        TextAt(g, StationName + "日均流量", 57, 181, 229, 39, 22, Ink, true);
        TextAt(g, "m³/s", 253, 183, 87, 38, 16, Muted);
        var values = Enumerable.Range(Index - DailyModels.History, DailyModels.History).Select(Observed).ToArray();
        if (hover < 0)
        {
            PointMark(g, 386, 201, Accent, 5);
            TextAt(g, "前 14 天", 398, 181, 89, 38, 16, Muted);
            PointMark(g, 503, 201, Copper, 5);
            TextAt(g, "预报", 515, 181, 65, 38, 16, Muted);
            PointMark(g, 596, 201, Ink, 5);
            TextAt(g, Supplement ? "站点值" : "模拟值", 608, 181, 90, 38, 16, Muted);
        }
        else
        {
            int lag = DailyModels.History - hover;
            int flag = Supplement ? extra.Qualifier(Index - lag) : 0;
            string note = flag == 1 ? "  估算" : flag == 2 ? "  插值" : "";
            string detail = Date.AddDays(-lag).ToString("yyyy-MM-dd", Inv) + "     " + Num(values[hover]) + " m³/s" + note;
            TextAt(g, detail, 334, 181, 362, 39, 18, Accent, true, StringAlignment.Far);
        }
        double low = values.Min(), high = values.Max();
        if (result != null)
        {
            low = Math.Min(low, result.Values[selected]);
            high = Math.Max(high, result.Values[selected]);
        }
        if (revealed) { low = Math.Min(low, Observed(Index)); high = Math.Max(high, Observed(Index)); }
        // Use round grid labels. The y-axis is determined by the points already on screen.
        double margin = Math.Max(1, (high - low) * .09);
        low = Math.Max(0, low - margin);
        high += margin;
        double magnitude = Math.Pow(10, Math.Floor(Math.Log10((high - low) / 4)));
        double interval = new[] { 1.0, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10 }
            .Select(n => n * magnitude).First(t => t >= (high - low) / 4 - 1e-10);
        low = interval * Math.Floor(low / interval);
        int ticks = (int)Math.Ceiling((high - low) / interval - 1e-10);
        high = low + interval * ticks;
        Func<double, float> py = value => PlotBottom - (float)((value - low) / (high - low)) * (PlotBottom - PlotTop);
        Fill(g, Color.FromArgb(255, 246, 235), PlotRight - StepX / 2, PlotTop, StepX, PlotBottom - PlotTop);
        for (int tick = 0; tick <= ticks; tick++)
        {
            double value = low + interval * tick;
            float y = py(value);
            Rule(g, PlotLeft, y, PlotRight + 19, y, Line);
            TextAt(g, value.ToString(interval % 1 == 0 ? "N0" : "N1", Inv), 39, y - 13, 78, 26, 15, Muted, false, StringAlignment.Far);
        }
        var points = values.Select((v, i) => new PointF(PlotLeft + StepX * i, py(v))).ToArray();
        var last = points[points.Length - 1];
        using (var path = new GraphicsPath())
        using (var area = new LinearGradientBrush(new PointF(0, PlotTop), new PointF(0, PlotBottom),
            Color.FromArgb(74, Accent), Color.FromArgb(3, Accent)))
        {
            path.AddLines(points);
            path.AddLine(last.X, PlotBottom, PlotLeft, PlotBottom);
            path.CloseFigure();
            g.FillPath(area, path);
        }
        using (var pen = new Pen(Accent, 3.2f) { LineJoin = LineJoin.Round }) g.DrawLines(pen, points);
        foreach (var p in points) PointMark(g, p.X, p.Y, Accent, 3.5f);
        if (hover >= 0)
        {
            var p = points[hover];
            Rule(g, p.X, PlotTop, p.X, PlotBottom, Color.FromArgb(110, Accent), 1.7f);
            PointMark(g, p.X, p.Y, White, 8);
            PointMark(g, p.X, p.Y, Accent, 6);
        }
        if (result != null)
        {
            float y = py(result.Values[selected]);
            using (var pen = new Pen(Copper, 2.8f) { DashStyle = DashStyle.Dash })
                g.DrawLine(pen, last, new PointF(PlotRight, y));
            PointMark(g, PlotRight, y, Copper, 8);
            if (revealed)
            {
                float actual = py(Observed(Index));
                if (Math.Abs(y - actual) > 15)
                    Rule(g, PlotRight, y, PlotRight, actual, Copper, 1.7f);
                PointMark(g, PlotRight, actual, White, 6);
                PointMark(g, PlotRight, actual, Ink, 4.6f);
            }
        }
        foreach (int mark in new[] { 0, 4, 8, 12, 14 })
            TextAt(g, Date.AddDays(mark - DailyModels.History).ToString("MM/dd", Inv), PlotLeft + StepX * mark - 36, 415, 72, 28, 15,
                mark == 14 ? Copper : Muted, mark == 14, StringAlignment.Center);
        Rule(g, 59, 456, 695, 456, Line);
        DrawFigures(g, values);
    }

    private void DrawFigures(Graphics g, double[] history)
    {
        double previous = history.Last();
        string forecast = "模型 " + (selected + 1) + " 预报";
        string[] titles, numbers;
        if (result == null)
        {
            titles = new[] { "前一日流量", "前一日增减", "近 7 天均值" };
            numbers = new[] { Num(previous), Change(previous - history[history.Length - 2]),
                Num(history.Skip(history.Length - 7).Average()) };
        }
        else if (!revealed)
        {
            titles = new[] { forecast, "前一日流量", "预计增减" };
            numbers = new[] { Num(result.Values[selected]), Num(previous), Change(result.Values[selected] - previous) };
        }
        else
        {
            titles = new[] { forecast, LabelName, "绝对误差" };
            numbers = new[] { Num(result.Values[selected]), Num(Observed(Index)), Num(Error(selected)) };
        }
        for (int i = 0; i < 3; i++)
        {
            int x = 56 + i * 222;
            if (i > 0) Rule(g, x - 11, 480, x - 11, 556, Line);
            TextAt(g, titles[i], x + 2, 470, 211, 31, 17, Muted);
            TextAt(g, numbers[i], x, 503, 209, 60, numbers[i].Length >= 8 ? 32 : 38,
                i == 0 ? (result == null ? Accent : Copper) : Ink, true);
        }
    }

    private static string Change(double delta)
    {
        return delta.ToString("+#,##0.00;-#,##0.00;0.00", Inv);
    }
}
