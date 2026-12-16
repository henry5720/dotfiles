"""一輪 active-process limit prototype；不是 production fix 證據。"""
import json
import os
import subprocess
import uuid


def prototype(job, run, powershell, dotfiles, root, env, cwd):
    run([powershell, '-NoProfile', '-NonInteractive', '-File',
         str(dotfiles / 'script/tests/native-job-limit-prototype.ps1'),
         '-Dotfiles', str(dotfiles), '-Root', str(root)], env, cwd)
    exe = root / 'job-limit-prototype/prototype.exe'
    control = job.popen([os.sys.executable, '-c', 'import time; time.sleep(120)'],
                        env=env, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    rows = []
    try:
        for code in (0, 37):
            case = root / ('prototype-exit-' + str(code))
            case.mkdir()
            result = run([str(exe), str(code), str(case), 'Local\\native-limit-' + uuid.uuid4().hex],
                         env, cwd, check=False, creationflags=0x08000000)
            data = json.loads((case / 'result.json').read_text())
            print('JOB_LIMIT_PROTOTYPE=' + json.dumps({'requested_exit':code,'actual_exit':result['exit'],**data}), flush=True)
            assert result['exit'] == code, data
            assert data['set'] and data['helperAlive'] and data['existingAlive'] and data['selfAlive'], data
            assert data['helperOwned'] and data['childOwned'], data
            assert data['flags'] & 8 and not data['flags'] & 0x2000 and data['limit'] == 1, data
            for attempt in (data['late'], data['afterClear']):
                assert not attempt.get('alive',False), attempt
                if not attempt['started']: assert attempt['native'] == 1816, attempt
            assert control.poll() is None, 'Prototype affected unrelated sibling'
            rows.append(data)
        print('GREEN=JOB_LIMIT_PROTOTYPE_ONLY; existing children live; spawn sealed before/after clearing kill; exit0/37; sibling live', flush=True)
    finally:
        if control.poll() is None: control.terminate()
        control.communicate(timeout=10)
