"""Smoke-test frozen Windows control servers with their real absent consoles."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if os.name != "nt":
        raise SystemExit("Run using Windows Python against the frozen Windows EXEs")
    results = []
    for product, port in (("KE2Feed", 22301), ("WhiteGamma", 22201),
                          ("GammaSimulator", 22401)):
        data = Path(tempfile.mkdtemp(prefix=product + "-logging-check-"))
        process = subprocess.Popen([
            str(args.dist / (product + ".exe")), "--headless",
            "--seconds", "35", "--port-offset", "4000", "--data-dir", str(data)
        ], creationflags=subprocess.CREATE_NO_WINDOW)
        status = None
        services_ready = False
        error = None
        deadline = time.monotonic() + 50
        try:
            while time.monotonic() < deadline and process.poll() is None:
                try:
                    with urllib.request.urlopen(
                        "http://127.0.0.1:" + str(port) + "/api/status", timeout=1
                    ) as response:
                        status = json.load(response)
                    endpoints = {
                        "KE2Feed": ((23003, "/docs"), (22100, "/")),
                        "WhiteGamma": ((22200, "/"),),
                        "GammaSimulator": ((22000, "/api/health"),),
                    }[product]
                    for service_port, path in endpoints:
                        with urllib.request.urlopen(
                            "http://127.0.0.1:" + str(service_port) + path, timeout=1
                        ) as response:
                            response.read(1)
                    services_ready = True
                    break
                except (OSError, ValueError):
                    time.sleep(.25)
            process.wait(timeout=55)
        except Exception as exc:
            error = str(exc)
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
        log = data / "logs/launcher.log"
        text = log.read_text(encoding="utf-8") if log.exists() else ""
        ok = status is not None and services_ready and process.returncode == 0
        ok = ok and "Unable to configure formatter" not in text
        ok = ok and "has no attribute 'isatty'" not in text
        result = {
            "product": product, "ok": ok, "exit_code": process.returncode,
            "control_responded": status is not None, "services_ready": services_ready,
            "data_dir": str(data),
            "error": error, "status": status,
        }
        results.append(result)
        print(json.dumps({k:v for k,v in result.items() if k != "status"}), flush=True)
        args.output.write_text(json.dumps({"ok": all(r["ok"] for r in results),
                                         "results": results}, indent=2))
    if not all(r["ok"] for r in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
