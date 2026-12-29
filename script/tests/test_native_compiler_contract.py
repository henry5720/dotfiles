"""正式compiler的跨平台靜態契約；真Unicode與故障回歸由Windows明確入口跑。"""
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[2]


class NativeCompilerContract(unittest.TestCase):
    def test_direct_existing_compiler_and_same_unicode_environment(self):
        text=(ROOT/'home/.chezmoitemplates/windows-device-installer.ps1').read_text()
        code=text.split('function Invoke-DeviceEntryCompiler',1)[1].split('function Invoke-DeviceEntryProbe',1)[0]
        self.assertNotIn('Add-Type',code)
        self.assertIn("Join-Path $runtime 'csc.exe'",code)
        self.assertIn("$start.EnvironmentVariables['TEMP'] = $env:TEMP",code)
        self.assertIn("$start.EnvironmentVariables['TMP'] = $env:TMP",code)
        self.assertIn('ReadToEndAsync()',code)
        self.assertIn('30000L - $clock.ElapsedMilliseconds',code)
        self.assertIn('[Console]::Error.WriteLine',code)
        self.assertNotIn('SetEnvironmentVariable',code)
        self.assertNotIn('Remove-Item',code)


if __name__=='__main__': unittest.main()
