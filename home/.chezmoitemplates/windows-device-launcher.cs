// 固定程式碼；路徑與入口只讀取同名 JSON 資料，不生成或執行程式碼／shell 字串。
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Web.Script.Serialization;

internal static class DeviceEntry
{
    private static string Absolute(string value)
    {
        if (String.IsNullOrEmpty(value) || value.IndexOf('\0') >= 0 ||
            !(value.StartsWith("\\\\", StringComparison.Ordinal) ||
              (value.Length >= 3 && Char.IsLetter(value[0]) && value[1] == ':' &&
               (value[2] == '\\' || value[2] == '/'))))
            throw new ArgumentException("absolute path required");
        return Path.GetFullPath(value);
    }

    // Windows CRT argv：引號前與結尾的反斜線須加倍；空字串也保留。
    internal static string Quote(string value)
    {
        StringBuilder result = new StringBuilder("\"");
        int slashes = 0;
        foreach (char c in value)
        {
            if (c == '\\') { slashes++; continue; }
            if (c == '"') result.Append('\\', slashes * 2 + 1).Append('"');
            else result.Append('\\', slashes).Append(c);
            slashes = 0;
        }
        return result.Append('\\', slashes * 2).Append('"').ToString();
    }

    public static int Main(string[] tail)
    {
        OwnedJob job = null;
        try
        {
            string manifest = Path.ChangeExtension(Assembly.GetExecutingAssembly().Location, ".json");
            Dictionary<string, object> data = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(
                File.ReadAllText(manifest, new UTF8Encoding(false, true)));
            if (Convert.ToInt32(data["version"]) != 1) throw new ArgumentException("manifest version");
            string uv = Absolute((string)data["uv"]);
            string source = Absolute((string)data["source"]);
            string name = (string)data["entry"];
            if (name != "remote-access" && name != "device-access") throw new ArgumentException("entry");
            string entry = Path.Combine(source, "skills", name, "scripts", name);
            string requirements = Path.Combine(source, "skills", "remote-access", "scripts", "requirements-mcp.txt");
            if (!uv.EndsWith(".exe", StringComparison.OrdinalIgnoreCase) || !File.Exists(uv) ||
                !Directory.Exists(source) || !File.Exists(entry) || !File.Exists(requirements))
                throw new FileNotFoundException("native source or runtime missing");
            List<string> args = new List<string>(new string[] {
                "run", "--quiet", "--no-project", "--python", ">=3.11", "--with-requirements", requirements,
                "python", "-B", entry
            });
            args.AddRange(tail);
            StringBuilder command = new StringBuilder();
            foreach (string arg in args)
            {
                if (command.Length > 0) command.Append(' ');
                command.Append(Quote(arg));
            }
            job = new OwnedJob();
            job.JoinSelf(); // 子程序在 CreateProcess 當下繼承 job，不留先 spawn 再 assign 的競態。
            ProcessStartInfo start = new ProcessStartInfo(uv, command.ToString());
            start.UseShellExecute = false;
            start.CreateNoWindow = true;
            start.RedirectStandardInput = false;
            start.RedirectStandardOutput = false;
            start.RedirectStandardError = false;
            int code;
            using (Process child = Process.Start(start))
            {
                child.WaitForExit();
                code = child.ExitCode;
            }
            bool clean = job.Complete();
            job = null;
            if (!clean) { Console.Error.WriteLine("native entry: forced descendant cleanup"); return 70; }
            return code;
        }
        catch (Exception error)
        {
            // 不把可能含使用者參數的 exception message 印進協定 stdout。
            System.ComponentModel.Win32Exception win32 = error as System.ComponentModel.Win32Exception;
            Console.Error.WriteLine("native entry: " + error.GetType().Name +
                (win32 == null ? "" : " code=" + win32.NativeErrorCode));
            if (job != null) job.Complete();
            return 127;
        }
    }

    private sealed class OwnedJob
    {
        private IntPtr handle;
        [StructLayout(LayoutKind.Sequential)] private struct Basic
        {
            public long processTime, jobTime;
            public uint flags;
            public UIntPtr minWorking, maxWorking;
            public uint activeLimit;
            public UIntPtr affinity;
            public uint priority, scheduling;
        }
        [StructLayout(LayoutKind.Sequential)] private struct Limits
        {
            public Basic basic;
            public ulong readOps, writeOps, otherOps, readBytes, writeBytes, otherBytes;
            public UIntPtr processMemory, jobMemory, peakProcess, peakJob;
        }
        [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
        private static extern IntPtr CreateJobObject(IntPtr security, string name);
        [DllImport("kernel32.dll", SetLastError=true)]
        private static extern bool SetInformationJobObject(IntPtr job, int kind, ref Limits limits, uint size);
        [DllImport("kernel32.dll", SetLastError=true)]
        private static extern bool QueryInformationJobObject(IntPtr job, int kind, IntPtr data, uint size, IntPtr returned);
        [DllImport("kernel32.dll", SetLastError=true)]
        private static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
        [DllImport("kernel32.dll", SetLastError=true)]
        private static extern bool IsProcessInJob(IntPtr process, IntPtr job, out bool belongs);
        [DllImport("kernel32.dll")] private static extern IntPtr GetCurrentProcess();
        [DllImport("kernel32.dll")] private static extern bool CloseHandle(IntPtr value);

        private void SetFlags(uint flags)
        {
            Limits limits = new Limits();
            limits.basic.flags = flags;
            if (!SetInformationJobObject(handle, 9, ref limits, (uint)Marshal.SizeOf(typeof(Limits))))
                throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
        }
        public OwnedJob()
        {
            handle = CreateJobObject(IntPtr.Zero, null);
            if (handle == IntPtr.Zero) throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
            SetFlags(0x2000); // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        }
        public void JoinSelf()
        {
            if (!AssignProcessToJobObject(handle, GetCurrentProcess()))
                throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
        }
        public bool Complete()
        {
            bool clean = true;
            IntPtr buffer = Marshal.AllocHGlobal(65536);
            try
            {
                if (!QueryInformationJobObject(handle, 3, buffer, 65536, IntPtr.Zero))
                    throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
                int count = Marshal.ReadInt32(buffer, 4);
                int self = Process.GetCurrentProcess().Id;
                for (int i = 0; i < count; i++)
                {
                    int pid = IntPtr.Size == 8 ? (int)Marshal.ReadInt64(buffer, 8 + i * 8) : Marshal.ReadInt32(buffer, 8 + i * 4);
                    if (pid == self) continue;
                    try
                    {
                        using (Process child = Process.GetProcessById(pid))
                        {
                            bool belongs;
                            if (!IsProcessInJob(child.Handle, handle, out belongs))
                                throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
                            if (!belongs || child.HasExited) continue; // PID 若已重用，絕不碰不屬於此 job 的程序。
                            clean = false;
                            child.Kill();
                            if (!child.WaitForExit(5000)) throw new TimeoutException("descendant cleanup");
                        }
                    }
                    catch (ArgumentException) { } // 查詢後已自然退出。
                }
                // 正常 Main return 前解除 kill flag，避免把 launcher 自己的 exit code 改寫。
                // 非正常 kill 時此處不會執行，OS 關閉 handle 會清掉整個 owned tree。
                SetFlags(0);
                CloseHandle(handle);
                handle = IntPtr.Zero;
            }
            finally { Marshal.FreeHGlobal(buffer); }
            return clean;
        }
    }
}
