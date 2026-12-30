using System;
using System.IO;
using System.IO.Compression;
using System.Reflection;

internal sealed class Prediction
{
    // Keep the same model numbers on both rivers. An untrained model has no forecast.
    internal readonly double[] Values = { double.NaN, double.NaN, double.NaN, double.NaN };
    internal int[] Nearest;
    internal double Global, Correction;
}

// Both experiments use the same algorithms, but each instance loads its own fitted
// parameters, historical series and standardized inputs from the corresponding river.
internal abstract class DailyModels
{
    internal static readonly DateTime Start = new DateTime(2022, 1, 1);
    internal const int Days = 730;
    internal const int History = 14;
    private double[] series, cycleParams, cycleWeights, cycleTable;
    private double[] hiddenBias, outputWeights, outputParams;
    private double[][] networkX, networkWeights;
    internal double[][] Features { get; private set; }

    protected static BinaryReader OpenResource(string name)
    {
        var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(name);
        if (stream == null) throw new InvalidDataException("缺少演示数据 " + name);
        return new BinaryReader(new GZipStream(stream, CompressionMode.Decompress));
    }

    protected static double[][] Read(BinaryReader reader, int rows, int columns = 0)
    {
        int height = reader.ReadInt32(), width = reader.ReadInt32();
        if (height != rows || width < 1 || (columns != 0 && width != columns))
            throw new InvalidDataException("演示数据维度不匹配");
        columns = width;
        var values = new double[rows][];
        for (int row = 0; row < rows; row++)
        {
            values[row] = new double[columns];
            byte[] buffer = reader.ReadBytes(columns * 8);
            if (buffer.Length != columns * 8) throw new EndOfStreamException();
            Buffer.BlockCopy(buffer, 0, values[row], 0, buffer.Length);
        }
        return values;
    }

    protected void ReadCycle(BinaryReader reader)
    {
        series = Read(reader, 1, History + Days)[0];
        cycleParams = Read(reader, 1, 4)[0];
        cycleWeights = Read(reader, 1, 7)[0];
        cycleTable = Read(reader, 1, 7)[0];
    }

    protected void ReadNetwork(BinaryReader reader)
    {
        networkX = Read(reader, Days);
        networkWeights = Read(reader, 24, networkX[0].Length);
        hiddenBias = Read(reader, 1, 24)[0];
        outputWeights = Read(reader, 1, 24)[0];
        outputParams = Read(reader, 1, 3)[0];
    }

    protected void ReadFeatures(BinaryReader reader, int columns)
    {
        Features = Read(reader, Days, columns);
    }

    internal double Observed(int day) { return series[History + day]; }

    protected static double Dot(double[] a, double[] b)
    {
        double value = 0;
        for (int j = 0; j < a.Length; j++) value += a[j] * b[j];
        return value;
    }

    private double Cycle(int day)
    {
        int phase = ((int)cycleParams[3] + day) % 7;
        double sum = cycleParams[2] + cycleTable[phase];
        for (int i = 0; i < 7; i++)
        {
            double lag = (Observed(day - 7 + i) - cycleParams[0]) / cycleParams[1];
            sum += cycleWeights[i] * (lag - cycleTable[(phase + i) % 7]);
        }
        return Math.Max(0, sum * cycleParams[1] + cycleParams[0]);
    }

    private double Network(int day, double previous)
    {
        double sum = outputParams[0];
        for (int i = 0; i < hiddenBias.Length; i++)
        {
            double activation = Math.Max(0, hiddenBias[i] + Dot(networkX[day], networkWeights[i]));
            sum += activation * outputWeights[i];
        }
        double increment = sum * outputParams[2] + outputParams[1];
        return Math.Max(0, previous + increment * Math.Sqrt(100 + previous));
    }

    internal virtual Prediction Predict(int day)
    {
        if (day < 0 || day >= Days) throw new ArgumentOutOfRangeException("day");
        var result = new Prediction();
        result.Values[0] = Cycle(day);
        result.Values[2] = Network(day, Observed(day - 1));
        return result;
    }
}

internal sealed class RiverModels : DailyModels
{
    internal static readonly DateTime TrainingStart = new DateTime(2014, 2, 1);
    internal const int K = 450;
    private readonly double[] tributaryWeights, globalWeights, flowScale, residual, residualFlow;
    private readonly double[][] tributaryX, globalX, states, queries, localX, localQueries;
    private readonly double tributaryBias, globalBias;

