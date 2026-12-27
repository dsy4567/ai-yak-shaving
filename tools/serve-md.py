#!/usr/bin/env python3
"""静态文件服务：强制 UTF-8 编码，并把 .md 渲染成网页。

用法：serve-md.py [目录] [端口]
"""
import os
import sys
import html
import socketserver
import http.server
import urllib.parse

import markdown

PAGE = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
:root {{ color-scheme: light dark; }}
body {{ max-width: 46rem; margin: 0 auto; padding: 2rem 1.2rem 6rem;
  font: 16px/1.75 -apple-system, "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei", sans-serif; }}
h1,h2,h3,h4 {{ line-height: 1.35; margin: 1.8em 0 .6em; }}
h1 {{ font-size: 1.75em; border-bottom: 1px solid rgba(128,128,128,.35); padding-bottom: .4em; }}
h2 {{ font-size: 1.35em; border-bottom: 1px solid rgba(128,128,128,.2); padding-bottom: .3em; }}
h3 {{ font-size: 1.12em; }}
blockquote {{ margin: 1em 0; padding: .5em 1em; border-left: 3px solid #8888;
  background: rgba(128,128,128,.09); color: inherit; border-radius: 0 4px 4px 0; }}
blockquote p {{ margin: .3em 0; }}
code {{ background: rgba(128,128,128,.16); padding: .15em .4em; border-radius: 4px; font-size: .9em; }}
pre {{ background: rgba(128,128,128,.12); padding: 1em; border-radius: 6px; overflow-x: auto; }}
pre code {{ background: none; padding: 0; }}
table {{ border-collapse: collapse; width: 100%; margin: 1.2em 0; font-size: .92em; display: block; overflow-x: auto; }}
th, td {{ border: 1px solid rgba(128,128,128,.35); padding: .45em .7em; text-align: left; }}
th {{ background: rgba(128,128,128,.12); white-space: nowrap; }}
hr {{ border: none; border-top: 1px solid rgba(128,128,128,.3); margin: 2.5em 0; }}
a {{ color: #3b82f6; }}
.nav {{ font-size: .85em; margin-bottom: 2rem; opacity: .7; }}
</style></head><body>
<div class="nav"><a href="/">← 文件列表</a></div>
{body}
</body></html>"""


class Handler(http.server.SimpleHTTPRequestHandler):
    def guess_type(self, path):
        ctype = super().guess_type(path)
        if ctype and ctype.startswith("text/") and "charset" not in ctype:
            ctype += "; charset=utf-8"
        if ctype == "application/octet-stream":
            ext = os.path.splitext(path)[1].lower()
            if ext in (".md", ".json", ".txt", ".js", ".css"):
                ctype = "text/plain; charset=utf-8"
        return ctype

    def send_head(self):
        # 只对 .md 做渲染，其余走默认逻辑
        path = self.translate_path(self.path)
        if os.path.isdir(path) or not path.lower().endswith(".md") or not os.path.isfile(path):
            return super().send_head()

        with open(path, "rb") as f:
            md = f.read().decode("utf-8", errors="replace")
        body = markdown.markdown(
            md, extensions=["tables", "fenced_code", "toc", "sane_lists", "nl2br"]
        )
        title = os.path.basename(path)
        for line in md.splitlines():
            if line.startswith("# "):
                title = line[2:].strip()
                break
        data = PAGE.format(title=html.escape(title), body=body).encode("utf-8")

        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        return __import__("io").BytesIO(data)

    def list_directory(self, path):
        try:
            entries = sorted(os.listdir(path))
        except OSError:
            self.send_error(404, "No permission to list directory")
            return None

        rows = []
        for name in entries:
            if name.startswith("."):
                continue
            full = os.path.join(path, name)
            disp = name + ("/" if os.path.isdir(full) else "")
            url = urllib.parse.quote(name) + ("/" if os.path.isdir(full) else "")
            rows.append(f'<li><a href="{url}">{html.escape(disp)}</a></li>')

        body = ('<h1>目录</h1><ul style="line-height:2">' + "".join(rows) + "</ul>")
        data = PAGE.format(title="目录", body=body).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        return __import__("io").BytesIO(data)


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    root = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else ".")
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 8000
    os.chdir(root)

    def factory(*a, **kw):
        return Handler(*a, directory=root, **kw)

    with Server(("0.0.0.0", port), factory) as httpd:
        print(f"serving {root} at http://0.0.0.0:{port}/", flush=True)
        httpd.serve_forever()


if __name__ == "__main__":
    main()
