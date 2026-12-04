#!/usr/bin/env python3
"""极简静态服务器：给任意网站的控制台注入 slopstrap 提供 dist 资源。

相比 python3 -m http.server 只多做三件事：
  1. Access-Control-Allow-Origin: *      —— 任意站点 fetch 本机资源不会报 CORS
  2. Access-Control-Allow-Private-Network: true —— 绕过 Chrome 的 PNA 预检拦截
  3. 全部 no-store                        —— 改了 dist 文件刷新即生效

用法：
    ~/pyvenv/bin/python serve.py        # 默认 127.0.0.1:8787
    PORT=9000 python3 serve.py
"""

import os
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("PORT", "8787"))
HOST = os.environ.get("HOST", "127.0.0.1")


class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Cache-Control", "no-store, max-age=0")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    def log_message(self, fmt, *args):
        sys.stderr.write("  %s\n" % (fmt % args))


def main():
    server = ThreadingHTTPServer((HOST, PORT), partial(Handler, directory=ROOT))
    print(f"slopstrap 本地服务已启动: http://{HOST}:{PORT}/")
    print(f"  CSS: http://{HOST}:{PORT}/dist/slopstrap.css")
    print(f"  JS : http://{HOST}:{PORT}/dist/slopstrap.js")
    print("Ctrl+C 停止")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")


if __name__ == "__main__":
    main()
