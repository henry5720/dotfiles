"""固定共享 compiler 的暫存路徑診斷；失敗保留為 FAIL，不當完整 Unicode 支援。"""
import json
import shutil
from pathlib import Path

CASES = (
    ('ascii-no-space', 'aaaaaaaa'),
    ('ascii-space', 'aaa aaaa'),
    ('unicode-no-space', '雪aaaaaaa'),
    ('unicode-space', '雪aa aaaa'),
    ('ascii-equal-utf8-bytes', 'aaaaaaaaaa'),
)


def check_compiler_matrix(run, dotfiles, powershell, env, root, cwd):
    assert str(root).isascii(), 'Compiler matrix requires an isolated ASCII base under RUNNER_TEMP'
    parent = root / 'compiler-cases'
    output_dir = root / 'compiler-output'
    parent.mkdir()
    output_dir.mkdir()
    output = output_dir / 'entry.exe'
    results = []
    parent_before = dict(env)
    try:
        for case_id, name in CASES:
            scratch = parent / name
            scratch.mkdir()
            try:
                output = scratch / '入口 output.exe'
                child_env = {**env, 'TEMP': str(scratch), 'TMP': str(scratch)}
                case = run([powershell, '-NoProfile', '-NonInteractive', '-File',
                            str(dotfiles / 'script/tests/windows-device-compiler-case.ps1'),
                            '-Dotfiles', str(dotfiles), '-Output', str(output), '-CaseId', case_id],
                           child_env, cwd, check=False)
                data = json.loads(case['stdout'])
                assert data['case'] == case_id and data['exit'] == case['exit'], data
                assert data['temp_tmp_equal'] and data['directory_exists'] and data['writable'], data
                assert data['phase'] == 'shared-compiler', data
                results.append(data)
                print('COMPILER_MATRIX_CASE=' + json.dumps(data, ensure_ascii=True), flush=True)
            finally:
                output.unlink(missing_ok=True)
                shutil.rmtree(scratch)
        identity = lambda r: tuple(r[k] for k in ('producer', 'source_sha256', 'powershell', 'clr',
                                                 'compiler_sha256', 'compiler_file_version', 'acl_sha256'))
        assert len({identity(row) for row in results}) == 1, 'Compiler/source/ACL identity drift'
        assert len({r['path_utf16_length'] for r in results[:4]}) == 1, 'First four paths must be equal UTF16 length'
        assert results[2]['path_utf8_bytes'] == results[3]['path_utf8_bytes'] == results[4]['path_utf8_bytes'], 'ASCII byte-length control drift'
        assert env == parent_before, 'Matrix changed parent environment'
        (root / 'compiler-matrix.json').write_text(json.dumps(results, indent=2, ensure_ascii=True), encoding='utf-8')
        print('COMPILER_MATRIX_SUMMARY=' + json.dumps({r['case']: r['result'] for r in results}), flush=True)
        return results
    finally:
        shutil.rmtree(parent)
        shutil.rmtree(output_dir)
