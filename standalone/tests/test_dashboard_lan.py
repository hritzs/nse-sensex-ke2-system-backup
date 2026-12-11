"""Dashboard binding follows the application's configured publish address."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch
from standalone.supervisor import Supervisor

class DashboardLanTests(unittest.TestCase):
    def test_native_dashboard_uses_publish_host_including_explicit_loopback(self):
        for host in ("0.0.0.0","172.16.9.119","127.0.0.1"):
            with self.subTest(host=host),tempfile.TemporaryDirectory() as temp:
                root=Path(temp);resources=root/"resources";native=resources/"native";native.mkdir(parents=True)
                binary=native/("indicative_close.exe" if os.name=="nt" else "indicative_close")
                binary.write_bytes(b"fixture")
                supervisor=Supervisor(root/"data",resources,{"profile":"feed",
                    "publish_host":host,"interface":"172.16.9.119","ports":{"indicative":18100}})
                supervisor.config={"root":str(root),"ports":{"indicative":18100},
                    "config_path":str(root/"runtime.json")}
                supervisor.job=Mock()
                with patch("standalone.supervisor.subprocess.Popen") as popen,patch("standalone.supervisor.threading.Thread"):
                    supervisor.spawn("indicative")
                self.assertEqual(popen.call_args.kwargs["env"]["INDICATIVE_HTTP_HOST"],host)
                self.assertEqual(popen.call_args.kwargs["env"]["INDICATIVE_HTTP_PORT"],"18100")
                self.assertEqual(popen.call_args.kwargs["env"]["FEED_LOCAL_IP"],"172.16.9.119")
                self.assertEqual(popen.call_args.kwargs["env"]["INDICATIVE_STATE_DIR"],str(root/"data"))
                self.assertEqual(popen.call_args.args[0],[str(binary)])
