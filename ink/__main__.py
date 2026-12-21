"""Loopback only. Never map HTTP paths to the checkout or store uploaded text."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from threading import Thread
from tempfile import TemporaryDirectory
from urllib.parse import unquote

from .layout import DEFAULT
from .wired import ports
from .documents import DEFAULTS
from .recipes import LIBRARY, expand, fill_forms, spreadsheet
from .proof import Bench
from .studio import Studio
from .thumbnails import thumbnail

WEB = Path(__file__).resolve().parents[1] / 'web'
STATIC = {'/':('index.html','text/html'), '/style.css':('style.css','text/css'),
          '/player.js':('player.js','text/javascript'), '/machine.js':('machine.js','text/javascript'),
          '/player.css':('player.css','text/css'),
          '/workspace.js':('workspace.js','text/javascript'), '/editor.js':('editor.js','text/javascript'),
          '/objects.js':('objects.js','text/javascript'),
          '/history.js':('history.js','text/javascript'),
          '/rotation.js':('rotation.js','text/javascript'),
          '/selection.js':('selection.js','text/javascript'),
          '/gestures.js':('gestures.js','text/javascript'),
          '/inspector.js':('inspector.js','text/javascript'),
          '/insertion.js':('insertion.js','text/javascript'),
          '/drawing.js':('drawing.js','text/javascript'),
          '/repaint.js':('repaint.js','text/javascript'),
          '/grid.js':('grid.js','text/javascript'),
          '/library.js':('library.js','text/javascript'),
          '/app.js':('app.js','text/javascript'), '/document.js':('document.js','text/javascript')}
JOB = re.compile(r'/api/([0-9a-f]{32})/([a-z0-9.]+)(?:[?]from=([0-9]{1,8}))?')


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, data, kind='application/json', cache='no-store'):
        if not isinstance(data,bytes):
            data = json.dumps(data,ensure_ascii=True,allow_nan=False).encode()
        self.send_response(status)
        self.send_header('Content-Type',kind)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control',cache)
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def handle_request(self):
        host = f'127.0.0.1:{self.server.server_port}'
        if self.headers.get('Host') != host or self.headers.get('Origin', 'http://'+host) != 'http://'+host:
            return self.send(403,{'error':'只接受本机页面。'})
        post = self.command=='POST'
        studio = self.server.studio
        if post:
            if self.headers.get_content_type()!='application/json':
                return self.send(415,{'error':'需要 JSON。'})
            size = int(self.headers.get('Content-Length','0'))
            if not 0<size<=65536:
                return self.send(413,{'error':'项目大小超过限制。'})
            data = json.loads(self.rfile.read(size).decode())
            if type(data) is not dict:
                raise ValueError('需要项目对象。')
            if self.path=='/api/machine':
                return self.send(200,studio.target(data))
            if self.path=='/api/recipe':
                return self.send(200,expand(data))
            if self.path=='/api/table':
                return self.send(200,spreadsheet(data))
            if self.path=='/api/forms':
                return self.send(200,fill_forms(data))
            if self.path=='/api/book':
                return self.send(200,studio.book(data.get('id'),data.get('document')))
            if self.path=='/api/preview':
                return self.send(200,studio.preview(data))
        elif self.path=='/api/machine':
            return self.send(200,studio.target())
        elif self.path=='/api/ports':
            return self.send(200,dict(ports=sorted(ports())))
        elif self.path in STATIC:
            name, kind = STATIC[self.path]
            return self.send(200,(WEB/name).read_bytes(),kind+'; charset=utf-8')
        elif match := re.fullmatch(r'/api/thumbnails/([^/?]{1,200})\.png',self.path):
            return self.send(200,thumbnail(unquote(match[1])),'image/png','private, max-age=600')
        elif self.path=='/api/documents':
            return self.send(200,dict(defaults=DEFAULTS,library=LIBRARY))
        elif self.path=='/api/defaults':
            return self.send(200,DEFAULT)
        match = JOB.fullmatch(self.path)
        if not match:
            raise KeyError
        key, op, cursor = match.groups()
        if post and op=='player':
            return self.send(200,studio.play(key,data))
        if post and op=='write':
            raise ValueError('请在播放器中确认开始书写。')
        if post:
            return self.send(200,studio.action(key,op,data.get('digest')))
        kind = ('image/png' if op.endswith('.png') else
                'application/zip' if op in ('packets.zip','book.zip') else
                'application/octet-stream' if op=='job.ink2' else 'application/json')
        return self.send(200,studio.read(key,op,int(cursor) if cursor else None),kind)

    def do_GET(self):
        try:
            self.handle_request()
        except KeyError:
            self.send(404,{'error':'任务不存在或已过期。'})
        except (UnicodeError, json.JSONDecodeError, RecursionError):
            self.send(400,{'error':'无法解析项目。'})
        except ValueError as error:
            self.send(400,{'error':str(error)})
        except ConnectionError:
            pass
        except Exception:
            self.send(500,{'error':'处理失败，请重新预览。'})

    do_POST = do_GET


def main():
    parser = argparse.ArgumentParser(description='InkRail · 本机书写工作台')
    parser.add_argument('--precompile', action='store_true',help='预编译本机仿真程序后退出')
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--exit-on-eof', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.precompile:
        from mechanics.simulation import precompile
        print(precompile())
        return
    Path('out').mkdir(exist_ok=True)
    with TemporaryDirectory(dir='out') as temp, ThreadingHTTPServer(('127.0.0.1',args.port),Handler) as server:
        server.studio = Studio(Bench(temp))
        print(f'InkRail http://127.0.0.1:{server.server_port}/',flush=True)
        if args.exit_on_eof:
            def stop_on_eof():
                sys.stdin.buffer.read()
                server.shutdown()
            Thread(target=stop_on_eof, daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.studio.close()


if __name__=='__main__':
    main()
