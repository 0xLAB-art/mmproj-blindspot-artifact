from http.server import BaseHTTPRequestHandler, HTTPServer
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        print('[leak]', self.path)
        self.send_response(200); self.end_headers()
HTTPServer(('127.0.0.1', 9999), H).serve_forever()
