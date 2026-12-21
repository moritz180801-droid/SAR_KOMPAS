"""Lokale Website, Aufruf: python web.py [--config-dir ORDNER] [--database DATEI]."""
import argparse
import json
import mimetypes
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from llm_client import create_client
from storage import WebStore
from workflow import Expired, ROOT, Workflow


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def reply(self,status,data,mime):
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; media-src 'self' blob: data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def json(self,status,data):
        self.reply(status,json.dumps(data,ensure_ascii=False).encode(),"application/json; charset=utf-8")

    def local(self):
        return self.headers.get("Host") == self.server.address

    def do_GET(self):
        if not self.local():
            return self.json(403,{})
        path = unquote(urlsplit(self.path).path)
        if path == "/":
            file = ROOT/"assets"/"index.html"
        elif path.startswith("/assets/"):
            file = (ROOT/path.lstrip("/")).resolve()
            if not file.is_relative_to(ROOT/"assets"):
                return self.json(404,{})
        else:
            return self.json(404,{})
        if not file.is_file():
            return self.json(404,{})
        mime = {".js":"text/javascript; charset=utf-8",".css":"text/css; charset=utf-8",
                ".html":"text/html; charset=utf-8",".svg":"image/svg+xml"}.get(file.suffix)
        self.reply(200,file.read_bytes(),mime or mimetypes.guess_type(str(file))[0] or "application/octet-stream")

    def do_POST(self):
        if not self.local() or self.headers.get("Origin") != "http://"+self.server.address or self.headers.get_content_type() != "application/json":
            return self.json(403,{})
        try:
            op = self.path.removeprefix("/api/")
            size = int(self.headers["Content-Length"])
            if not 0<size<=16_000_000:
                return self.json(413,{"error":"Aufnahme zu groß. Bitte kürzer sprechen."})
            data = json.loads(self.rfile.read(size))
            flow = self.server.flow
            result = flow.external(op,data) if op in ("answer","audio","transcribe") else flow.action(op,data)
            self.json(200,result)
        except Expired as exc:
            self.json(409,{"error":str(exc)})
        except (ValueError, KeyError, TypeError):
            self.json(400,{"error":"Eingabe prüfen. Bitte Profil und Text prüfen. Bei geänderten Daten den Eintrag erneut auswählen."})
        except Exception:
            self.json(503,{"error":"Der Sprach- oder Dialogdienst ist gerade nicht erreichbar. Bitte Internetverbindung prüfen und den Sprachchat erneut starten."})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config-dir",type=Path,default=ROOT)
    parser.add_argument("--database",type=Path,default=ROOT/"profiles.sqlite3")
    parser.add_argument("--open-browser",action="store_true")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1",8765),Handler) as server:
        server.address = "127.0.0.1:8765"
        store = WebStore(args.database)
        server.flow = Workflow(store,lambda:create_client(args.config_dir))
        print("Website im Browser öffnen: http://127.0.0.1:8765  |  Beenden: Strg+C",flush=True)
        try:
            if args.open_browser:
                webbrowser.open("http://"+server.address)
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            store.close()


if __name__ == "__main__":
    main()

