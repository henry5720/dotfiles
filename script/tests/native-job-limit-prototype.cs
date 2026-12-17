// 僅 Win32 診斷 prototype，不是部署 launcher；與正式拓撲相同：self 先 join job，後代繼承。
using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Web.Script.Serialization;
using System.Collections.Generic;
internal static class JobLimitPrototype
{
    [StructLayout(LayoutKind.Sequential)] struct Basic {
        public long processTime, jobTime; public uint flags; public UIntPtr minWorking,maxWorking;
        public uint activeLimit; public UIntPtr affinity; public uint priority,scheduling;
    }
    [StructLayout(LayoutKind.Sequential)] struct Limits {
        public Basic basic; public ulong a,b,c,d,e,f; public UIntPtr g,h,i,j;
    }
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)] static extern IntPtr CreateJobObject(IntPtr security,string name);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool AssignProcessToJobObject(IntPtr job,IntPtr process);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool SetInformationJobObject(IntPtr job,int kind,ref Limits value,uint size);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool QueryInformationJobObject(IntPtr job,int kind,ref Limits value,uint size,IntPtr returned);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool IsProcessInJob(IntPtr process,IntPtr job,out bool belongs);
    static string Q(string value) { return "\""+value+"\""; }
    static Process Start(string mode,string root,string token) {
        var info=new ProcessStartInfo(System.Reflection.Assembly.GetExecutingAssembly().Location,
            mode+" "+Q(root)+" "+token);
        info.UseShellExecute=false; info.CreateNoWindow=true;
        return Process.Start(info);
    }
    static EventWaitHandle Open(string token,string suffix) { return EventWaitHandle.OpenExisting(token+suffix); }
    static void Wait(WaitHandle handle) { if(!handle.WaitOne(10000)) throw new TimeoutException("prototype handshake"); }
    static void Write(string path,object value) { File.WriteAllText(path,new JavaScriptSerializer().Serialize(value)); }
    static object Attempt(string root,string token) {
        try {
            using(var process=Start("leaf",root,token)) {
                bool live=!process.WaitForExit(500);
                int pid=process.Id;
                if(live) { process.Kill(); process.WaitForExit(5000); }
                return new {started=true,alive=live,pid=pid,exit=process.ExitCode};
            }
        } catch(System.ComponentModel.Win32Exception error) {
            return new {started=false,native=error.NativeErrorCode};
        }
    }
    public static int Main(string[] args) {
        string mode=args[0],root=args[1],token=args[2];
        if(mode=="leaf") { using(var stop=Open(token,"stop")) Wait(stop); return 0; }
        if(mode=="helper") {
            using(var existing=Start("leaf",root,token))
            using(var ready=Open(token,"ready")) using(var go=Open(token,"go"))
            using(var done=Open(token,"done")) using(var stop=Open(token,"stop")) {
                Write(Path.Combine(root,"existing.json"),new {helper=Process.GetCurrentProcess().Id,child=existing.Id});
                ready.Set(); Wait(go);
                Write(Path.Combine(root,"attempt.json"),Attempt(root,token)); done.Set(); Wait(stop);
                existing.WaitForExit(5000);
                return 0;
            }
        }
        IntPtr job=CreateJobObject(IntPtr.Zero,null);
        if(job==IntPtr.Zero) throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
        Limits limits=new Limits(); limits.basic.flags=0x2000;
        if(!SetInformationJobObject(job,9,ref limits,(uint)Marshal.SizeOf(typeof(Limits))) ||
           !AssignProcessToJobObject(job,Process.GetCurrentProcess().Handle))
            throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
        using(var ready=new EventWaitHandle(false,EventResetMode.ManualReset,token+"ready"))
        using(var go=new EventWaitHandle(false,EventResetMode.ManualReset,token+"go"))
        using(var done=new EventWaitHandle(false,EventResetMode.ManualReset,token+"done"))
        using(var stop=new EventWaitHandle(false,EventResetMode.ManualReset,token+"stop"))
        using(var helper=Start("helper",root,token)) {
            Wait(ready);
            var ids=new JavaScriptSerializer().Deserialize<Dictionary<string,object>>(File.ReadAllText(Path.Combine(root,"existing.json")));
            using(var existing=Process.GetProcessById(Convert.ToInt32(ids["child"]))) {
                bool helperOwned,childOwned;
                if(!IsProcessInJob(helper.Handle,job,out helperOwned)||!IsProcessInJob(existing.Handle,job,out childOwned)||!helperOwned||!childOwned)
                    throw new Exception("prototype child outside own job");
                limits.basic.flags=0x2008; limits.basic.activeLimit=1;
                bool set=SetInformationJobObject(job,9,ref limits,(uint)Marshal.SizeOf(typeof(Limits)));
                int error=set?0:Marshal.GetLastWin32Error();
                bool helperAlive=!helper.HasExited,existingAlive=!existing.HasExited;
                go.Set(); Wait(done);
                var late=new JavaScriptSerializer().DeserializeObject(File.ReadAllText(Path.Combine(root,"attempt.json")));
                stop.Set();
                if(!helper.WaitForExit(5000)||!existing.WaitForExit(5000)) throw new Exception("prototype existing did not exit");
                if(!set) { Write(Path.Combine(root,"result.json"),new {set=set,native=error,helperAlive=helperAlive,existingAlive=existingAlive,late=late}); return 2; }
                limits.basic.flags=8; limits.basic.activeLimit=1;
                if(!SetInformationJobObject(job,9,ref limits,(uint)Marshal.SizeOf(typeof(Limits)))) throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
                Limits observed=new Limits();
                if(!QueryInformationJobObject(job,9,ref observed,(uint)Marshal.SizeOf(typeof(Limits)),IntPtr.Zero)) throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
                var after=Attempt(root,token);
                Write(Path.Combine(root,"result.json"),new {set=set,native=error,selfAlive=true,helperAlive=helperAlive,existingAlive=existingAlive,
                    helperOwned=helperOwned,childOwned=childOwned,late=late,flags=observed.basic.flags,limit=observed.basic.activeLimit,afterClear=after});
                // ACTIVE_PROCESS 仍留著；讓 OS 在 self exit 關 job handle，exit code 不靠 TerminateJobObject。
                return Int32.Parse(mode);
            }
        }
    }
}
