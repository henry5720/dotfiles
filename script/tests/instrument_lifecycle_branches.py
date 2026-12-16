"""TEMP-only synthetic error branches；不冒充真OS access拒絕。"""

def branch_copy(code):
    boundary='    private sealed class OwnedJob\n'
    assert code.count(boundary)==1
    prefix, body=code.split(boundary)
    declaration='[DllImport("kernel32.dll", SetLastError=true)] private static extern bool TerminateProcess(IntPtr process, uint code);'
    assert body.count(declaration)==1
    body=body.replace(declaration, '''[DllImport("kernel32.dll", EntryPoint="TerminateProcess", SetLastError=true)] private static extern bool NativeTerminateProcess(IntPtr process, uint code);
        [DllImport("kernel32.dll", SetLastError=true)] private static extern void SetLastError(uint code);
        private static bool BranchPending;
        private static bool TerminateProcess(IntPtr process, uint code) {
            string test=Environment.GetEnvironmentVariable("LIFECYCLE_BRANCH");
            if(test=="signaled") {
                if(!NativeTerminateProcess(process,code)) return false;
            }
            BranchPending=true;
            Console.Error.WriteLine("SYNTHETIC_BRANCH terminate-false native5 case="+test);
            SetLastError(5);
            return false;
        }''')
    point='                            uint outcome = WaitForSingleObject(child, remaining);'
    assert body.count(point)==1
    body=body.replace(point,'''                            uint outcome;
                            string branch=Environment.GetEnvironmentVariable("LIFECYCLE_BRANCH");
                            if(BranchPending && branch=="timeout") { outcome=258; }
                            else if(BranchPending && branch=="waitfailed") { outcome=0xFFFFFFFF; SetLastError(6); }
                            else { outcome=WaitForSingleObject(child,remaining); }
                            int branchWaitError=outcome==0xFFFFFFFF ? Marshal.GetLastWin32Error() : 0;
                            Console.Error.WriteLine("SYNTHETIC_BRANCH outcome="+outcome+" native="+branchWaitError+" budget="+remaining);
                            if(outcome==0xFFFFFFFF) SetLastError((uint)branchWaitError);''')
    return prefix+boundary+body