    internal RiverModels()
    {
        int trainingDays = (Start - TrainingStart).Days;
        using (var reader = OpenResource("model.gz"))
        {
            ReadCycle(reader);
            tributaryBias = Read(reader, 1, 1)[0][0];
            tributaryWeights = Read(reader, 1)[0];
            tributaryX = Read(reader, Days, tributaryWeights.Length);
            ReadNetwork(reader);
            globalBias = Read(reader, 1, 1)[0][0];
            globalWeights = Read(reader, 1)[0];
            globalX = Read(reader, Days, globalWeights.Length);
            flowScale = Read(reader, 1, Days)[0];
            states = Read(reader, trainingDays);
            queries = Read(reader, Days, states[0].Length);
            localX = Read(reader, trainingDays);
            localQueries = Read(reader, Days, localX[0].Length);
            residual = Read(reader, 1, trainingDays)[0];
            residualFlow = Read(reader, 1, trainingDays)[0];
            ReadFeatures(reader, 11);
        }
    }

    internal double TrainingResidual(int index) { return residualFlow[index]; }
    internal int LibrarySize { get { return states.Length; } }

    // The positive ridge penalty guarantees a positive definite matrix. Solve by Cholesky.
    private static double[] Solve(double[,] matrix, double[] rhs)
    {
        int n = rhs.Length;
        for (int i = 0; i < n; i++)
        {
            for (int j = 0; j <= i; j++)
            {
                double entry = matrix[i, j];
                for (int k = 0; k < j; k++) entry -= matrix[i, k] * matrix[j, k];
                matrix[i, j] = i == j ? Math.Sqrt(entry) : entry / matrix[j, j];
            }
            for (int j = 0; j < i; j++) rhs[i] -= matrix[i, j] * rhs[j];
            rhs[i] /= matrix[i, i];
        }
        for (int i = n - 1; i >= 0; i--)
        {
            for (int j = i + 1; j < n; j++) rhs[i] -= matrix[j, i] * rhs[j];
            rhs[i] /= matrix[i, i];
        }
        return rhs;
    }

    private double LocalAdjustment(int day, Prediction result)
    {
        // The 450 nearest days are selected anew from the pre-2022 training library.
        var distance = new double[states.Length];
        var order = new int[states.Length];
        double[] state = queries[day];
        for (int i = 0; i < states.Length; i++)
        {
            order[i] = i;
            for (int j = 0; j < state.Length; j++)
            {
                double d = state[j] - states[i][j];
                distance[i] += d * d;
            }
        }
        Array.Sort(distance, order);
        result.Nearest = new int[] { order[0], order[1], order[2] };
        int n = localQueries[day].Length;
        var weights = new double[K];
        var mean = new double[n];
        double total = 0, meanZ = 0;
        for (int i = 0; i < K; i++)
        {
            weights[i] = Math.Exp(-2 * distance[i] / (distance[K - 1] + 1e-10));
            total += weights[i];
        }
        for (int i = 0; i < K; i++)
        {
            weights[i] /= total;
            meanZ += weights[i] * residual[order[i]];
            for (int j = 0; j < n; j++) mean[j] += weights[i] * localX[order[i]][j];
        }

        // Fit a weighted local regression to the standardized training residuals.
        var matrix = new double[n, n];
        var rhs = new double[n];
        for (int i = 0; i < K; i++)
        {
            double[] x = localX[order[i]];
            for (int j = 0; j < n; j++)
            {
                double weighted = weights[i] * (x[j] - mean[j]);
                rhs[j] += weighted * (residual[order[i]] - meanZ);
                for (int k = 0; k <= j; k++) matrix[j, k] += weighted * (x[k] - mean[k]);
            }
        }
        for (int j = 0; j < n; j++) matrix[j, j] += 0.3;
        var slope = Solve(matrix, rhs);
        double correction = meanZ;
        for (int j = 0; j < n; j++) correction += (localQueries[day][j] - mean[j]) * slope[j];
        return correction;
    }

    internal override Prediction Predict(int day)
    {
        var result = base.Predict(day);
        double previous = Observed(day - 1);
        result.Values[1] = Math.Max(0, previous + (tributaryBias + Dot(tributaryX[day], tributaryWeights)));
        result.Global = previous + flowScale[day] * (globalBias + Dot(globalX[day], globalWeights));
        result.Correction = flowScale[day] * LocalAdjustment(day, result);
        result.Values[3] = Math.Max(0, result.Global + result.Correction);
        return result;
    }
}
