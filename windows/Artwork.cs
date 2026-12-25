using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;

// Source-only assets. The WPF layer adds the live colour on the white diffuser.
internal static class Artwork
{
    static GraphicsPath Round(float x, float y, float w, float h, float r)
    {
        var path = new GraphicsPath();
        float d = r * 2;
        path.AddArc(x, y, d, d, 180, 90);
        path.AddArc(x + w - d, y, d, d, 270, 90);
        path.AddArc(x + w - d, y + h - d, d, d, 0, 90);
        path.AddArc(x, y + h - d, d, d, 90, 90);
        path.CloseFigure();
        return path;
    }

    static void Bar(Graphics g, float x, int top, int bottom, Color head, Color middle, Color tail)
    {
        for (int i = 50; i >= 0; i--)
        {
            float radius = 20.5f + i * i * .071f;
            int alpha = 2 + (50 - i) / 4;
            using (var brush = new LinearGradientBrush(new PointF(x, top - radius), new PointF(x, bottom + radius),
                Color.FromArgb(alpha, middle), Color.FromArgb(alpha, tail)))
            using (var pen = new Pen(brush, radius * 2))
            {
                pen.StartCap = pen.EndCap = LineCap.Round;
                g.DrawLine(pen, x, top + 20.5f, x, bottom - 20.5f);
            }
        }
        using (var brush = new LinearGradientBrush(new PointF(x, top - 1), new PointF(x, bottom + 1), head, tail))
        using (var pen = new Pen(brush, 41))
        {
            brush.InterpolationColors = new ColorBlend {
                Colors = new[] { head, middle, tail }, Positions = new[] { 0f, .4f, 1f }
            };
            pen.Brush = brush;
            pen.StartCap = pen.EndCap = LineCap.Round;
            g.DrawLine(pen, x, top + 20.5f, x, bottom - 20.5f);
        }
    }

    static void Brand(Graphics g)
    {
        g.SmoothingMode = SmoothingMode.AntiAlias;
        using (var box = Round(0, 0, 1024, 1024, 220))
        using (var bg = new LinearGradientBrush(new Point(0, 0), new Point(1024, 1024),
            Color.FromArgb(28, 47, 85), Color.FromArgb(14, 30, 62)))
            g.FillPath(bg, box);
        Color aqua = Color.FromArgb(12, 245, 255);
        Bar(g, 357, 401, 658, Color.FromArgb(176, 255, 255), aqua, Color.FromArgb(0, 161, 255));
        Bar(g, 512, 253, 720, Color.FromArgb(195, 255, 255), aqua, Color.FromArgb(22, 71, 255));
        Bar(g, 667, 401, 658, Color.FromArgb(255, 216, 255), Color.FromArgb(208, 111, 255), Color.FromArgb(127, 54, 255));
    }

    static void Device(Graphics g)
    {
        g.SmoothingMode = SmoothingMode.AntiAlias;
        using (var lid = Round(0, 0, 725, 390, 39))
        using (var transform = new Matrix(.826f, -.308f, .563f, .452f, 77, 285))
        {
            lid.Transform(transform);
            using (var side = new LinearGradientBrush(new Point(76, 0), new Point(900, 0), Color.White, Color.Gray))
            using (var offset = new Matrix())
            {
                side.InterpolationColors = new ColorBlend {
                    Colors = new[] { Color.Silver, Color.Gainsboro, Color.FromArgb(179, 182, 188),
                        Color.FromArgb(195, 198, 202), Color.FromArgb(165, 169, 174) },
                    Positions = new[] { 0f, .23f, .268f, .3f, 1f }
                };
                offset.Translate(0, 115);
                lid.Transform(offset);
                offset.Reset();
                offset.Translate(0, -5);
                for (int i = 0; i < 23; i++) { g.FillPath(side, lid); lid.Transform(offset); }
                g.FillPath(Brushes.White, lid);
                lid.Transform(offset);
            }
            using (var top = new LinearGradientBrush(new Point(480, 62), new Point(480, 460),
                Color.FromArgb(228, 231, 235), Color.FromArgb(248, 249, 251)))
                g.FillPath(top, lid);
        }
        var saved = g.Save();
        using (var plane = new Matrix(1, .8f, 0, 1, 128, 360))
            g.Transform = plane;
        for (int x = 0; x <= 70; x += 70)
        {
            using (var rim = Round(x, 0, 56, 31, 12))
            using (var hole = Round(x + 3, 3, 50, 25, 10))
            using (var inset = new LinearGradientBrush(new Point(0, 0), new Point(0, 32),
                Color.FromArgb(24, 30, 39), Color.FromArgb(100, 115, 128)))
            {
                g.FillPath(Brushes.SlateGray, rim);
                g.FillPath(inset, hole);
            }
        }
        g.Restore(saved);
        for (int i = 24; i >= 0; i--)
        using (var shadow = new SolidBrush(Color.FromArgb(3 + (24 - i) / 3, 39, 45, 53)))
            g.FillEllipse(shadow, 431 - i, 272 - i / 2, 100 + i * 2, 58 + i);
        using (var key = new LinearGradientBrush(new Point(431, 0), new Point(531, 0), Color.Gray, Color.Silver))
            g.FillEllipse(key, 431, 270, 100, 58);
        g.FillEllipse(Brushes.White, 432, 262, 98, 58);
        g.FillEllipse(Brushes.WhiteSmoke, 433, 261, 96, 56);
    }

    static void Icon(Bitmap source, string path)
    {
        int[] sizes = { 16, 24, 32, 48, 64, 128, 256 };
        using (var file = new BinaryWriter(File.Create(path)))
        using (var data = new MemoryStream())
        {
            file.Write((short)0); file.Write((short)1); file.Write((short)sizes.Length);
            foreach (int size in sizes)
            using (var frame = new Bitmap(size, size))
            using (var g = Graphics.FromImage(frame))
            {
                g.InterpolationMode = InterpolationMode.HighQualityBicubic;
                g.PixelOffsetMode = PixelOffsetMode.HighQuality;
                g.DrawImage(source, 0, 0, size, size);
                int pos = (int)data.Length;
                using (var png = new MemoryStream())
                {
                    frame.Save(png, ImageFormat.Png);
                    png.WriteTo(data);
                }
                file.Write((byte)(size % 256)); file.Write((byte)(size % 256));
                file.Write((short)0); file.Write((short)1); file.Write((short)32);
                file.Write((int)data.Length - pos);
                file.Write(6 + 16 * sizes.Length + pos);
            }
            file.Write(data.ToArray());
        }
    }

    static int Main(string[] args)
    {
        if (args.Length != 1) return 2;
        string output = Directory.CreateDirectory(args[0]).FullName;
        using (var logo = new Bitmap(1024, 1024))
        {
            using (var g = Graphics.FromImage(logo)) Brand(g);
            logo.Save(Path.Combine(output, "App.png"), ImageFormat.Png);
            Icon(logo, Path.Combine(output, "LightSmart.ico"));
        }
        using (var product = new Bitmap(960, 640))
        {
            using (var g = Graphics.FromImage(product)) Device(g);
            product.Save(Path.Combine(output, "Light.png"), ImageFormat.Png);
        }
        return 0;
    }
}
