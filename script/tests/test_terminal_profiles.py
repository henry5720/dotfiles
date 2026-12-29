#!/usr/bin/env python3
"""Terminal selector：只在暫存 source/config render fixture，不 apply 或查已安裝的 shell。"""
import itertools
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / 'home/AppData/Local/Packages/Microsoft.WindowsTerminal_8wekyb3d8bbwe/LocalState/modify_settings.json'
CORE = 'Windows.Terminal.PowershellCore'
PREFERRED = '574e775e-4f2a-5b96-ac1e-a2962a402336'
TRADITIONAL = '5fb123f1-af88-5b5c-8953-d14a8def1978'
MSIX = '18527dbf-ff29-5427-83e0-83e4e20f96e1'
CMD = '{0caa0dad-35be-5f56-a8ff-afceeeaa6101}'


def profile(guid, name='PowerShell', **extra):
    return {'guid': guid, 'name': name, 'source': CORE, **extra}


def settings(profiles, default=CMD, font='Hack Nerd Font'):
    return {'defaultProfile': default,
            'profiles': {'list': profiles, 'defaults': {'font': {'face': font, 'size': 13}}},
            'unrelated': {'keep': ['user', 42]}, 'actions': [{'command': 'paste', 'keys': 'ctrl+v'}]}


class TerminalProfileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)

    def render(self, text):
        return subprocess.run([
            shutil.which('chezmoi'), '--source', str(self.directory),
            '--config', str(self.directory / 'none.toml'),
            '--persistent-state', str(self.directory / 'state.boltdb'),
            '--override-data', json.dumps({'chezmoi': {'stdin': text}}),
            'execute-template', TEMPLATE.read_text(encoding='utf-8')],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding='utf-8', check=True).stdout

    def assert_unchanged(self, value):
        # 不是只比 JSON：註解、縮排與沒有 EOF newline 都要逐 byte 保留。
        text = '// 使用者註解\n' + json.dumps(value, ensure_ascii=False, indent=2)
        self.assertEqual(self.render(text), text)

    def assert_changes(self, before, expected_default):
        text = json.dumps(before, ensure_ascii=False, indent=2)
        after_text = self.render(text)
        expected = json.loads(text)
        expected['defaultProfile'] = expected_default
        expected['profiles']['defaults']['font']['face'] = 'Hack Nerd Font'
        self.assertEqual(json.loads(after_text), expected)
        self.assertEqual(self.render(after_text), after_text)

    def test_existing_valid_profile_wins_for_every_order_and_display_name(self):
        profiles = [profile('{' + PREFERRED + '}'), profile(TRADITIONAL, '任意使用者名稱', hidden=True),
                    profile('{' + MSIX.upper() + '}', 'PowerShell (msix)')]
        for order in itertools.permutations(profiles):
            for chosen in ('{' + PREFERRED + '}', TRADITIONAL.upper(), MSIX):
                with self.subTest(order=[p['guid'] for p in order], chosen=chosen):
                    self.assert_unchanged(settings(list(order), chosen))

    def test_valid_default_spelling_survives_a_necessary_font_change(self):
        current = TRADITIONAL.upper()
        value = settings([profile('{' + TRADITIONAL + '}'), profile('{' + PREFERRED + '}')],
                         current, font='Cascadia Mono')
        self.assert_changes(value, current)

    def test_invalid_or_missing_default_uses_present_preferred_profile(self):
        for preferred in (PREFERRED, '{' + PREFERRED.upper() + '}'):
            profiles = [profile(MSIX, 'PowerShell (msix)'), profile(preferred),
                        profile(TRADITIONAL, 'PowerShell 7')]
            for order in itertools.permutations(profiles):
                for default in (CMD, '', None, '{not-a-guid}'):
                    with self.subTest(preferred=preferred, default=default, order=order):
                        self.assert_changes(settings(list(order), default), '{' + PREFERRED + '}')
        value = settings(profiles)
        del value['defaultProfile']
        self.assert_changes(value, '{' + PREFERRED + '}')

    def test_unique_guid_is_deduplicated_before_selection(self):
        profiles = [profile(TRADITIONAL.upper(), 'PowerShell 7'),
                    profile('{' + TRADITIONAL + '}', 'Other name', hidden=True)]
        for order in (profiles, list(reversed(profiles))):
            self.assert_changes(settings(order), '{' + TRADITIONAL + '}')

    def test_multiple_candidates_without_preferred_keep_original_default(self):
        profiles = [profile(TRADITIONAL, 'PowerShell 7'), profile(MSIX, 'PowerShell (msix)')]
        for order in (profiles, list(reversed(profiles))):
            self.assert_unchanged(settings(order))
            self.assert_changes(settings(order, font='Cascadia Mono'), CMD)

    def test_preferred_guid_under_wrong_source_is_not_a_candidate(self):
        wrong = {'guid': '{' + PREFERRED + '}', 'name': 'PowerShell', 'source': 'Somewhere.Else'}
        self.assert_changes(settings([wrong, profile(TRADITIONAL)]), '{' + TRADITIONAL + '}')
        self.assert_unchanged(settings([wrong]))

    def test_malformed_candidates_and_invalid_guids_are_ignored(self):
        invalid = ['', 'not-a-guid', '{' + PREFERRED, PREFERRED + '}',
                   ' ' + PREFERRED, '(' + PREFERRED + ')', 123, None]
        profiles = [None, 'not-a-profile', {'guid': PREFERRED, 'source': CORE.lower()}]
        profiles += [profile(guid) for guid in invalid]
        self.assert_unchanged(settings(profiles))
        self.assert_changes(settings(profiles, font='Cascadia Mono'), CMD)

    def test_missing_candidates_do_not_invent_a_preferred_profile(self):
        self.assert_unchanged(settings([]))
        value = settings([])
        del value['profiles']['list']
        self.assert_unchanged(value)
        del value['defaultProfile']
        self.assert_unchanged(value)

    def test_empty_stdin_and_legacy_profiles_list_are_unchanged_in_scope(self):
        self.assertEqual(json.loads(self.render('')), {'profiles': {'defaults': {'font': {'face': 'Hack Nerd Font'}}}})
        self.assert_unchanged({'profiles': [profile(PREFERRED)]})


if __name__ == '__main__':
    unittest.main()
