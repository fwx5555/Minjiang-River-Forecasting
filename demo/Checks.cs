using System;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Windows.Forms;

internal sealed partial class ForecastWindow
{
    internal void Check(string folder)
    {
        Action<bool, string> check = (ok, item) => { if (!ok) throw new Exception(item); };
        check(result == null && !revealed, "startup");
        Preview(folder, "start");
        for (int i = 0; i < 4; i++)
        {
            tabs[i].PerformClick();
            check(selected == i && result == null && !revealed, "switch inputs");
            Preview(folder, "input" + (i+1));
        }
        next.PerformClick();
        check(result != null && !revealed && Num(result.Values[3]) == "124.60", "first forecast");
        Preview(folder, "forecast");
        for (int i = 0; i < 4; i++)
        {
            tabs[i].PerformClick();
            check(selected == i && !revealed && tabs[i].Text.Contains(Num(result.Values[i])), "switch predictions");
        }
        compare.PerformClick();
        check(comparing && !revealed, "hidden in comparison");
        compare.PerformClick();
        next.PerformClick();
        check(revealed && Num(models.Observed(Index)) == "127.23", "label");
        Preview(folder, "reveal");
        rise.PerformClick();
        check(Index == 164 && !revealed && result == null, "new date cleared");
        next.PerformClick();
        next.PerformClick();
        Preview(folder, "rise");
        compare.PerformClick();
        Preview(folder, "compare");
        tabs[2].PerformClick();
        check(selected == 2 && revealed && !comparing, "switch after reveal");
        Preview(folder, "network");
        tabs[3].PerformClick();
        reset.PerformClick();
        check(!comparing && result == null && !revealed, "reset");
        Choose(calendar.MaxDate);
        var msg = Message.Create(calendar.Handle, 0x100, (IntPtr)Keys.Space, IntPtr.Zero);
        check(PreFilterMessage(ref msg), "calendar accepted space");
        check(!revealed && Num(result.Values[3]) == "172.02", "keyboard prediction at end");
        msg.LParam = new IntPtr(1 << 30);
        check(PreFilterMessage(ref msg) && !revealed, "holding space does not reveal");
        msg = Message.Create(next.Handle, 0x100, (IntPtr)Keys.Space, IntPtr.Zero);
        PreFilterMessage(ref msg);
        check(revealed, "keyboard reveal");
        msg.WParam = (IntPtr)Keys.C;
        PreFilterMessage(ref msg);
        check(comparing && revealed, "keyboard comparison");
        msg.WParam = (IntPtr)Keys.F11;
        PreFilterMessage(ref msg);
        check(fullscreen, "full screen");
        msg.WParam = (IntPtr)Keys.Escape;
        PreFilterMessage(ref msg);
        check(!fullscreen, "escape");
        example.PerformClick();
        check(Index == 0 && result == null && !revealed, "example");
        foreach (var forward in new[] { Keys.PageDown, Keys.Right, Keys.Space })
        {
            var click = Message.Create(next.Handle, 0x100, (IntPtr)forward, IntPtr.Zero);
            for (int i = 1; i <= 4; i++)
            {
                check(PreFilterMessage(ref click) && result != null && revealed == (i >= 2) &&
                    comparing == (i >= 3) && overview == (i == 4), "presentation forward " + i);
            }
            if (forward != Keys.Space)
                check(PreFilterMessage(ref click) && overview, "no rollover from scores");
            click.WParam = (IntPtr)(forward == Keys.Right ? Keys.Left : Keys.PageUp);
            for (int i = 3; i >= 0; i--)
            {
                check(PreFilterMessage(ref click) && (result != null) == (i > 0) && revealed == (i >= 2) &&
                    comparing == (i == 3) && !overview, "presentation backward " + i);
            }
        }
        scores.PerformClick();
        check(overview && !calendar.Visible && !tabs[0].Visible && result == null, "overview did not run forecast");
        Preview(folder, "overview");
        extraSite.PerformClick();
        check(!overview && Supplement && !revealed && result == null && selected == 2 && tabs[0].Visible &&
            !tabs[1].Visible && tabs[2].Visible && !tabs[3].Visible && LabelName == "USGS 站点值", "extra startup");
        check(tabs[0].Text.Contains("121.73") && tabs[2].Text.Contains("120.87"), "model scores");
        Preview(folder, "extra");
        tabs[0].PerformClick();
        Preview(folder, "extra_cycle");
        int mouseY = (int)(dy + zoom * (PlotTop + 80 + 62));
        OnMouseMove(new MouseEventArgs(MouseButtons.None, 0, (int)(dx + zoom * (PlotRight - StepX)), mouseY, 0));
        check(hover == 13, "hover previous day");
        Preview(folder, "hover");
        OnMouseMove(new MouseEventArgs(MouseButtons.None, 0, (int)(dx + zoom * PlotRight), mouseY, 0));
        check(hover == -1, "hover cannot access label");
        next.PerformClick();
        check(!revealed && Num(result.Values[0]) == "285.49" && LabelName == "USGS 站点值", "extra forecast");
        tabs[2].PerformClick();
        next.PerformClick();
        check(revealed && LabelName == "USGS 估算值" && Num(result.Values[2]) == "294.67", "estimated target");
        Preview(folder, "extra_reveal");
        next.PerformClick();
        check(comparing && revealed, "third advance");
        Preview(folder, "extra_compare");
        scores.PerformClick();
        scores.PerformClick();
        check(comparing && revealed && Supplement, "overview restores comparison");
        rise.PerformClick();
        check(Date == new DateTime(2023, 12, 19) && result == null && !revealed &&
            Observed(Index) > Observed(Index - 1), "Trenton rising day");
        compare.PerformClick();
        check(!revealed && comparing, "Trenton comparison initially blind");
        next.PerformClick();
        tabs[2].PerformClick();
        check(revealed && LabelName == "USGS 站点值", "USGS unflagged");
        Preview(folder, "extra_rise");
        Choose(new DateTime(2023, 9, 26));
        next.PerformClick();
        check(LabelName == "USGS 站点值", "interpolation label hidden");
        next.PerformClick();
        check(LabelName == "USGS 插值", "interpolation label shown");
        Preview(folder, "extra_interpolated");
        mainSite.PerformClick();
        check(Date == new DateTime(2023, 9, 26) && !Supplement && selected == 3 && result == null && !revealed &&
            tabs.All(t => t.Visible) && LabelName == "GloFAS 模拟值", "return clears Trenton labels and restores main selection");
        rise.PerformClick();
        next.PerformClick();
        next.PerformClick();
        msg = Message.Create(next.Handle, 0x100, (IntPtr)Keys.D, IntPtr.Zero);
        check(PreFilterMessage(ref msg) && Supplement && !revealed && result == null &&
            Date == new DateTime(2022, 6, 14) && rise.BackColor == White, "switch site shortcut");
        msg.WParam = (IntPtr)Keys.D4;
        check(PreFilterMessage(ref msg) && selected == 2, "unavailable model blocked");
        msg.WParam = (IntPtr)Keys.D1;
        check(PreFilterMessage(ref msg) && selected == 0, "model shortcut");
        msg.WParam = (IntPtr)Keys.S;
        check(PreFilterMessage(ref msg) && overview, "overview shortcut");
        // Confirm that a change of day never leaves the last site's result on screen.
        foreach (DailyModels station in new DailyModels[] { models, extra })
        {
            SwitchSite(station);
            foreach (var date in new[] { calendar.MinDate, calendar.MaxDate, RisingDay })
            {
                Choose(date);
                foreach (int model in Scores.Models)
                {
                    SelectModel(model);
                    if (result == null) Advance();
                    check(!revealed && tabs[model].Text.Contains(Num(result.Values[model])), "scoped tab caption");
                }
                Advance();
                check(revealed && Scores.Models.All(i => !double.IsNaN(Error(i))), "all displayed errors valid");
                shuffle.PerformClick();
                check(Date != date && result == null && !revealed && !comparing, "random date reset");
            }
        }
        mainSite.PerformClick();
        tabs[3].PerformClick();
        example.PerformClick();
        ClientSize = new Size(1000, 580);
        Preview(folder, "projector");
        shuffle.PerformClick();
        check(Index > 0 && !revealed, "shuffle");
        rise.PerformClick();
        next.PerformClick();
        next.PerformClick();
        Preview(folder, "small_rise");
        scores.PerformClick();
        Preview(folder, "small_overview");
        extraSite.PerformClick();
        Preview(folder, "small_extra");
        ClientSize = new Size(800, 504);
        mainSite.PerformClick();
        next.PerformClick();
        Preview(folder, "minimum");
        ClientSize = new Size(1366, 768);
        extraSite.PerformClick();
        rise.PerformClick();
        next.PerformClick();
        next.PerformClick();
        Preview(folder, "wide");
        scores.PerformClick();
        Preview(folder, "wide_scores");
    }

    private void Preview(string folder, string name)
    {
        using (var image = new Bitmap(Width, Height))
        {
            DrawToBitmap(image, new Rectangle(0, 0, Width, Height));
            image.Save(Path.Combine(folder, name + ".png"), System.Drawing.Imaging.ImageFormat.Png);
        }
    }
}
