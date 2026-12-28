using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

namespace F5TTSLauncher
{
    internal static class Program
    {
        [STAThread]
        private static void Main()
        {
            string appDir = AppDomain.CurrentDomain.BaseDirectory;
            string pythonw = Path.Combine(appDir, "python", "pythonw.exe");
            string script = Path.Combine(appDir, "app_desktop.py");

            if (!File.Exists(pythonw))
            {
                MessageBox.Show(
                    "Không tìm thấy python\\pythonw.exe tại:\n" + pythonw,
                    "F5-TTS Tiếng Việt",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
                return;
            }
            if (!File.Exists(script))
            {
                MessageBox.Show(
                    "Không tìm thấy app_desktop.py tại:\n" + script,
                    "F5-TTS Tiếng Việt",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
                return;
            }

            var psi = new ProcessStartInfo
            {
                FileName = pythonw,
                Arguments = "\"" + script + "\"",
                WorkingDirectory = appDir,
                UseShellExecute = false,
                CreateNoWindow = true
            };

            string binDir = Path.Combine(appDir, "bin");
            string pyDir = Path.Combine(appDir, "python");
            string oldPath = Environment.GetEnvironmentVariable("PATH") ?? "";
            psi.EnvironmentVariables["PATH"] = binDir + ";" + pyDir + ";" + oldPath;
            psi.EnvironmentVariables["PYTHONNOUSERSITE"] = "1";
            psi.EnvironmentVariables["PYTHONUTF8"] = "1";
            psi.EnvironmentVariables["HF_HUB_OFFLINE"] = "1";
            psi.EnvironmentVariables["HF_HOME"] = Path.Combine(appDir, "cache");

            try
            {
                Process.Start(psi);
            }
            catch (Exception ex)
            {
                MessageBox.Show(
                    "Không khởi chạy được ứng dụng:\n" + ex.Message,
                    "F5-TTS Tiếng Việt",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
            }
        }
    }
}
