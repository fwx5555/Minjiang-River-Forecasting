using System;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;

// Embed the submitted scoring tables alongside model parameters. No scores are typed into the UI.
internal sealed class SiteScores
{
    internal readonly int[] Models;
    private readonly double[,] scores = new double[4, 4];

    internal SiteScores(string resource, params int[] indices)
    {
        Models = indices;
        bool[,] seen = new bool[4, 2];
        using (var reader = new StreamReader(Assembly.GetExecutingAssembly().GetManifestResourceStream(resource)))
        {
            if (reader.ReadLine() != "period,model,n,rmse,mae,peak_rmse") throw new InvalidDataException(resource);
            string row;
            while ((row = reader.ReadLine()) != null)
            {
                string[] fields = row.Split(',');
                if (fields.Length != 6) throw new InvalidDataException(resource);
                int index = Array.FindIndex(new[] { "模型1", "模型2", "模型3", "模型4" }, name => name == fields[1]);
                bool validation = fields[0] == "validation_2021";
                int period = validation ? 0 : 1;
                if (!Models.Contains(index) || seen[index, period] ||
                    (!validation && fields[0] != "test_2022_23") || fields[2] != (validation ? "365" : "730"))
                    throw new InvalidDataException(resource);
                seen[index, period] = true;
                for (int c = 0; c < (validation ? 1 : 3); c++)
                {
                    double value = double.Parse(fields[c + 3], CultureInfo.InvariantCulture);
                    if (!(value >= 0) || double.IsInfinity(value)) throw new InvalidDataException(resource);
                    scores[index, c + period] = value;
                }
            }
        }
        foreach (int index in Models)
            if (!seen[index, 0] || !seen[index, 1]) throw new InvalidDataException(resource);
    }

    internal double At(int index, int column) { return scores[index, column]; }
    internal int Best(int column) { return Models.OrderBy(i => scores[i, column]).First(); }
}

internal sealed partial class ForecastWindow
{
    private readonly SiteScores nanpingScores = new SiteScores("nanping.csv", 0, 1, 2, 3);
    private readonly SiteScores trentonScores = new SiteScores("trenton.csv", 0, 2);
    private SiteScores Scores { get { return Supplement ? trentonScores : nanpingScores; } }

    // Single-day and multi-year errors can rank the same models differently.
    private void DrawComparison(Graphics g)
    {
        int[] subset = Scores.Models;
        Fill(g, White, 36, 165, 1106, 428);
        TextAt(g, StationName + "   ·   当日预报对比", 59, 180, 540, 43, 23, Ink, true);
        TextAt(g, LabelName + "    " + (revealed ? Num(Observed(Index)) : "待揭晓"), 620, 180, 490,
            43, 21, Accent, true, StringAlignment.Far);
        string[] headings = { "模型", "当日预报", "当日绝对误差", "730 天 RMSE" };
        int[] x = { 61, 446, 668, 898 };
        Fill(g, Paper, 60, 238, 1054, 41);
        for (int i = 0; i < 4; i++)
            TextAt(g, headings[i], x[i] + 7, 239, i == 0 ? 375 : 195, 38, 17, Muted, false,
                i == 0 ? StringAlignment.Near : StringAlignment.Far);
        int today = revealed ? subset.OrderBy(i => Error(i)).First() : -1;
        int overall = Scores.Best(1);
        int step = Supplement ? 88 : 61;
        for (int row = 0; row < subset.Length; row++)
        {
            int i = subset[row], y = 280 + step * row;
            Rule(g, 60, y + step, 1114, y + step, Line);
            TextAt(g, Names[i], 68, y, 382, step, 20, Ink, true);
            TextAt(g, Num(result.Values[i]), x[1] + 7, y, 195, step, 23, Ink, true, StringAlignment.Far);
            if (i == today) Fill(g, Peach, x[2] + 12, y + 5, 203, step - 10);
            TextAt(g, revealed ? Num(Error(i)) : "—", x[2] + 7, y, 195, step,
                23, i == today ? Copper : Ink, true, StringAlignment.Far);
            if (i == overall) Fill(g, Tint, x[3] + 12, y + 5, 203, step - 10);
            TextAt(g, Num(Scores.At(i, 1)), x[3] + 7, y, 195, step, 22,
                overall == i ? Accent : Muted, overall == i, StringAlignment.Far);
        }
        int note = Supplement ? 470 : 536;
        if (revealed) TextAt(g, "当日误差最小    模型 " + (today + 1), 63, note, 475, 38, 18, Copper, true);
        TextAt(g, "730 天 RMSE 最低    模型 " + (overall + 1), 580, note, 531, 38, 18, Accent, true, StringAlignment.Far);
        if (Supplement)
            TextAt(g, "本次只选取了特伦顿站的流量记录。模型 2、4 还需要上游站点或降雨数据。", 63, 527, 1048, 40, 17, Muted);
    }

    private void DrawOverview(Graphics g)
    {
        TextAt(g, "两地实验成绩", 34, 92, 280, 52, 25, Ink, true);
        TextAt(g, "验证期   2021 年  ·  365 天         测试期   2022–2023 年  ·  730 天", 320, 95, 820, 47, 18, Muted, false, StringAlignment.Far);
        ScoreTable(g, 153, nanpingScores, "主数据集    闽江流域 · 南平断面",
            "GloFAS 模拟流量    /    四种模型独立训练", Teal, Pale);
        ScoreTable(g, 460, trentonScores, "额外数据集    美国特拉华河 · 特伦顿站",
            "USGS 01463500    /    用本站历史流量重训模型 1 和 3", Blue, Ice);
        TextAt(g, "同一站点内各列最低误差以底色标出。高流量日指测试期流量达到本站第 95 百分位的日期。", 35, 672, 1110, 36, 17, Muted);
        TextAt(g, "单位  m³/s       ·       模型 2 和 4 需要多站或降雨数据，仅在闽江流域评估。", 35, 707, 1110, 33, 16, Muted);
    }

    private void ScoreTable(Graphics g, int top, SiteScores site, string title, string detail, Color accent, Color tint)
    {
        const int rowHeight = 46;
        int height = 104 + rowHeight * site.Models.Length;
        Fill(g, White, 36, top, 1106, height);
        Fill(g, accent, 36, top, 6, 53);
        TextAt(g, title, 56, top, 525, 53, 21, accent, true);
        TextAt(g, detail, 553, top, 567, 53, 16, Muted, false, StringAlignment.Far);
        string[] headings = { "验证 RMSE", "测试 RMSE", "测试 MAE", "高流量日 RMSE" };
        int[] right = { 579, 754, 910, 1117 };
        int h = top + 54;
        Fill(g, Paper, 55, h, 1066, 37);
        TextAt(g, "模型", 62, h, 330, 37, 16, Muted);
        for (int i = 0; i < 4; i++)
            TextAt(g, headings[i], right[i] - 182, h, 174, 37, 16, Muted, false, StringAlignment.Far);
        for (int row = 0; row < site.Models.Length; row++)
        {
            int model = site.Models[row], y = h + 38 + row * rowHeight;
            TextAt(g, Names[model], 62, y, 375, rowHeight, 18, Ink, true);
            for (int c = 0; c < 4; c++)
            {
                bool best = site.Best(c) == model;
                if (best) Fill(g, tint, right[c] - 124, y + 3, 124, rowHeight - 6);
                TextAt(g, Num(site.At(model, c)), right[c] - 150, y, 142, rowHeight, 21,
                    best ? accent : Ink, best, StringAlignment.Far);
            }
        }
    }
}
