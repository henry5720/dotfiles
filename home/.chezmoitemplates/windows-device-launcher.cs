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
            string location = Assembly.GetExecutingAssembly().Location;
            if (File.Exists(Path.Combine(Path.GetDirectoryName(location), "device-entry-update.json")))
            {
                Console.Error.WriteLine("native entry: update pending; retry after installer recovery");
                return 75;
            }
            string manifest = Path.ChangeExtension(location, ".json");
            Dictionary<string, object> data = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(
                File.ReadAllText(manifest, new UTF8Encoding(false, true)));
            if (Convert.ToInt32(data["version"]) != 1) throw new ArgumentException("manifest version");
            string uv = Absolute((string)data["uv"]);
            string source = Absolute((string)data["source"]);
            string name = (string)data["entry"];
            // windows-mcp-hosts 在 windows-sop skill，requirements 也用它同目錄那份。
            bool hosts = name == "windows-mcp-hosts";
            if (name != "remote-access" && name != "device-access" && !hosts) throw new ArgumentException("entry");
            string skill = hosts ? "windows-sop" : name;
            string entry = Path.Combine(source, "skills", skill, "scripts", name);
            string requirements = Path.Combine(source, "skills", hosts ? "windows-sop" : "remote-access", "scripts", "requirements-mcp.txt");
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
            int code = RunChild(start);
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

    [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
    private struct Startup
    {
        public int size;
        public IntPtr reserved, desktop, title;
        public uint x, y, width, height, xChars, yChars, fill, flags;
        public ushort show, reservedSize;
        public IntPtr reservedBytes, input, output, error;
    }
    [StructLayout(LayoutKind.Sequential)]
    private struct ChildInfo { public IntPtr process, thread; public uint pid, tid; }
    [DllImport("kernel32.dll", SetLastError=true)] private static extern IntPtr GetStdHandle(int kind);
    [DllImport("kernel32.dll")] private static extern IntPtr GetCurrentProcess();
    [DllImport("kernel32.dll")] private static extern IntPtr GetConsoleWindow();
    [DllImport("kernel32.dll", SetLastError=true)]
    private static extern bool DuplicateHandle(IntPtr sourceProcess, IntPtr source, IntPtr targetProcess,
        out IntPtr target, uint access, bool inherit, uint options);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    private static extern IntPtr CreateFile(string name, uint access, uint share, IntPtr security,
        uint creation, uint flags, IntPtr template);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    private static extern bool CreateProcess(string application, StringBuilder command, IntPtr processSecurity,
        IntPtr threadSecurity, bool inherit, uint flags, IntPtr environment, string cwd,
        ref Startup startup, out ChildInfo child);
    [DllImport("kernel32.dll", SetLastError=true)] private static extern uint WaitForSingleObject(IntPtr handle, uint timeout);
    [DllImport("kernel32.dll", SetLastError=true)] private static extern bool GetExitCodeProcess(IntPtr process, out uint code);
    [DllImport("kernel32.dll")] private static extern bool CloseHandle(IntPtr handle);

    private static IntPtr InheritableStandard(int kind)
    {
        IntPtr source = GetStdHandle(kind);
        bool nul = source == IntPtr.Zero || source == new IntPtr(-1);
        if (nul)
        {
            source = CreateFile("NUL", kind == -10 ? 0x80000000U : 0x40000000U, 3,
                IntPtr.Zero, 3, 0, IntPtr.Zero);
            if (source == new IntPtr(-1)) throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
        }
        try
        {
            IntPtr result;
            if (!DuplicateHandle(GetCurrentProcess(), source, GetCurrentProcess(), out result, 0, true, 2))
                throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
            return result;
        }
        finally { if (nul) CloseHandle(source); }
    }

    private static int RunChild(ProcessStartInfo start)
    {
        if (start.UseShellExecute) throw new ArgumentException("shell execution is forbidden");
        // .NET Framework 在 hidden-console/no-redirect 情境會遺失 stdio；直接傳既有 pipe handles。
        // 不 relay、不改編碼，不改原 handle 的 inheritance flag。
        Startup startup = new Startup();
        startup.size = Marshal.SizeOf(typeof(Startup));
        startup.flags = 0x100; // STARTF_USESTDHANDLES
        ChildInfo child = new ChildInfo();
        try
        {
            startup.input = InheritableStandard(-10);
            startup.output = InheritableStandard(-11);
            startup.error = InheritableStandard(-12);
            StringBuilder line = new StringBuilder(Quote(start.FileName) + " " + start.Arguments);
            uint flags = GetConsoleWindow() == IntPtr.Zero ? 0x08000000U : 0U; // 無新 console 視窗。
            if (!CreateProcess(start.FileName, line, IntPtr.Zero, IntPtr.Zero, true, flags,
                IntPtr.Zero, null, ref startup, out child))
                throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
            if (WaitForSingleObject(child.process, 0xFFFFFFFF) != 0)
                throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
            uint code;
            if (!GetExitCodeProcess(child.process, out code))
                throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
            return unchecked((int)code);
        }
        finally
        {
            if (child.thread != IntPtr.Zero) CloseHandle(child.thread);
            if (child.process != IntPtr.Zero) CloseHandle(child.process);
            if (startup.input != IntPtr.Zero) CloseHandle(startup.input);
            if (startup.output != IntPtr.Zero) CloseHandle(startup.output);
            if (startup.error != IntPtr.Zero) CloseHandle(startup.error);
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
        [DllImport("kernel32.dll", SetLastError=true)] private static extern bool CloseHandle(IntPtr value);
        [DllImport("kernel32.dll", SetLastError=true)] private static extern IntPtr OpenProcess(uint access, bool inherit, uint pid);
        [DllImport("kernel32.dll", SetLastError=true)] private static extern uint WaitForSingleObject(IntPtr process, uint timeout);
        [DllImport("kernel32.dll", SetLastError=true)] private static extern bool TerminateProcess(IntPtr process, uint code);

        private void SetFlags(uint flags, uint activeLimit = 0)
        {
            Limits limits = new Limits();
            limits.basic.flags = flags;
            limits.basic.activeLimit = activeLimit;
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
            // self 佔唯一 slot：先由 OS 封住新後代，才可安全 drain 一次 snapshot。
            // 清 kill flag 後仍保留此限制直到 self exit，不能再開 spawn 空窗。
            Stopwatch cleanupClock = Stopwatch.StartNew();
            SetFlags(0x2008, 1);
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
                    if (pid <= 0) throw new InvalidOperationException("invalid job PID");
                    // 一次取得並持有確切 handle；後續查詢與終止不再按 PID 尋找程序。
                    IntPtr child = OpenProcess(0x100001 | 0x1000, false, (uint)pid);
                    if (child == IntPtr.Zero)
                    {
                        int error = Marshal.GetLastWin32Error();
                        if (error == 87)
                        {
                            // ERROR_INVALID_PARAMETER 也不能盲吞：當下仍查得到 PID 就保守失敗。
                            bool absent = false;
                            try { using (Process observed = Process.GetProcessById(pid)) { } }
                            catch (ArgumentException) { absent = true; }
                            if (absent) continue;
                        }
                        throw new System.ComponentModel.Win32Exception(error);
                    }
                    try
                    {
                        uint state = WaitForSingleObject(child, 0);
                        if (state == 0) continue; // 精確 handle 已 signaled，確證自然退出。
                        if (state != 258) throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
                        bool belongs;
                        if (!IsProcessInJob(child, handle, out belongs))
                            throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
                        if (!belongs) continue; // PID 重用到 sibling 時，不殺替代程序。
                        clean = false;
                        if (!TerminateProcess(child, 1))
                        {
                            int error = Marshal.GetLastWin32Error();
                            uint remaining = (uint)Math.Max(0L, 5000L - cleanupClock.ElapsedMilliseconds);
                            uint outcome = WaitForSingleObject(child, remaining);
                            int waitError = outcome == 0xFFFFFFFF ? Marshal.GetLastWin32Error() : 0;
                            if (outcome != 0)
                                throw new System.ComponentModel.Win32Exception(error,
                                    "descendant cleanup wait=" + outcome + " native=" + waitError);
                        }
                        // 整次 Complete 共用 5000ms，不因 snapshot PID 數量而倍增等待。
                        uint budget = (uint)Math.Max(0L, 5000L - cleanupClock.ElapsedMilliseconds);
                        if (WaitForSingleObject(child, budget) != 0) throw new TimeoutException("descendant cleanup");
                    }
                    finally { CloseHandle(child); }
                }
                // 正常 Main return 前解除 kill flag，避免把 launcher 自己的 exit code 改寫。
                // 非正常 kill 時此處不會執行，OS 關閉 handle 會清掉整個 owned tree。
                SetFlags(8, 1);
                if (!CloseHandle(handle)) throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
                handle = IntPtr.Zero;
            }
            finally { Marshal.FreeHGlobal(buffer); }
            return clean;
        }
    }
}
