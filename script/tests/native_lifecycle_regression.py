"""同步 snapshot→late descendant 回歸；hook只存在TEMP compiled copy。"""
import ctypes
import json
import os
import subprocess
import uuid
from ctypes import wintypes as w
from instrument_lifecycle_branches import branch_copy

HELPER = r'''import ctypes,json,os,subprocess,sys
from ctypes import wintypes as w
from pathlib import Path
k=ctypes.WinDLL('kernel32',use_last_error=True)
k.OpenEventW.argtypes=[w.DWORD,w.BOOL,w.LPCWSTR];k.OpenEventW.restype=w.HANDLE
k.SetEvent.argtypes=[w.HANDLE];k.WaitForSingleObject.argtypes=[w.HANDLE,w.DWORD]
k.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD];k.OpenProcess.restype=w.HANDLE
k.CloseHandle.argtypes=[w.HANDLE]
token=os.environ['LIFECYCLE_BARRIER']
def event(s):return k.OpenEventW(0x1f0003,False,token+s)
if sys.argv[1]=='entry':
 p=subprocess.Popen([sys.executable,__file__,'helper',str(os.getpid()),str(os.getppid())],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 assert k.WaitForSingleObject(event('ready'),10000)==0
 sys.exit(0)
if sys.argv[1]=='helper':
 handles=[k.OpenProcess(0x100000,False,int(pid)) for pid in sys.argv[2:]]
 assert all(handles)
 Path(os.environ['LIFECYCLE_IDS']).write_text(json.dumps({'helper':os.getpid()}))
 k.SetEvent(event('ready'))
 assert k.WaitForSingleObject(event('prepare'),10000)==0
 for h in handles:
  assert k.WaitForSingleObject(h,10000)==0
  k.CloseHandle(h)
 k.SetEvent(event('prepared'))
 assert k.WaitForSingleObject(event('snapshot'),10000)==0
 try:
  p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(120)'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  data={'helper':os.getpid(),'late':p.pid,'spawn':'started'}
 except OSError as e:data={'helper':os.getpid(),'spawn':'rejected','native':e.winerror}
 Path(os.environ['LIFECYCLE_IDS']).write_text(json.dumps(data))
 k.SetEvent(event('done'))
 k.WaitForSingleObject(event('stop'),10000)
'''


