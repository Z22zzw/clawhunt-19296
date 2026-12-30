"""Independent HTTP regression checks; use a freshly seeded disposable copy.

The optional --db path enables SQLite write-lock tests against that same copy.
No implementation-class names or source-text matching in functional checks.
"""
import argparse
import concurrent.futures
import http.cookiejar
import json
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
import urllib.error
import urllib.request


class Session:
    def __init__(self, base):
        self.base = base
        self.client = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
        )
        with self.client.open(base + "/", timeout=30) as response:
            html = response.read().decode()
        self.token = re.search(r'name="csrf-token" content="([^"]+)"', html).group(1)

    def request(self, path, payload=None, csrf="valid"):
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if csrf != "missing":
            headers["X-CSRF-Token"] = self.token if csrf == "valid" else "invalid"
        request = urllib.request.Request(
            self.base + path,
            data=None if payload is None else json.dumps(payload).encode(),
            headers=headers,
        )
        try:
            response = self.client.open(request, timeout=35)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            data = response.read().decode()
            try:
                body = json.loads(data)
            except json.JSONDecodeError:
                body = data
            return response.status, body

    def get(self, path):
        status, value = self.request(path)
        assert status == 200, (path, status, value)
        return value

    def stock(self, shop, sku="R10"):
        rows = self.get(f"/data?shop={shop}&sku={sku}")
        assert len(rows) == 1, rows
        return rows[0]

    def snapshot(self):
        return self.get("/data"), self.get("/ledger")

    def dispatch(self, shop, version, units, ticket, csrf="valid"):
        return self.request(
            f"/shops/{shop}/R10/dispatch",
            {"version": version, "units": units, "ticket": ticket},
            csrf,
        )

    def receive(self, ticket, csrf="valid"):
        return self.request(f"/transfers/{ticket}/receive", {}, csrf)


def per_sku(rows):
    seen = set()
    counts = {}
    for r in rows:
        key = (r["shop"], r["sku"])
        assert key not in seen, ("duplicate shelf", key)
        seen.add(key)
        assert min(r["stock"], r["inbound"], r["available"]) >= 0, r
        values = counts.setdefault(r["sku"], [r["available"], 0])
        assert r["available"] == values[0], ("warehouse disagreement", r)
        values[1] += r["stock"] + r["inbound"]
    return {sku: available + goods for sku, (available, goods) in counts.items()}


def movement(ticket, shop, units, stage="moving"):
    return dict(ticket=ticket, shop=shop, sku="R10", units=units, stage=stage)


def assert_movements(actual, expected):
    assert len(actual) == len(expected), actual
    for row, wanted in zip(actual, expected):
        assert {key: row.get(key) for key in wanted} == wanted, (row, wanted)


def assert_inventory(actual, baseline, ledger):
    """Derive expected quantities from base inventory and observed winning moves."""
    assert per_sku(actual) == per_sku(baseline), "per-SKU conservation"
    by_key = {(r["shop"], r["sku"]): dict(r) for r in baseline}
    actual_by_key = {(r["shop"], r["sku"]): r for r in actual}
    assert by_key.keys() == actual_by_key.keys(), "shelf coverage"
    for m in ledger:
        row = by_key[(m["shop"], m["sku"])]
        assert m["units"] > 0 and m["units"] % row["pack"] == 0
        for other in by_key.values():
            if other["sku"] == m["sku"]:
                other["available"] -= m["units"]
        row["stock" if m["stage"] == "received" else "inbound"] += m["units"]
    for key, expected in by_key.items():
        row = actual_by_key[key]
        for field in ("stock", "inbound", "available", "daily", "days", "reserve", "pack"):
            assert row[field] == expected[field], (key, field, row[field], expected[field])
        demand = max(0, row["daily"] * row["days"] + row["reserve"] - row["stock"] - row["inbound"])
        pack = row["pack"]
        assert row["demand"] == demand and row["suggest"] == pack * min(
            (demand + pack - 1) // pack, row["available"] // pack
        ), ("invalid recommendation", row)


def race(*calls):
    """Launch independent HTTP sessions together; does not claim measured overlap."""
    gate = threading.Barrier(len(calls))
    def invoke(call):
        gate.wait(timeout=10)
        return call()
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(calls)) as pool:
        pending = [pool.submit(invoke, call) for call in calls]
        return [task.result(timeout=45) for task in pending]


def ticket():
    return "R2-" + secrets.token_hex(8).upper()


