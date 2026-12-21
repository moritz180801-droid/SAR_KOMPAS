"""HTTP-Routenprüfung ohne Netz, Zugangsdaten oder bestehende Profile."""
import json
from io import BytesIO
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from storage import WebStore
from web import Handler
from workflow import Workflow


class MemorySocket:
    def __init__(self, request):
        self.input = BytesIO(request)
        self.output = BytesIO()

    def makefile(self, *args):
        return self.input

    def sendall(self, data):
        self.output.write(data)


class LocalHttpTests(unittest.TestCase):
    def setUp(self):
        self.store = WebStore(":memory:")
        self.addCleanup(self.store.close)
        self.address = "127.0.0.1:8765"
        self.server = SimpleNamespace(address=self.address,flow=Workflow(self.store,lambda:None))

    def request(self,path,payload=None,origin=None):
        body = json.dumps(payload).encode() if payload is not None else b""
        method = "POST" if body else "GET"
        head = (f"{method} {path} HTTP/1.0\r\nHost: {self.address}\r\n"
                f"Origin: {origin or 'http://'+self.address}\r\nContent-Type: application/json\r\n"
                f"Content-Length: {len(body)}\r\n\r\n").encode()
        sock = MemorySocket(head+body)
        Handler(sock,("127.0.0.1",1000),self.server)
        header,data = sock.output.getvalue().split(b"\r\n\r\n",1)
        return int(header.split()[1]),data

    def test_public_files_are_limited_to_interface(self):
        for path in ("/","/assets/style.css","/assets/app.js","/assets/Weihnachtsstern/schritt%201.png"):
            self.assertEqual(self.request(path)[0],200)
        for path in ("/.env","/profiles.sqlite3","/assets/../.env"):
            self.assertEqual(self.request(path)[0],404)
        self.assertEqual(self.request("/api/open",{},origin="http://example.invalid")[0],403)

    def test_partial_synthesis_returns_no_playable_result(self):
        flow=self.server.flow
        pid=self.store.save_profile(None,{"display_name":"Test","interests":[]})
        flow.action("connect",dict(ticket=flow.ticket,id=pid))
        with patch("workflow.speech_chunks",return_value=["Teil eins","Teil zwei"]), \
             patch("workflow.synthesize",side_effect=[b"first",RuntimeError("offline")]):
            code,body=self.request("/api/audio",dict(ticket=flow.ticket,text="Zwei Teile"))
        self.assertEqual(code,503)
        self.assertNotIn("audio",json.loads(body))

    def test_error_recovery_and_stale_request_over_http(self):
        pid=self.store.save_profile(None,{"display_name":"Test","interests":[]})
        def call(op,**data):
            code,body=self.request("/api/"+op,data)
            return code,json.loads(body)
        ticket=call("open")[1]["ticket"]
        ticket=call("connect",ticket=ticket,id=pid)[1]["ticket"]
        ticket=call("voiceTurn",ticket=ticket,text="Plaudern")[1]["state"]["ticket"]
        with patch("workflow.request_answer",side_effect=RuntimeError("private diagnostic")):
            code,data=call("answer",ticket=ticket,text="Test")
            self.assertEqual(code,503)
            self.assertNotIn("private diagnostic",data["error"])
        with patch("workflow.request_answer",return_value=("Testantwort","simuliert")):
            self.assertEqual(call("answer",ticket=ticket,text="Test"),(200,{"text":"Testantwort","model":"simuliert"}))
        call("disconnect",ticket=ticket)
        self.assertEqual(call("answer",ticket=ticket,text="Veraltet")[0],409)

