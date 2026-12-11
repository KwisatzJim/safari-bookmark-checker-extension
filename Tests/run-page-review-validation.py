from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import os, subprocess, sys, threading, time

project = Path(__file__).resolve().parents[1]
class Fixture(BaseHTTPRequestHandler):
    release_stalled_probes = threading.Event()
    probe_cancellation_started = threading.Event()

    def do_HEAD(self):
        if self.path == '/probe-cancel':
            self.probe_cancellation_started.set()
            self.release_stalled_probes.wait(8)
            return
        if self.path == '/probe-cancel-ready':
            self.send_response(200 if self.probe_cancellation_started.wait(5) else 500)
        else:
            self.send_response(410 if self.path == '/gone' else 404)
        self.send_header('Content-Length', '0')
        self.end_headers()
    def log_message(self, *args): pass
    def do_GET(self):
        if self.path in ('/probe-headers-only', '/probe-untyped-prefix'):
            self.withhold_probe_body(typed=self.path == '/probe-headers-only')
            return
        status = 200
        content_type = 'text/html; charset=utf-8'
        if self.path == '/head404':
            body = b'<p>Working GET response</p>'
        elif self.path == '/gone':
            status, body = 410, b'<p>Gone</p>'
        elif self.path in ('/redirect', '/probe-redirect'):
            self.send_response(302)
            self.send_header('Location', '/head404' if self.path == '/probe-redirect' else '/article')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        elif self.path == '/article':
            body = b'<head><title>CS50 &amp; C</title><script>hidden</script></head><body><nav>hidden navigation</nav><h1>C programming</h1><p>Learn loops and arrays.</p></body>'
        elif self.path == '/login':
            status = 404
            body = b'<title>Sign in</title><h1>Sign in to access your CS50 course</h1><p>This page requires an enrolled student session.</p>'
        elif self.path == '/large':
            body = b'<title>Large page</title><p>' + b'content ' * 100000
        elif self.path == '/file':
            content_type = 'application/pdf'
            body = b'%PDF-fixture'
        elif self.path == '/empty':
            body = b'<script>loadPage()</script>'
        elif self.path == '/slow':
            time.sleep(1)
            body = b'<p>Late result</p>'
        else:
            status, body = 404, b'<p>Page not found</p>'
        try:
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def withhold_probe_body(self, typed):
        if self.headers.get('Range') != 'bytes=0-0':
            self.send_error(400)
            return
        # Ignore the requested range. An untyped response sends only a
        # small sniffing prefix, and both withhold the advertised large tail.
        self.send_response(200)
        self.send_header('Content-Length', str(64 * 1024 * 1024))
        if typed:
            self.send_header('Content-Type', 'application/octet-stream')
        self.end_headers()
        self.wfile.flush()
        if not typed:
            try:
                self.wfile.write(b'<html><body>' + b'fixture ' * 256)
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                return
        self.release_stalled_probes.wait(8)

server = ThreadingHTTPServer(('127.0.0.1', 0), Fixture)
threading.Thread(target=server.serve_forever, daemon=True).start()
try:
    env = dict(os.environ, DEVELOPER_DIR='/Applications/Xcode.app/Contents/Developer')
    (project / 'Build').mkdir(exist_ok=True)
    executable = project / 'Build/PageReviewValidation'
    subprocess.run(['xcrun', 'swiftc', '-module-cache-path', str(project/'Build/ModuleCache'),
                    '-external-plugin-path', '/Applications/Xcode.app/Contents/Developer/Platforms/MacOSX.platform/Developer/usr/lib/swift/host/plugins#/Applications/Xcode.app/Contents/Developer/Platforms/MacOSX.platform/Developer/usr/bin/swift-plugin-server',
                    '-parse-as-library', str(project/'Sources/PageContent.swift'),
                    str(project/'Sources/AIPageReviewer.swift'), str(project/'Tests/PageReviewValidation.swift'),
                    '-o', str(executable)], env=env, check=True)
    model_args = [] if '--skip-model' in sys.argv else ['--model']
    subprocess.run([str(executable), f'http://127.0.0.1:{server.server_port}', *model_args], check=True)
    validator_executable = project / 'Build/HeadFallbackValidation'
    subprocess.run(['xcrun', 'swiftc', '-parse-as-library', '-module-cache-path', str(project/'Build/ModuleCache'),
                    str(project/'Sources/Bookmark.swift'), str(project/'Sources/BookmarkValidator.swift'),
                    str(project/'Tests/HeadFallbackValidation.swift'), '-o', str(validator_executable)], env=env, check=True)
    subprocess.run([str(validator_executable), f'http://127.0.0.1:{server.server_port}'], check=True, timeout=25)
finally:
    Fixture.release_stalled_probes.set()
    server.shutdown()
    server.server_close()
