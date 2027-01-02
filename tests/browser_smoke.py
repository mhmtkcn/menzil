"""Run with Python and Chrome. Uses synthetic measurements and local map assets."""
import functools
import http.server
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path


class LocalPage(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/":
            return super().do_GET()
        html = Path("web/index.html").read_text()
        fixture = Path("tests/browser_fixture.js").read_text()
        html = html.replace("<head>", '<head><meta http-equiv="Content-Security-Policy" content="img-src \'self\' data:">')
        html = html.replace("</head>", "<script>" + fixture + "</script></head>")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(html.encode())


def main():
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    if not chrome:
        raise SystemExit("Chrome or Chromium required")
    handler = functools.partial(LocalPage, directory="web")
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        for width in (390, 760, 1280, 1366, 1680):
            with tempfile.TemporaryDirectory() as profile:
                result = subprocess.run([chrome, "--headless", "--disable-gpu", "--disable-background-networking",
                                         "--user-data-dir=" + profile, f"--window-size={width},900",
                                         "--virtual-time-budget=20000", "--dump-dom",
                                         f"http://127.0.0.1:{server.server_port}/"],
                                        capture_output=True, text=True, timeout=60)
                if '<title>PASS</title>' not in result.stdout:
                    print(result.stderr[-900:], result.stdout[:900])
                    raise SystemExit(f"Browser check failed at {width}px")
                print(f"Browser check passed at {width}px")
        server.shutdown()


if __name__ == "__main__":
    main()
