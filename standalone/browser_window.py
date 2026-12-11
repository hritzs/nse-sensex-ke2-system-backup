"""Open local app pages without reusing the user's regular browser profile."""
import logging
import os
from pathlib import Path
import subprocess
from urllib.parse import urlparse

LOG=logging.getLogger(__name__)

def find_windows_browser():
    for base in (os.environ.get("ProgramFiles(x86)"),os.environ.get("ProgramFiles"),
                 os.environ.get("LOCALAPPDATA")):
        if not base:continue
        for relative in ("Microsoft/Edge/Application/msedge.exe",
                         "Google/Chrome/Application/chrome.exe"):
            executable=Path(base)/relative
            if executable.is_file():return executable
    raise FileNotFoundError("No supported local browser found; open the KE2 control URL manually")

def browser_arguments(executable,url,profile):
    parsed=urlparse(url)
    if (parsed.scheme!="http" or parsed.hostname not in {"127.0.0.1","localhost","::1"}
            or parsed.username or parsed.password):
        raise ValueError("The app browser must open a local control URL")
    return [str(executable),"--app="+url,"--user-data-dir="+str(profile),
            "--no-first-run","--no-default-browser-check","--disable-sync"]

def open_fallback(url,data_dir):
    if os.name!="nt":
        import webbrowser
        return webbrowser.open(url)
    profile=Path(data_dir).resolve()/"browser-profile"
    profile.mkdir(parents=True,exist_ok=True)
    command=browser_arguments(find_windows_browser(),url,profile)
    LOG.info("Opening local app window with dedicated browser profile %s",profile)
    # This is the user's interactive app window, not a background helper.
    return subprocess.Popen(command,shell=False,stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
