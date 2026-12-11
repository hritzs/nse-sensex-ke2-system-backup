import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from standalone import browser_window


class BrowserWindowTests(unittest.TestCase):
    def test_local_app_arguments_use_a_dedicated_profile(self):
        command=browser_window.browser_arguments(
            Path("browser.exe"),"http://127.0.0.1:18301/",Path("app data")/"browser-profile")
        self.assertIn("--app=http://127.0.0.1:18301/",command)
        self.assertIn("--user-data-dir="+str(Path("app data")/"browser-profile"),command)
        self.assertIn("--disable-sync",command)
        self.assertIn("--no-first-run",command)
        self.assertFalse(any("remote-debugging" in value for value in command))

    def test_browser_rejects_remote_login_urls(self):
        for url in ("https://login.microsoftonline.com/","http://example.com/",
                    "http://user:password@127.0.0.1/"):
            with self.subTest(url=url),self.assertRaises(ValueError):
                browser_window.browser_arguments("browser.exe",url,"profile")

    @unittest.skipUnless(os.name=="nt","Windows app browser")
    def test_windows_fallback_does_not_use_default_browser(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(browser_window,"find_windows_browser",return_value=Path("browser.exe")), \
                 patch.object(browser_window.subprocess,"Popen") as launch, \
                 patch("webbrowser.open") as default_browser:
                browser_window.open_fallback("http://127.0.0.1:18301/",Path(temp))
            default_browser.assert_not_called()
            arguments=launch.call_args.args[0]
            self.assertIn("--user-data-dir="+str(Path(temp).resolve()/"browser-profile"),arguments)
            self.assertFalse(launch.call_args.kwargs["shell"])

    @unittest.skipUnless(os.name=="nt","Windows app browser")
    def test_missing_browser_does_not_reuse_account_profile(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(browser_window,"find_windows_browser",side_effect=FileNotFoundError), \
                 patch("webbrowser.open") as default_browser:
                with self.assertRaises(FileNotFoundError):
                    browser_window.open_fallback("http://127.0.0.1:18301/",Path(temp))
            default_browser.assert_not_called()


if __name__=="__main__":unittest.main()
