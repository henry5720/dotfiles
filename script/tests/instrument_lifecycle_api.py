"""只對固定候選的 TEMP source 加 API stage；不改呼叫參數與判斷。"""
import hashlib

FIXED = '432a65534b183a43df479ec83b439d301ee58a23c0a057d2b02924662e7b9489'


def instrument(code):
    assert hashlib.sha256(code.encode('utf-8')).hexdigest() == FIXED
    boundary = '    private sealed class OwnedJob\n'
    assert code.count(boundary) == 1
    prefix, body = code.split(boundary)
    specs = [
        ('SetInformationJobObject','bool','IntPtr job, int kind, ref Limits limits, uint size',
         'job, kind, ref limits, size','!result','" flags=" + limits.basic.flags + " activeLimit=" + limits.basic.activeLimit'),
        ('QueryInformationJobObject','bool','IntPtr job, int kind, IntPtr data, uint size, IntPtr returned',
         'job, kind, data, size, returned','!result','" kind=" + kind'),
        ('AssignProcessToJobObject','bool','IntPtr job, IntPtr process','job, process','!result','""'),
        ('IsProcessInJob','bool','IntPtr process, IntPtr job, out bool belongs','process, job, out belongs','!result','" belongs=" + belongs'),
        ('OpenProcess','IntPtr','uint access, bool inherit, uint pid','access, inherit, pid','result == IntPtr.Zero','" pid=" + pid + " access=" + access'),
        ('WaitForSingleObject','uint','IntPtr process, uint timeout','process, timeout','result == 0xFFFFFFFF','" timeout=" + timeout'),
        ('TerminateProcess','bool','IntPtr process, uint code','process, code','!result','" exit=" + code'),
        ('CloseHandle','bool','IntPtr value','value','!result','""'),
    ]
    wrappers = ['        private static int DiagnosticNativeError;']
    for name, kind, parameters, args, failed, extra in specs:
        declaration = 'private static extern ' + kind + ' ' + name + '(' + parameters + ');'
        assert body.count(declaration) == 1, name
        index = body.index(declaration)
        attr_start = body.rfind('[DllImport(', 0, index)
        attr_end = body.index(')]', attr_start)
        attribute = body[attr_start:attr_end + 2]
        assert 'EntryPoint' not in attribute
        replacement = attribute.replace('"kernel32.dll"', '"kernel32.dll", EntryPoint="' + name + '"')
        body = body[:attr_start] + replacement + body[attr_end + 2:]
        body = body.replace(declaration, declaration.replace(' '+name+'(', ' Native'+name+'('))
        wrappers.append('''        private static KIND NAME(PARAMS)
        {
            var result = NativeNAME(ARGS);
            int saved = Marshal.GetLastWin32Error();
            DiagnosticNativeError = saved;
            Console.Error.WriteLine("LIFECYCLE_API stage=NAME return=" + result + " native=" + (FAILED ? saved : 0) + EXTRA);
            return result;
        }'''.replace('KIND',kind).replace('PARAMS',parameters).replace('ARGS',args)
          .replace('FAILED',failed).replace('EXTRA',extra).replace('NAME',name))
    # 呼叫端原本立即讀取的 native error 改讀 wrapper 在任何輸出前保存的值。
    # 只有 OwnedJob 區塊；wrapper 本身仍直接 GetLastWin32Error。
    body = body.replace('Marshal.GetLastWin32Error()', 'DiagnosticNativeError')
    # CreateJobObject 未加 wrapper，原失敗分支仍立即讀 native error，不引用其他呼叫的cache。
    constructor = 'if (handle == IntPtr.Zero) throw new System.ComponentModel.Win32Exception(DiagnosticNativeError);'
    assert body.count(constructor) == 1
    body = body.replace(constructor, constructor.replace('DiagnosticNativeError','Marshal.GetLastWin32Error()'))
    point = '        private void SetFlags(uint flags, uint activeLimit = 0)'
    assert body.count(point) == 1
    body = body.replace(point, '\n'.join(wrappers) + '\n\n' + point)
    return prefix + boundary + body
