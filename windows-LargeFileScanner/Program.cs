using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.VisualBasic.FileIO;

namespace LargeFileScanner;

static class Program
{
    [STAThread]
    static void Main()
    {
        ApplicationConfiguration.Initialize();
        Application.Run(new MainForm());
    }
}

public class ScanResult
{
    public double SizeMb { get; init; }
    public DateTime LastModified { get; init; }
    public string FullPath { get; init; } = "";
}

public class MainForm : Form
{
    private readonly TextBox _folderBox = new() { Text = Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), Anchor = AnchorStyles.Left | AnchorStyles.Right };
    private readonly Button _browseBtn = new() { Text = "Browse...", AutoSize = true };
    private readonly NumericUpDown _sizeInput = new() { Minimum = 1, Maximum = 1_000_000, Value = 600, Width = 120 };
    private readonly Button _scanBtn = new() { Text = "Start Scan", AutoSize = true };
    private readonly Button _deleteBtn = new() { Text = "Delete Selected", AutoSize = true, Enabled = false };
    private readonly Button _exportBtn = new() { Text = "Export CSV", AutoSize = true, Enabled = false };

    private readonly ListView _listView = new()
    {
        Dock = DockStyle.Fill,
        View = View.Details,
        FullRowSelect = true,
        MultiSelect = false,
        GridLines = true
    };

    private readonly ImageList _imageList = new()
    {
        ImageSize = new Size(40, 40),
        ColorDepth = ColorDepth.Depth32Bit
    };

    private readonly Label _statusLabel = new() { Text = "Ready.", AutoSize = true, Anchor = AnchorStyles.Left };
    private readonly ProgressBar _progressBar = new() { Style = ProgressBarStyle.Marquee, Width = 180, Height = 18, Visible = false, Anchor = AnchorStyles.Right };

    private readonly ContextMenuStrip _contextMenu = new();
    private readonly List<ScanResult> _results = [];
    private CancellationTokenSource? _cts;

    private static readonly HashSet<string> ImageExtensions = new(StringComparer.OrdinalIgnoreCase)
    {
        ".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tif", ".tiff"
    };

    public MainForm()
    {
        Text = "Large File Scanner";
        Size = new Size(2000, 1600);
        MinimumSize = new Size(1000, 1000);
        StartPosition = FormStartPosition.CenterScreen;

        // Sets the base font and size (in points) for the entire app
        Font = new Font("Segoe UI", 15f);

        BuildLayout();
        WireEvents();
    }

    private void BuildLayout()
    {
        // Top control bar (2 rows so Folder gets the full width)
        var topPanel = new TableLayoutPanel
        {
            Dock = DockStyle.Top,
            AutoSize = true,
            Padding = new Padding(10),
            ColumnCount = 3,
            RowCount = 2
        };
        topPanel.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        topPanel.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        topPanel.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));

        // Row 1: Folder label, full-width Folder box, Browse button
        topPanel.Controls.Add(new Label { Text = "Folder:", AutoSize = true, Anchor = AnchorStyles.Left }, 0, 0);
        topPanel.Controls.Add(_folderBox, 1, 0);
        topPanel.Controls.Add(_browseBtn, 2, 0);

        // Row 2: Min MB + action buttons
        var actionsRow = new FlowLayoutPanel
        {
            Dock = DockStyle.Fill,
            AutoSize = true,
            WrapContents = true,
            Margin = new Padding(0, 8, 0, 0)
        };
        actionsRow.Controls.Add(new Label { Text = "Min MB:", AutoSize = true, Margin = new Padding(0, 6, 4, 0) });
        actionsRow.Controls.Add(_sizeInput);
        actionsRow.Controls.Add(_scanBtn);
        actionsRow.Controls.Add(_deleteBtn);
        actionsRow.Controls.Add(_exportBtn);

        topPanel.Controls.Add(actionsRow, 0, 1);
        topPanel.SetColumnSpan(actionsRow, 3);

        var hintLabel = new Label
        {
            Text = "Tip: Double-click any row to open the file | Right-click or press Delete to move to the Recycle Bin",
            ForeColor = Color.DimGray,
            Dock = DockStyle.Top,
            Padding = new Padding(12, 0, 10, 6),
            AutoSize = true
        };

        // Results ListView
        _listView.SmallImageList = _imageList;
        _listView.Columns.Add("Preview / Name", 340);
        _listView.Columns.Add("Size (MB)", 200, HorizontalAlignment.Right);
        _listView.Columns.Add("Last Modified", 250);
        _listView.Columns.Add("Full Path", 520);

        // Right-click menu
        _contextMenu.Items.Add("Open File", null, (_, _) => OpenSelectedFile());
        _contextMenu.Items.Add("Open Containing Folder", null, (_, _) => OpenContainingFolder());
        _contextMenu.Items.Add(new ToolStripSeparator());
        _contextMenu.Items.Add("Move to Recycle Bin", null, (_, _) => DeleteSelectedFile());
        _listView.ContextMenuStrip = _contextMenu;

        // Bottom status bar
        var bottomPanel = new TableLayoutPanel
        {
            Dock = DockStyle.Bottom,
            Height = 36,
            Padding = new Padding(10, 4, 10, 6),
            ColumnCount = 2
        };
        bottomPanel.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        bottomPanel.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        bottomPanel.Controls.Add(_statusLabel, 0, 0);
        bottomPanel.Controls.Add(_progressBar, 1, 0);

        Controls.Add(_listView);
        Controls.Add(hintLabel);
        Controls.Add(topPanel);
        Controls.Add(bottomPanel);
    }

    private void WireEvents()
    {
        _browseBtn.Click += (_, _) =>
        {
            using var dialog = new FolderBrowserDialog { InitialDirectory = _folderBox.Text };
            if (dialog.ShowDialog() == DialogResult.OK)
                _folderBox.Text = dialog.SelectedPath;
        };

        _scanBtn.Click += async (_, _) => await ToggleScanAsync();
        _deleteBtn.Click += (_, _) => DeleteSelectedFile();
        _exportBtn.Click += (_, _) => ExportCsv();

        _listView.DoubleClick += (_, _) => OpenSelectedFile();
        _listView.SelectedIndexChanged += (_, _) => _deleteBtn.Enabled = _listView.SelectedItems.Count > 0;
        _listView.KeyDown += (_, e) =>
        {
            if (e.KeyCode == Keys.Delete && _listView.SelectedItems.Count > 0)
                DeleteSelectedFile();
        };
    }

    private async Task ToggleScanAsync()
    {
        if (_cts != null)
        {
            _cts.Cancel();
            _statusLabel.Text = "Stopping scan...";
            return;
        }

        string folder = _folderBox.Text.Trim();
        if (!Directory.Exists(folder))
        {
            MessageBox.Show("Please select a valid directory to scan.", "Invalid Folder", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return;
        }

        long thresholdBytes = (long)_sizeInput.Value * 1024 * 1024;

        _results.Clear();
        _listView.Items.Clear();
        _imageList.Images.Clear();
        _deleteBtn.Enabled = false;
        _exportBtn.Enabled = false;
        _scanBtn.Text = "Cancel Scan";
        _progressBar.Visible = true;
        _statusLabel.Text = $"Scanning {folder}...";

        _cts = new CancellationTokenSource();
        var token = _cts.Token;
        int scannedCount = 0;

        var progress = new Progress<string>(msg => _statusLabel.Text = msg);

        List<ScanResult> found = await Task.Run(() =>
        {
            var list = new List<ScanResult>();
            var options = new EnumerationOptions
            {
                RecurseSubdirectories = true,
                IgnoreInaccessible = true,
                AttributesToSkip = FileAttributes.ReparsePoint
            };

            foreach (string file in Directory.EnumerateFiles(folder, "*", options))
            {
                if (token.IsCancellationRequested) break;
                scannedCount++;

                try
                {
                    var info = new FileInfo(file);
                    if (info.Length > thresholdBytes)
                    {
                        list.Add(new ScanResult
                        {
                            SizeMb = Math.Round(info.Length / (1024.0 * 1024.0), 2),
                            LastModified = info.LastWriteTime,
                            FullPath = info.FullName
                        });
                    }
                }
                catch
                {
                    // Skip locked or inaccessible files
                }

                if (scannedCount % 500 == 0)
                    ((IProgress<string>)progress).Report($"Scanned {scannedCount:N0} files | Found {list.Count}...");
            }

            return list.OrderByDescending(x => x.SizeMb).ToList();
        });

        _results.AddRange(found);
        _listView.BeginUpdate();
        foreach (var item in _results)
        {
            int imgIndex = AddThumbnailForFile(item.FullPath);
            var row = new ListViewItem(Path.GetFileName(item.FullPath), imgIndex) { Tag = item };
            row.SubItems.Add(item.SizeMb.ToString("N2"));
            row.SubItems.Add(item.LastModified.ToString("yyyy-MM-dd HH:mm:ss"));
            row.SubItems.Add(item.FullPath);
            _listView.Items.Add(row);
        }
        _listView.EndUpdate();

        _listView.AutoResizeColumns(ColumnHeaderAutoResizeStyle.ColumnContent);
        _listView.AutoResizeColumns(ColumnHeaderAutoResizeStyle.HeaderSize);

        bool cancelled = token.IsCancellationRequested;
        _cts.Dispose();
        _cts = null;

        _progressBar.Visible = false;
        _scanBtn.Text = "Start Scan";
        _exportBtn.Enabled = _results.Count > 0;
        _statusLabel.Text = $"{(cancelled ? "Scan cancelled." : "Scan complete.")} Checked {scannedCount:N0} files — found {_results.Count} over {_sizeInput.Value} MB.";
    }

    private int AddThumbnailForFile(string filepath)
    {
        string ext = Path.GetExtension(filepath);

        // Generate real thumbnail for images (loaded into memory so the file isn't locked)
        if (ImageExtensions.Contains(ext))
        {
            try
            {
                byte[] bytes = File.ReadAllBytes(filepath);
                using var ms = new MemoryStream(bytes);
                using var original = Image.FromStream(ms);
                var thumb = new Bitmap(40, 40);
                using var g = Graphics.FromImage(thumb);
                g.InterpolationMode = InterpolationMode.HighQualityBicubic;
                g.DrawImage(original, 0, 0, 40, 40);
                _imageList.Images.Add(thumb);
                return _imageList.Images.Count - 1;
            }
            catch
            {
                // Fall back to Windows file icon if image is unreadable
            }
        }

        // Use native Windows associated icon for non-image files
        try
        {
            using Icon? icon = Icon.ExtractAssociatedIcon(filepath);
            if (icon != null)
            {
                _imageList.Images.Add(icon.ToBitmap());
                return _imageList.Images.Count - 1;
            }
        }
        catch { }

        return -1;
    }

    private ScanResult? GetSelectedResult() =>
        _listView.SelectedItems.Count > 0 ? _listView.SelectedItems[0].Tag as ScanResult : null;

    private void OpenSelectedFile()
    {
        var item = GetSelectedResult();
        if (item == null || !File.Exists(item.FullPath)) return;

        try
        {
            Process.Start(new ProcessStartInfo(item.FullPath) { UseShellExecute = true });
            _statusLabel.Text = $"Opened: {Path.GetFileName(item.FullPath)}";
        }
        catch (Exception ex)
        {
            MessageBox.Show($"Could not open file:\n{ex.Message}", "Error", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    private void OpenContainingFolder()
    {
        var item = GetSelectedResult();
        if (item == null || !File.Exists(item.FullPath)) return;

        Process.Start("explorer.exe", $"/select,\"{item.FullPath}\"");
    }

    private void DeleteSelectedFile()
    {
        var item = GetSelectedResult();
        if (item == null) return;

        var confirm = MessageBox.Show(
            $"Move this file to the Recycle Bin?\n\n{item.FullPath}",
            "Move to Recycle Bin",
            MessageBoxButtons.YesNo,
            MessageBoxIcon.Warning);

        if (confirm != DialogResult.Yes) return;

        try
        {
            FileSystem.DeleteFile(item.FullPath, UIOption.OnlyErrorDialogs, RecycleOption.SendToRecycleBin);
            _listView.Items.Remove(_listView.SelectedItems[0]);
            _results.Remove(item);
            _deleteBtn.Enabled = false;
            _exportBtn.Enabled = _results.Count > 0;
            _statusLabel.Text = $"Moved to Recycle Bin: {Path.GetFileName(item.FullPath)}";
        }
        catch (Exception ex)
        {
            MessageBox.Show($"Could not delete file:\n{ex.Message}", "Delete Failed", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    private void ExportCsv()
    {
        if (_results.Count == 0) return;

        using var dialog = new SaveFileDialog
        {
            Filter = "CSV files (*.csv)|*.csv|All files (*.*)|*.*",
            FileName = "LargeFiles.csv",
            Title = "Save Results as CSV"
        };

        if (dialog.ShowDialog() != DialogResult.OK) return;

        try
        {
            var sb = new StringBuilder();
            sb.AppendLine("Size_MB,LastModified,FullName");
            foreach (var r in _results)
            {
                string escapedPath = r.FullPath.Replace("\"", "\"\"");
                sb.AppendLine($"{r.SizeMb},{r.LastModified:yyyy-MM-dd HH:mm:ss},\"{escapedPath}\"");
            }
            File.WriteAllText(dialog.FileName, sb.ToString(), Encoding.UTF8);
            MessageBox.Show($"Saved {_results.Count} records to:\n{dialog.FileName}", "Export Complete", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
        catch (Exception ex)
        {
            MessageBox.Show($"Could not save CSV:\n{ex.Message}", "Export Failed", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}