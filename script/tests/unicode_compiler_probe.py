"""單輪Unicode compiler可行性probe，沒有production變更或ASCII scratch fallback。"""
import json
import shutil
from pathlib import Path


def probe_compiler(run, powershell, args, root, env, cwd, source):
    cases=(('ascii-space','aaa aaaa'),('unicode-space','雪aa aaaa'),('ascii-equal-bytes','aaaa aaaaa'))
    results=[]
    original=dict(env)
    for case_id,name in cases:
        for method in ('baseline','codedom','direct'):
            case=root/(method+'-cases')/name
            case.mkdir(parents=True)
            program=case/'AppData 空白/Local/Programs/skillshare'
            program.mkdir(parents=True)
            shutil.copyfile(args.skillshare,program/'skillshare.exe')
            child={**env,'TEMP':str(case),'TMP':str(case),'LOCALAPPDATA':str(case/'AppData 空白/Local')}
            try:
                result=run([powershell,'-NoProfile','-NonInteractive','-File',
                            str(args.dotfiles/'script/tests/unicode-compiler-case.ps1'),
                            '-Dotfiles',str(args.dotfiles),'-CaseId',case_id,'-Method',method,
                            '-Uv',str(args.uv),'-SourceRoot',str(source)],child,cwd,timeout=180)
                lines=[line.split('UNICODE_COMPILER_CASE=',1)[1] for line in result['stdout'].splitlines() if line.startswith('UNICODE_COMPILER_CASE=')]
                assert len(lines)==1,result
                data=json.loads(lines[0]);results.append(data)
                assert data['source_sha256']=='1441d53183ecbc0964eb1e2cb310b2d32bd833b5d5922cc8eb33af7e7e6d68f4'
                assert data['temp']==data['tmp']==str(case)
                assert Path(data['output']).parent==case
                print('PROBE_RESULT='+json.dumps(data,ensure_ascii=True),flush=True)
            finally:
                shutil.rmtree(case)
    assert env==original,'Probe changed parent environment'
    assert len({(r['compiler_sha256'],r['powershell'],r['clr']) for r in results})==1
    (root/'unicode-compiler-probe.json').write_text(json.dumps(results,ensure_ascii=True,indent=2),encoding='utf-8')
    print('PROBE_SUMMARY='+json.dumps([{k:r[k] for k in ('case','method','result','native','help','stdio_exit','idempotent','failed_compile_preserves_owned')} for r in results]),flush=True)
    print('DIAGNOSTIC_ONLY=unicode-compiler; production unchanged; not deployed',flush=True)
