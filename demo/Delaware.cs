using System;
using System.Globalization;
using System.IO;

// 特拉华河特伦顿站 USGS 01463500。模型 1 和模型 3 在本站独立训练。
// 观测序列只有一个站，不能提供模型 2 和模型 4 所需的上游及降雨资料。
internal sealed class DelawareModels : DailyModels
{
    private readonly double[] flags;

    internal DelawareModels()
    {
        using (var reader = OpenResource("extra.gz"))
        {
            ReadCycle(reader);
            ReadNetwork(reader);
            // 流量滞后 1–7、14、28 天，近 3、7、14、28 天均值，年内周期 sin、cos。
            ReadFeatures(reader, 15);
            flags = Read(reader, 1, History + Days)[0];
        }
        for (int i = 0; i < flags.Length; i++)
            if (flags[i] != 0 && flags[i] != 1 && flags[i] != 2)
                throw new InvalidDataException("未知的 USGS 日均流量标记");
    }

    // 来源标记只用于展示，不参与预测。0 无标记，1 估算，2 插值。
    internal int Qualifier(int day) { return (int)flags[History + day]; }
    internal bool IsEstimated(int day) { return Qualifier(day) == 1; }

    internal void WriteValidation(string checkDirectory)
    {
        using (var writer = new StreamWriter(Path.Combine(checkDirectory, "extra_evaluated.csv")))
        {
            writer.WriteLine("date,1,3,observed");
            for (int day = 0; day < Days; day++)
            {
                var values = Predict(day).Values;
                if (!double.IsNaN(values[1]) || !double.IsNaN(values[3]))
                    throw new InvalidDataException("特拉华河补充实验仅包含模型 1 和模型 3");
                writer.WriteLine(string.Format(CultureInfo.InvariantCulture,
                    "{0:yyyy-MM-dd},{1:R},{2:R},{3:R}",
                    Start.AddDays(day), values[0], values[2], Observed(day)));
            }
        }
    }
}