def verify(base, db_path=None, timeout_ms=6000):
    observer = Session(base)
    a, b = Session(base), Session(base)
    baseline, ledger = observer.snapshot()
    assert ledger == [], "fresh seeded test copy required"
    east = observer.stock("EAST")
    west = observer.stock("WEST")
    assert (east["available"], east["suggest"], west["suggest"]) == (84, 60, 36), "unexpected test fixture"
    assert (east["inbound"], west["inbound"]) == (0, 0), "unexpected preexisting transfer"

    # Two shelves both try to reserve stock from one physical warehouse.
    t1, t2 = ticket(), ticket()
    responses = race(
        lambda: a.dispatch("EAST", east["lock_version"], 60, t1),
        lambda: b.dispatch("WEST", west["lock_version"], 36, t2),
    )
    statuses = [r[0] for r in responses]
    assert sorted(statuses) == [200, 422], statuses
    winner = statuses.index(200)
    won = [movement(t1, "EAST", 60), movement(t2, "WEST", 36)][winner]
    loser_shop = ["WEST", "EAST"][winner]
    assert observer.stock(won["shop"])["lock_version"] > [east, west][winner]["lock_version"]
    expected = [won]
    assert_movements(observer.get("/ledger"), expected)
    assert_inventory(observer.get("/data"), baseline, expected)
    print("PASS shared warehouse: only one competing reservation committed", statuses)

    # Concurrent stale-version submissions against the same shelf.
    loser = observer.stock(loser_shop)
    assert loser["suggest"] >= 24
    t3, t4 = ticket(), ticket()
    responses = race(
        lambda: a.dispatch(loser_shop, loser["lock_version"], 12, t3),
        lambda: b.dispatch(loser_shop, loser["lock_version"], 12, t4),
    )
    statuses = [r[0] for r in responses]
    assert sorted(statuses) == [200, 409], statuses
    accepted = [t3, t4][statuses.index(200)]
    expected.append(movement(accepted, loser_shop, 12))
    assert observer.stock(loser_shop)["lock_version"] > loser["lock_version"]
    state = observer.snapshot()
    assert a.dispatch(loser_shop, loser["lock_version"], 12, ticket())[0] == 409
    assert observer.snapshot() == state, "stale version modified state"
    assert_movements(observer.get("/ledger"), expected)
    assert_inventory(observer.get("/data"), baseline, expected)
    print("PASS one competing shelf version accepted", statuses)

    # Verify CSRF failures cannot alter data on either write endpoint.
    before = observer.snapshot()
    loser = observer.stock(loser_shop)
    for mode in ("missing", "invalid"):
        assert a.dispatch(loser_shop, loser["lock_version"], 12, ticket(), mode)[0] == 422
        assert a.receive(won["ticket"], mode)[0] == 422
        assert observer.snapshot() == before, f"CSRF rejected {mode} but mutated state"
    print("PASS invalid/missing CSRF, dispatch and receipt are atomic")

    # Concurrent receiving of both kinds of winning transfers, then replay.
    for m in expected:
        ref = m["ticket"]
        responses = race(lambda: a.receive(ref), lambda: b.receive(ref))
        assert sorted(r[0] for r in responses) == [200, 409], responses
        m["stage"] = "received"
        assert_movements(observer.get("/ledger"), expected)
        assert_inventory(observer.get("/data"), baseline, expected)
        before = observer.snapshot()
        assert a.receive(ref)[0] == 409 and observer.snapshot() == before
    print("PASS both competing receipts applied once, replay rejected")

    if db_path is None:
        print("SKIP SQLite lock tests: pass --db pointing to this test server's DB")
        return
    # Only test the same disposable database. Verify a fresh ticket generated
    # above exists in the nominated file, then hold a database writer lock.
    path = Path(db_path).resolve(strict=True)
    with sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=2) as db:
        assert db.execute("SELECT 1 FROM transfers WHERE ticket=?", (accepted,)).fetchone(), (
            "wrong database file", str(path)
        )
        valid = observer.stock(loser_shop)
        assert valid["suggest"] >= 12, valid
        lock_ref = ticket()
        before = observer.snapshot()
        db.execute("BEGIN IMMEDIATE")
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                started = threading.Event()
                def post():
                    started.set()
                    return a.dispatch(loser_shop, valid["lock_version"], 12, lock_ref)
                future = pool.submit(post)
                assert started.wait(timeout=3)
                time.sleep(0.4)
                try:
                    assert not future.done(), "request did not wait for short writer lock"
                finally:
                    db.rollback()
                result = future.result(timeout=35)
            assert result[0] == 200, result
        finally:
            if db.in_transaction:
                db.rollback()
        expected.append(movement(lock_ref, loser_shop, 12))
        assert_movements(observer.get("/ledger"), expected)
        assert_inventory(observer.get("/data"), baseline, expected)
        print("PASS short external SQLite writer lock, successful atomic dispatch")

        before = observer.snapshot()
        db.execute("BEGIN IMMEDIATE")
        try:
            started = time.monotonic()
            status, result = b.receive(lock_ref)
            elapsed = time.monotonic() - started
            assert status == 503, (status, result)
            assert elapsed >= max(0, timeout_ms / 1000 - 1), ("busy timeout too early", elapsed)
        finally:
            db.rollback()
        assert observer.snapshot() == before, "timed-out receipt mutated state"
        assert b.receive(lock_ref)[0] == 200
        expected[-1]["stage"] = "received"
        assert_movements(observer.get("/ledger"), expected)
        assert_inventory(observer.get("/data"), baseline, expected)
        print("PASS external SQLite lock timeout, no mutation, retry succeeds", round(elapsed, 2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    parser.add_argument("--db", help="SQLite file of the same disposable running application")
    parser.add_argument("--timeout-ms", type=int, default=6000)
    args = parser.parse_args()
    verify(f"http://127.0.0.1:{args.port}", args.db, args.timeout_ms)
