"""Exercise release signature gates using real Windows Authenticode checks."""
import base64
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]


@unittest.skipUnless(os.name=="nt", "Windows Authenticode is required")
class ReleaseTrustTests(unittest.TestCase):
    def powershell(self, code):
        result=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-EncodedCommand",
            base64.b64encode(code.encode("utf-16le")).decode()],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stdout+"\n"+result.stderr)
        return result.stdout

    def test_signature_gate_rejects_unsigned_dependencies_and_tampering(self):
        functions=(ROOT/"standalone/release_trust.ps1").read_text()
        with tempfile.TemporaryDirectory(prefix="release-trust-",dir=ROOT/"standalone/build") as temp:
            directory=str(Path(temp)).replace("'","''")
            unsigned=str(ROOT/"dist/ke2-only/KE2Feed.exe").replace("'","''")
            code=functions+"""
$ErrorActionPreference='Stop'
$runtime='__DIRECTORY__'
$entry=Join-Path $runtime 'KE2Feed.exe'
Copy-Item -LiteralPath '__UNSIGNED__' -Destination $entry
$rejected=$false
try {Assert-KE2TrustedRelease -RuntimeDirectory $runtime | Out-Null} catch {$rejected=$true}
if(!$rejected){throw 'Unsigned EXE was accepted'}
$trusted=Join-Path $env:SystemRoot 'System32\\WindowsPowerShell\\v1.0\\powershell.exe'
Copy-Item -LiteralPath $trusted -Destination $entry -Force
Assert-KE2TrustedRelease -RuntimeDirectory $runtime | Out-Null
$dependency=Join-Path $runtime 'unsigned.pyd'
[IO.File]::WriteAllText($dependency,'unsigned dependency')
[IO.File]::SetAttributes($dependency,[IO.FileAttributes]::Hidden)
$rejected=$false
try {Assert-KE2TrustedRelease -RuntimeDirectory $runtime | Out-Null} catch {$rejected=$true}
if(!$rejected){throw 'Unsigned dependency was accepted'}
Remove-Item -LiteralPath $dependency -Force
$bytes=[IO.File]::ReadAllBytes($entry)
$peOffset=[BitConverter]::ToInt32($bytes,60)
$bytes[$peOffset+8]=$bytes[$peOffset+8] -bxor 1
[IO.File]::WriteAllBytes($entry,$bytes)
$rejected=$false
try {Assert-KE2TrustedRelease -RuntimeDirectory $runtime | Out-Null} catch {$rejected=$true}
if(!$rejected){throw 'Tampered signature was accepted'}
Write-Output 'PASS: trusted signature accepted; unsigned EXE, unsigned dependency and tampering rejected'
""".replace("__DIRECTORY__",directory).replace("__UNSIGNED__",unsigned)
            self.assertIn("PASS:",self.powershell(code))

    def test_signed_build_script_has_valid_powershell_syntax(self):
        path=str(ROOT/"standalone/build_signed_ke2_windows.ps1").replace("'","''")
        code="""
$errors=$null;$tokens=$null
[Management.Automation.Language.Parser]::ParseFile('__PATH__',[ref]$tokens,[ref]$errors) | Out-Null
if($errors.Count){throw ($errors | Out-String)}
""".replace("__PATH__",path)
        self.powershell(code)


if __name__=="__main__":unittest.main()
