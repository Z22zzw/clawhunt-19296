"""Tests of the verifier, NOT a test of a Rails application."""
import copy
import contextlib
import io
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import subprocess
import sys
import threading
import unittest
from urllib.parse import parse_qs, urlparse
from check_r2 import assert_inventory, assert_movements, movement, verify


def seed():
    result = []
    for sku, available, pack, specs in (
        ("R10", 84, 12, ((11, 13, 4, 9, 0), (5, 9, 4, 5, 0))),
        ("T20", 21, 6, ((48, 4, 3, 6, 0), (2, 7, 4, 8, 6))),
        ("M30", 4, 8, ((7, 10, 2, 6, 0), (20, 5, 2, 4, 0))),
    ):
        for shop, (stock, daily, days, reserve, inbound) in zip(("EAST", "WEST"), specs):
            result.append(dict(shop=shop, sku=sku, stock=stock, daily=daily, days=days,
                               reserve=reserve, inbound=inbound, available=available,
                               pack=pack, lock_version=0))
    return sorted(result, key=lambda row: (row["shop"], row["sku"]))


def recommendations(rows):
    for row in rows:
        gap = max(0, row["daily"] * row["days"] + row["reserve"] - row["stock"] - row["inbound"])
        pack = row["pack"]
        row["demand"] = gap
        row["suggest"] = pack * min((gap + pack - 1) // pack, row["available"] // pack)
    return rows


class Fixture:
    def __init__(self, mutation=None):
        self.rows = seed()
        self.moves = []
        self.lock = threading.Lock()
        self.mutation = mutation
        outer = self
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.handle_req()
            def do_POST(self):
                self.handle_req()
            def log_message(self, *_):
                pass
            def handle_req(self):
                url = urlparse(self.path)
                with outer.lock:
                    status, body = outer.route(
                        self.command, url.path, parse_qs(url.query),
                        self.headers.get("X-CSRF-Token"),
                        json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                        if self.command == "POST" else {},
                    )
                is_html = isinstance(body, str)
                encoded = (body if is_html else json.dumps(body)).encode()
                self.send_response(status)
                self.send_header("Content-Type", "text/html" if is_html else "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self
    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
    @property
    def base(self):
        return f"http://127.0.0.1:{self.server.server_port}"

    def route(self, method, path, filters, csrf, data):
        if method == "GET" and path == "/":
            return 200, '<meta name="csrf-token" content="token">门店补货 中心仓 已入库 ' + " ".join(m["ticket"] for m in self.moves)
        if method == "GET" and path == "/data":
            rows = recommendations(copy.deepcopy(self.rows))
            return 200, [r for r in rows if all(r[k] in v for k, v in filters.items())]
        if method == "GET" and path == "/ledger":
            ledger = copy.deepcopy(self.moves)
            if self.mutation == "ledger" and ledger:
                ledger[0]["units"] += 1
            return 200, ledger
        if method != "POST" or (csrf != "token" and self.mutation != "no_csrf"):
            return 422, {}
        m = re.fullmatch(r"/shops/([^/]+)/([^/]+)/dispatch", path)
        if m:
            shop, sku = m.groups()
            row = next((r for r in self.rows if (r["shop"], r["sku"]) == (shop, sku)), None)
            if row is None:
                return 404, {}
            new_ticket = data.get("ticket")
            raw = str(data.get("units"))
            if not re.fullmatch(r"[0-9]{1,8}", raw) or raw.startswith("0"):
                return 422, {}
            units = int(raw)
            if not isinstance(new_ticket, str) or not re.fullmatch(r"[A-Z0-9-]{4,30}", new_ticket):
                return 422, {}
            if data["version"] != row["lock_version"] or any(t["ticket"] == new_ticket for t in self.moves):
                return 409, {}
            recommendations(self.rows)
            if units <= 0 or units % row["pack"] or units > row["suggest"]:
                return 422, {}
            if self.mutation != "no_version":
                row["lock_version"] += 1
            row["inbound"] += units
            for r in self.rows:
                if r["sku"] == sku:
                    r["available"] -= units
            self.moves.append(dict(ticket=new_ticket, shop=shop, sku=sku, units=units, stage="moving"))
            recommendations(self.rows)
            return 200, row.copy()
        m = re.fullmatch(r"/transfers/([^/]+)/receive", path)
        if m:
            ref = m.group(1)
            transfer = next((t for t in self.moves if t["ticket"] == ref), None)
            if transfer is None:
                return 404, {}
            if transfer["stage"] != "moving":
                return 409, {}
            transfer["stage"] = "received"
            row = next(r for r in self.rows if r["shop"] == transfer["shop"] and r["sku"] == transfer["sku"])
            row["stock"] += transfer["units"]
            row["inbound"] -= transfer["units"]
            row["lock_version"] += 1
            return 200, transfer.copy()
        return 404, {}


class VerifierTests(unittest.TestCase):
    def test_original_http_verifier_passes_fixture(self):
        with Fixture() as fake:
            result = subprocess.run([sys.executable, str(Path(__file__).with_name("check.py")),
                                     str(fake.server.server_port)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_http_mutant_rejected(self):
        with Fixture("ledger") as fake:
            result = subprocess.run([sys.executable, str(Path(__file__).with_name("check.py")),
                                     str(fake.server.server_port)], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("dispatch ledger identity and quantity", result.stderr)

    def test_nonadvancing_shelf_version_rejected(self):
        with Fixture("no_version") as fake:
            result = subprocess.run([sys.executable, str(Path(__file__).with_name("check.py")),
                                     str(fake.server.server_port)], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("successful dispatch advances shelf version", result.stderr)

    def test_r2_http_races_pass_fixture(self):
        with Fixture() as fake, contextlib.redirect_stdout(io.StringIO()):
            verify(fake.base)  # SQLite lock branch intentionally not simulated.

    def test_r2_rejects_wrong_ledger(self):
        with Fixture("ledger") as fake, contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(AssertionError):
                verify(fake.base)

    def test_r2_rejects_missing_csrf_check(self):
        with Fixture("no_csrf") as fake, contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(AssertionError):
                verify(fake.base)

    def test_per_sku_conservation_rejects_cross_sku_shift(self):
        baseline = recommendations(seed())
        changed = copy.deepcopy(baseline)
        changed[0]["stock"] += 1
        next(r for r in changed if r["sku"] != changed[0]["sku"])["stock"] -= 1
        with self.assertRaises(AssertionError):
            assert_inventory(recommendations(changed), baseline, [])


if __name__ == "__main__":
    unittest.main()
