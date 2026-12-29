"""正式 rendered hook＋真 mise；註冊 PATH 只讀 seam 用明確 fixture，不冒稱 desktop。"""
import hashlib
import json
import os
from pathlib import Path


def check_resolver(run, mise, uv, powershell, script, dotfiles, env, root, cwd, source, bin_dir):
    fixture = root / 'resolver fixture'
    fixture.mkdir()
    system = fixture / 'empty-system.toml'
    system.write_text('', encoding='utf-8')
    local = {**env, 'MISE_CONFIG_DIR':str(fixture / 'config'),
             'MISE_DATA_DIR':str(fixture / 'data'), 'MISE_CACHE_DIR':str(fixture / 'cache'),
             'MISE_STATE_DIR':str(fixture / 'state'), 'MISE_GLOBAL_CONFIG_FILE':str(fixture / 'global.toml'),
             'MISE_SYSTEM_CONFIG_FILE':str(system), 'MISE_TRUSTED_CONFIG_PATHS':str(root),
             'MISE_YES':'1', 'MISE_OVERRIDE_CONFIG_FILENAMES':'native-fixture-only.toml'}
    for key in ('MISE_CONFIG_DIR','MISE_DATA_DIR','MISE_CACHE_DIR','MISE_STATE_DIR'):
        Path(local[key]).mkdir()
    home = Path(env['USERPROFILE'])
    # 官方link註冊已用digest驗過的uv，再用真use/which；不手造mise安裝狀態。
    identity = run([str(mise), '--version'], local, home)
    assert '2026.12.10' in identity['stdout'], identity
    run([str(mise), '--cd', str(home), 'link', 'uv@0.13.16', str(uv.parent)], local, home)
    run([str(mise), '--cd', str(home), 'use', '--global', 'uv@0.13.16'], local, home)
    resolved = run([str(mise), '--cd', str(home), 'which', 'uv'], local, home)['stdout'].strip()
    assert Path(resolved).resolve() == uv.resolve(), resolved
    metadata = fixture / 'registered-path.txt'
    local['NATIVE_REGISTERED_PATH_FILE'] = str(metadata)
    state = home / '.local/state/dotfiles'
    failed = state / 'install-failed'
    retry = state / 'retry/device-entry'
    command = [powershell, '-NoProfile', '-NonInteractive', '-File',
               str(dotfiles / 'script/tests/windows-device-resolver-call.ps1'), '-RenderedScript', str(script)]
    def clear():
        failed.unlink(missing_ok=True)
        retry.unlink(missing_ok=True)
    def snapshot():
        return {p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                for p in bin_dir.iterdir() if p.suffix in ('.exe','.json')}
    clear()
    # current PATH故意沒有mise；只有模擬註冊metadata提供mise與Skillshare路徑。
    metadata.write_text(os.pathsep.join([str(mise.parent), str(bin_dir)]), encoding='utf-8')
    result = run(command, local, cwd)
    assert not retry.exists() and not failed.exists(), result
    owner = json.loads((bin_dir / 'device-entry-owned.json').read_text(encoding='utf-8'))
    assert Path(owner['source']).resolve() == source.resolve(), owner
    assert Path(owner['uv']).resolve() == Path(resolved).resolve(), owner
    assert set(owner['entries']) == {'remote-access','device-access','windows-mcp-hosts'}, owner
    before = snapshot()
    print('GREEN=RENDERED_HOOK_REAL_MISE_RESOLVER; fixture read-only PATH reader; NOT desktop registry', flush=True)
    metadata.write_text(str(mise.parent), encoding='utf-8')
    result = run(command, local, cwd)
    assert retry.exists() and 'not registered' in failed.read_text(encoding='utf-8'), result
    assert snapshot() == before
    clear()
    metadata.write_text(str(bin_dir), encoding='utf-8')
    result = run(command, local, cwd)
    assert retry.exists() and 'mise.exe' in failed.read_text(encoding='utf-8'), result
    assert snapshot() == before
    clear()
    metadata.write_text(os.pathsep.join([str(mise.parent), str(bin_dir)]), encoding='utf-8')
    requirements = source / 'skills/remote-access/scripts/requirements-mcp.txt'
    hold = requirements.with_suffix('.hold')
    requirements.rename(hold)
    try:
        result = run(command, local, cwd)
        assert retry.exists() and 'Missing native entry prerequisite' in failed.read_text(encoding='utf-8'), result
        assert snapshot() == before
    finally:
        hold.rename(requirements)
        clear()
    print('GREEN=RENDERED_RESOLVER_MISSING_MISE_PATH_SOURCE_PREREQUISITES_PRESERVE_OLD', flush=True)
