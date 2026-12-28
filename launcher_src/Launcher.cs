using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("Thu âm và lồng tiếng AI")]
[assembly: AssemblyProduct("Thu âm và lồng tiếng AI")]
[assembly: AssemblyDescription("Thu âm và lồng tiếng AI")]

namespace F5TTSLauncher
{
    internal static class Program
    {
        [STAThread]
        private static void Main()
        {
            string appDir = AppDomain.CurrentDomain.BaseDirectory;
            string portablePyw = Path.Combine(appDir, "python", "pythonw.exe");
            string venvPyw = Path.Combine(appDir, ".venv", "Scripts", "pythonw.exe");
            bool isPortable = File.Exists(portablePyw);
            string pythonw = isPortable ? portablePyw : venvPyw;
            string script = Path.Combine(appDir, "app_desktop.py");

            if (!File.Exists(pythonw))
            {
                MessageBox.Show(
                    "Không tìm thấy python\\pythonw.exe hoặc .venv\\Scripts\\pythonw.exe trong:\n" + appDir +
                    "\n\nHãy kiểm tra gói Portable hoặc tạo môi trường ảo .venv theo hướng dẫn trong README.md.",
                    "Thu âm và lồng tiếng AI",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
                return;
            }
            if (!File.Exists(script))
            {
                MessageBox.Show(
                    "Không tìm thấy app_desktop.py tại:\n" + script,
                    "Thu âm và lồng tiếng AI",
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
            string pyDir = Path.GetDirectoryName(pythonw) ?? "";
            string oldPath = Environment.GetEnvironmentVariable("PATH") ?? "";
            psi.EnvironmentVariables["PATH"] = binDir + ";" + pyDir + ";" + oldPath;
            psi.EnvironmentVariables["PYTHONUTF8"] = "1";
            psi.EnvironmentVariables["HF_HOME"] = Path.Combine(appDir, "cache");
            if (isPortable)
            {
                psi.EnvironmentVariables["PYTHONNOUSERSITE"] = "1";
                psi.EnvironmentVariables["HF_HUB_OFFLINE"] = "1";
            }

            try
            {
                Process.Start(psi);
            }
            catch (Exception ex)
            {
                MessageBox.Show(
                    "Không khởi chạy được ứng dụng:\n" + ex.Message,
                    "Thu âm và lồng tiếng AI",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
            }
        }
    }
}
