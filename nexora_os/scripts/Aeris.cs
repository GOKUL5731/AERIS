using System;
using System.IO;
using System.Diagnostics;
using System.Windows.Forms;
using System.Reflection;

[assembly: AssemblyTitle("Aeris")]
[assembly: AssemblyProduct("Aeris")]
[assembly: AssemblyVersion("1.0.0.0")]
internal class Aeris {
    [STAThread]
    static void Main(string[] args) {
        string root = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "nexora_os");
        try {
            if (!File.Exists(Path.Combine(root, "aeris_windows.py")) ||
                !File.Exists(Path.Combine(root, "frontend", "dist", "index.html")))
                throw new IOException("Keep Aeris.exe beside the built nexora_os folder.");
            var start = new ProcessStartInfo(Path.Combine(root, "venv", "Scripts", "pythonw.exe"));
            start.WorkingDirectory = root;
            start.UseShellExecute = false;
            start.CreateNoWindow = true;
            start.Arguments = "-E -s aeris_windows.py" +
                (Array.IndexOf(args, "--background") >= 0 ? " --background" : "") +
                (Array.IndexOf(args, "--pair") >= 0 ? " --pair" : "");
            Process.Start(start);
        } catch (Exception e) {
            MessageBox.Show(e.Message, "Aeris", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