def regression(job, run, powershell, dotfiles, root, source, uv, git, env, cwd):
    fixed=(dotfiles/'home/.chezmoitemplates/windows-device-launcher.cs').read_text(encoding='utf-8')
    import hashlib
    assert hashlib.sha256(fixed.encode()).hexdigest()=='018722ff7f10fc30dfbdfee559465b4c1a46c40e6b023457946809dbedcab015'
    (root/'lifecycle-branch-instrumented.cs').write_text(branch_copy(fixed),encoding='utf-8')
    run([powershell,'-NoProfile','-NonInteractive','-File',str(dotfiles/'script/tests/compile-lifecycle-regression.ps1'),
         '-Dotfiles',str(dotfiles),'-Root',str(root),'-Git',str(git)],env,cwd)
    k=job.k
    k.CreateEventW.argtypes=[ctypes.c_void_p,w.BOOL,w.BOOL,w.LPCWSTR];k.CreateEventW.restype=w.HANDLE
    k.SetEvent.argtypes=[w.HANDLE];k.SetEvent.restype=w.BOOL
    k.TerminateProcess.argtypes=[w.HANDLE,w.UINT];k.TerminateProcess.restype=w.BOOL
    k.IsProcessInJob.argtypes=[w.HANDLE,w.HANDLE,ctypes.POINTER(w.BOOL)];k.IsProcessInJob.restype=w.BOOL
    entry=source/'skills/windows-sop/scripts/windows-mcp-hosts'
    original=entry.read_bytes()
    helper=root/'late-helper.py';helper.write_text(HELPER,encoding='utf-8')
    control=job.popen([os.sys.executable,'-c','import time; time.sleep(120)'],env=env,cwd=cwd)
    observations={}
    try:
        entry.write_text('import runpy,sys\nsys.argv=['+repr(str(helper))+',"entry"]\nrunpy.run_path('+repr(str(helper))+',run_name="__main__")\n',encoding='utf-8')
        # 舊版127/late=false保留於run49915862958；不再以必須洩漏卡住candidate。
        for case in ('candidate','signaled','timeout','waitfailed'):
            directory=root/('lifecycle-'+case)
            (directory/'windows-mcp-hosts.json').write_text(json.dumps({'version':1,'uv':str(uv),'source':str(source),'entry':'windows-mcp-hosts'}),encoding='utf-8')
            token='Local\\late-descendant-'+uuid.uuid4().hex
            events={s:k.CreateEventW(None,True,False,token+s) for s in ('ready','prepare','prepared','snapshot','resume','done','stop')}
            assert all(events.values())
            ids=root/(case+'-late.json')
            proc=job.popen([str(directory/'windows-mcp-hosts.exe')],env={**env,'LIFECYCLE_BARRIER':token,'LIFECYCLE_IDS':str(ids),'LIFECYCLE_BRANCH':case},cwd=cwd,
                           creationflags=0x08000000,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            owned=[]
            try:
                assert k.WaitForSingleObject(events['done'],10000)==0,'Did not reach snapshot then spawn handshake'
                data=json.loads(ids.read_text())
                helper_handle=k.OpenProcess(0x100001|0x1000,False,data['helper'])
                if not helper_handle: raise ctypes.WinError(ctypes.get_last_error())
                owned.append(helper_handle)
                belongs=w.BOOL()
                if not k.IsProcessInJob(helper_handle,job.handle,ctypes.byref(belongs)):
                    raise ctypes.WinError(ctypes.get_last_error())
                assert belongs.value,'Refuse non-owned helper handle'
                late=None
                if data['spawn']=='started':
                    late=k.OpenProcess(0x100001|0x1000,False,data['late'])
                    assert late;owned.append(late)
                    assert k.WaitForSingleObject(late,0)==258,'Late descendant not proven alive'
                k.SetEvent(events['resume'])
                stdout,stderr=proc.communicate(timeout=15)
                print('CANDIDATE_API_TRACE='+stderr.decode('utf-8'),flush=True)
                print('CANDIDATE_HANDSHAKE='+json.dumps({'exit':proc.returncode,**data}),flush=True)
                assert stdout==b'',stdout
                if case not in ('timeout','waitfailed'):
                    assert k.WaitForSingleObject(helper_handle,5000)==0
                if case in ('timeout','waitfailed'):
                    assert proc.returncode not in (0,37,70),(proc.returncode,stderr)
                    target=b'outcome=258' if case=='timeout' else b'outcome=4294967295 native=6'
                    assert target in stderr,stderr
                    print('GREEN=SYNTHETIC_FAILURE_NOT_ACCEPTED_'+case+'; exit='+str(proc.returncode),flush=True)
                elif case=='red':
                    late_alive=bool(late and k.WaitForSingleObject(late,0)==258)
                    print('OLD_REGRESSION_OBSERVED='+json.dumps({'exit':proc.returncode,'late_alive_after_exit':late_alive,'stderr':stderr.decode('utf-8')}),flush=True)
                    assert proc.returncode in (70,127),(proc.returncode,stderr)
                    assert late_alive,'Red must prove real surviving late descendant after exit'
                    print('RED=OLD_NORMAL_EXIT_LEAKS_LATE_DESCENDANT_AFTER_SNAPSHOT',flush=True)
                else:
                    assert proc.returncode==70 and b'forced descendant cleanup' in stderr,(proc.returncode,stderr)
                    assert data['spawn']=='rejected' and data['native']==1816,data
                    if case=='signaled':
                        assert b'SYNTHETIC_BRANCH outcome=0' in stderr,stderr
                        print('GREEN=SYNTHETIC_TERMINATE_FAILURE_SIGNALED_ACCEPTED',flush=True)
                    else:
                        print('GREEN=CANDIDATE_NORMAL_EXIT70_SEALS_LATE_SPAWN_NATIVE1816',flush=True)
                assert control.poll() is None,'Sibling affected'
                observations[case]=data
            finally:
                for handle in owned:
                    if k.WaitForSingleObject(handle,0)==258:
                        # 只用先持有的確切owned process handle；不靠PID或outer-job清掉紅證據。
                        belongs=w.BOOL()
                        if not k.IsProcessInJob(handle,job.handle,ctypes.byref(belongs)):
                            raise ctypes.WinError(ctypes.get_last_error())
                        assert belongs.value,'Refuse non-owned process cleanup'
                        result=k.TerminateProcess(handle,1)
                        error=ctypes.get_last_error() if not result else 0
                        outcome=k.WaitForSingleObject(handle,5000)
                        print('FIXTURE_OWNED_HANDLE_CLEANUP='+json.dumps({'terminate':bool(result),'native':error,'wait':outcome,'case':case}),flush=True)
                        # 後置條件是同一owned handle已signaled；不把Terminate=false說成成功。
                        assert outcome==0,'Fixture exact-owned-handle cleanup failed'
                    k.CloseHandle(handle)
                if proc.poll() is None:proc.kill()
                proc.communicate(timeout=10)
                for handle in events.values():k.CloseHandle(handle)
        print('GREEN=NORMAL_EXIT_LATE_DESCENDANT_REGRESSION_AND_SIBLING',flush=True)
    finally:
        entry.write_bytes(original)
        if control.poll() is None:control.terminate()
        control.wait(timeout=10)
