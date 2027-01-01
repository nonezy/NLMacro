"""Send synthetic events through both queues to a local, isolated HTTP sink."""
from collections import defaultdict
from dataclasses import replace
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
from urllib.parse import urlsplit

from PIL import Image, PngImagePlugin

import discord_notify as dn


def decode(headers, body):
    content_type = headers["Content-Type"]
    if content_type == "application/json":
        return json.loads(body), False
    mail = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: " + content_type.encode() + b"\r\n\r\n" + body)
    data, attachment = mail.iter_parts()
    assert attachment.get_filename() == "biome.png"
    assert attachment.get_content_type() == "image/png"
    png = attachment.get_payload(decode=True)
    assert b"private-metadata" not in png
    with Image.open(io.BytesIO(png)) as image:
        assert image.size == (320, 160)
    return json.loads(data.get_payload(decode=True)), True


class TestServer(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        size = int(self.headers["Content-Length"])
        path = urlsplit(self.path).path
        data = self.rfile.read(size)
        status = 204
        payload = b""
        if path == "/redirect":
            status = 307
        elif path == "/one" and not self.server.limited:
            self.server.limited = True
            status, payload = 429, b'{"retry_after": 0.15}'
        else:
            self.server.delivered[path].append((self.headers, data))
        self.send_response(status)
        if status == 307:
            self.send_header("Location", "/unexpected")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if payload:
            self.wfile.write(payload)


def exercise(server):
    invite = "https://www.roblox.com/share?code=private-example&type=Server"
    hooks = dn.webhook_settings(dict(
        private_server=invite, local_biome_images=True,
        webhook_url="https://discord.com/api/webhooks/1000001/fixture_one",
        webhook_url_2="https://discord.com/api/webhooks/1000002/fixture_two"))
    root = "http://127.0.0.1:" + str(server.server_port)
    # Preserve routing and privacy flags, substitute only the destinations.
    targets = [replace(hook, endpoint=root + suffix + "?wait=true")
               for hook, suffix in zip(hooks, ("/one", "/two"))]
    logs = []
    notifier = dn.Notifier(targets, logs.append, events=(
        "notify_status", "notify_summary", "notify_unknown", "notify_biome_start",
        "notify_biome_end", "notify_times", "notify_rejoin", "notify_connection",
        dn.MERCHANT_NOTICES["Jester"]))
    try:
        notifier.emit_status(True)
        notifier.observe_biome("NORMAL", first=True)
        notifier.observe_biome("WINDY")
        notifier.observe_biome("WINDY")
        notifier.observe_biome("untrusted-value")
        notifier.emit_merchant("Jester")
        notifier.emit_connection("waiting")
        notifier.emit_connection("waiting")
        notifier.record_activity("rejoin", 1, "")
        notifier.record_activity("caught", 25, "")
        notifier.emit_status(False)
    finally:
        notifier.close()
    assert not any(channel.worker.is_alive() for channel in notifier.channels)
    assert server.limited and set(server.delivered) == {"/one", "/two"}
    assert dn.send(root + "/redirect", dn.status_payload(True)) == "HTTP 307"
    assert "/unexpected" not in server.delivered
    titles = []
    for path in ("/one", "/two"):
        records = [decode(h, data) for h, data in server.delivered[path]]
        seen = [record["embeds"][0]["title"] for record, _ in records]
        summary = records[seen.index("Session summary")][0]["embeds"][0]["description"]
        assert "Caught · 25   Lost · 0" in summary
        assert len(records) == 10 and seen[1:6] == [
            "Biome Ended: NORMAL", "Biome Started: WINDY", "Biome Ended: WINDY",
            "Biome Started: UNKNOWN", "Merchant Arrived: Jester"], seen
        assert [i for i, (_, png) in enumerate(records) if png] == [2]
        for i, (record, _) in enumerate(records):
            raw = json.dumps(record)
            assert ("private-example" in raw) == (path == "/one" and i in (2, 5))
            assert not any(key in raw for key in ("private-metadata", "_local_biome", "untrusted-value"))
        titles.append(seen)
    assert titles[0] == titles[1] and len(logs) == 20
    assert not any("private-example" in line or "http" in line for line in logs)
    print("Two local queues, 10 events per destination, one successful retry after HTTP 429.")
    print("Verified order, redaction, UNKNOWN, two filtered PNGs, no shared invite on #2, HTTP 307 refused.")


def main():
    if {name for _, name in socket.if_nameindex()} != {"lo"}:
        raise SystemExit("Run in an isolated network namespace with loopback only")
    with tempfile.TemporaryDirectory() as folder, ThreadingHTTPServer(("127.0.0.1", 0), TestServer) as server:
        os.environ["XDG_DATA_HOME"] = folder
        path = Path(folder) / "nlmacro/biomes"
        path.mkdir(parents=True)
        meta = PngImagePlugin.PngInfo()
        meta.add_text("comment", "private-metadata")
        Image.new("RGB", (640, 320), (51, 30, 230)).save(path / "WINDY.png", pnginfo=meta)
        server.limited = False
        server.delivered = defaultdict(list)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            exercise(server)
        finally:
            server.shutdown()
            thread.join(2)
        assert not thread.is_alive()


if __name__ == "__main__":
    main()
