import hashlib
import io
import json
from pathlib import Path
import sqlite3
import tarfile
import tempfile
import unittest
from scripts.create_complete_backup import sqlite_copy,collect,HashedReader
from scripts.verify_complete_backup import process,safe

class BackupTests(unittest.TestCase):
    def test_transient_read_retries_from_correct_offset(self):
        from unittest.mock import patch
        class Flaky(io.BytesIO):
            tries=0
            def read(self,n=-1):
                self.tries+=1
                if self.tries==1:
                    super().read(2)
                    raise OSError(5,"transient")
                return super().read(n)
        reader=HashedReader(Flaky(b"state"),5)
        with patch("scripts.create_complete_backup.time.sleep"):
            self.assertEqual(reader.read(5),b"state")
        self.assertEqual(reader.remaining,0)
        self.assertEqual(reader.hash.hexdigest(),hashlib.sha256(b"state").hexdigest())

    def test_sqlite_wal_included_in_consistent_copy(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);db=sqlite3.connect(root/"live.db")
            db.execute("PRAGMA journal_mode=WAL");db.execute("CREATE TABLE x(n)");db.execute("INSERT INTO x VALUES(42)");db.commit()
            try:
                self.assertEqual(sqlite_copy(root/"live.db",root/"copy.db")["quick_check"],"ok")
                with sqlite3.connect(root/"copy.db") as copy:self.assertEqual(copy.execute("SELECT n FROM x").fetchone(),(42,))
            finally:db.close()
    def test_inventory_keeps_old_backups_and_logs(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"backups/old").mkdir(parents=True);(root/"backups/old/history.zip").write_bytes(b"x")
            (root/"service.log").write_text("old log")
            excluded=[];links=[]
            rows=collect(root,"project",excluded,links)
            names={str(r[1]) for r in rows}
            self.assertIn("project/backups/old/history.zip",names);self.assertIn("project/service.log",names)
    def fixture(self,root,bad=False):
        source=b"preserved state";path="project/data/item.txt"
        row={"path":path,"bytes":len(source),"sha256":hashlib.sha256(source).hexdigest(),"mode":0o600,"mtime_ns":1000000000}
        inventory=root/"SOURCE_INVENTORY.jsonl";inventory.write_text(json.dumps(row)+"\n")
        archive=root/"PRIVATE_COMPLETE.tar.gz"
        with tarfile.open(archive,"w:gz") as tar:
            info=tarfile.TarInfo("../outside" if bad else path);info.size=len(source)
            tar.addfile(info,io.BytesIO(source))
        manifest={"archive":archive.name,"archive_sha256":hashlib.sha256(archive.read_bytes()).hexdigest(),
            "inventory":inventory.name,"inventory_sha256":hashlib.sha256(inventory.read_bytes()).hexdigest()}
        (root/"FULL_MANIFEST.json").write_text(json.dumps(manifest))
        return archive
    def test_restore_verifies_disk_and_refuses_existing_data(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.fixture(root);target=root/"new"
            self.assertTrue(process(root,target)["restored_files_verified_from_disk"])
            self.assertEqual((target/"project/data/item.txt").read_bytes(),b"preserved state")
            with self.assertRaises(ValueError):process(root,target)
    def test_corrupted_archive_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);archive=self.fixture(root);archive.write_bytes(archive.read_bytes()+b"x")
            with self.assertRaisesRegex(ValueError,"Archive checksum"):process(root)
    def test_path_traversal_rejected(self):
        with self.assertRaises(ValueError):safe("../outside")
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.fixture(root,True)
            with self.assertRaisesRegex(ValueError,"Unsafe"):process(root)

if __name__=="__main__":unittest.main()
