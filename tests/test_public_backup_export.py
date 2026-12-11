import tempfile
from pathlib import Path
import unittest
import zipfile
from scripts.create_public_backup_export import secret_reason,inspect_zip
class PublicExportTests(unittest.TestCase):
    def test_build_sources_and_manifests_are_included(self):
        from scripts.create_public_backup_export import source_paths,ROOT
        names={str(p.relative_to(ROOT)) for p in source_paths()}
        for path in ("CMakeLists.txt","Dockerfile.backend","sdk/cmake/exports.map"):
            self.assertIn(path,names)
    def test_key_pattern_is_not_exported(self):
        self.assertEqual(secret_reason(Path("module.py"),b"x="+b'"'+b"ghp_"+b"x"*40+b'"'),"credential pattern")
    def test_literal_auth_assignment_is_not_exported(self):
        self.assertEqual(secret_reason(Path("module.py"),b'API_KEY="non-template-auth-value"'),"literal credential-like assignment")
        self.assertIsNone(secret_reason(Path("module.py"),b'API_KEY="YOUR_API_KEY_HERE"'))
    def test_runtime_database_zip_is_private_only(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"package.zip"
            with zipfile.ZipFile(p,"w") as z:z.writestr("app/history.db",b"not a real db")
            self.assertEqual(inspect_zip(p),["app/history.db"])
if __name__=="__main__":unittest.main()
