# -*- coding: utf-8 -*-
"""
Tests for the /oficina routes of serve_lan.py: the live state (activity rules,
no message ids) and the path whitelist. Fake signal files in a throwaway
folder and a fake supervisor; nothing real is read:

    python3 test_serve_lan.py
"""

import os as _os; _os.environ["YMIR_HOUSEHOLD"] = "sample"  # tests use the sample household
import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import serve_lan as sl  # noqa: E402

NOW = 1_800_000_000.0
MIN = 60


def agent(aid="erwin", state_dir="C:/x/channels/erwin", helpers=()):
    return {"id": aid, "service": aid, "state_dir": state_dir, "helpers": list(helpers)}


class EstadoTest(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="office_test_")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        for patch in (mock.patch.object(sl.ymir_paths, "division_dir", lambda d: self.dir),):
            patch.start()
            self.addCleanup(patch.stop)

    def signal(self, name, reaction, age_s):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"reaction": reaction, "on": {"chat": "-100999", "message": 4242}}, fh)
        os.utime(path, (NOW - age_s, NOW - age_s))

    def estado(self, roster, services, supervisor=True):
        status = {"services": services} if supervisor else None
        with mock.patch.object(sl, "office_roster", lambda: roster), \
                mock.patch.object(sl, "ymir_status", lambda: status):
            return sl.office_estado(now=NOW)

    def activity(self, reaction, age_s, service="running", name="working_signal.json"):
        if reaction:
            self.signal(name, reaction, age_s)
        out = self.estado([agent()], [{"id": "erwin", "state": service, "since": "2026-11-26T08:00:00"}])
        return out["agents"][0]

    def test_working_recent(self):
        a = self.activity(sl.REACTION_WORKING, 5 * MIN)
        self.assertEqual(a["activity"], "working")
        self.assertIsNotNone(a["since"])
        self.assertNotEqual(a["since"], "2026-11-26T08:00:00")

    def test_working_stale_is_idle(self):
        a = self.activity(sl.REACTION_WORKING, 21 * MIN)
        self.assertEqual(a["activity"], "idle")
        self.assertEqual(a["since"], "2026-11-26T08:00:00")

    def test_sleeping(self):
        self.assertEqual(self.activity(sl.REACTION_SLEEPING, 4 * 3600)["activity"], "sleeping")

    def test_sleeping_stale(self):
        self.assertEqual(self.activity(sl.REACTION_SLEEPING, 6 * 3600)["activity"], "idle")

    def test_done(self):
        self.assertEqual(self.activity(sl.REACTION_DONE, 2 * MIN)["activity"], "done")

    def test_done_stale(self):
        self.assertEqual(self.activity(sl.REACTION_DONE, 4 * MIN)["activity"], "idle")

    def test_no_signal_is_idle(self):
        self.assertEqual(self.activity(None, 0)["activity"], "idle")

    def test_unknown_reaction_is_idle(self):
        self.assertEqual(self.activity("X", 1 * MIN)["activity"], "idle")

    def test_not_running_is_away_even_with_fresh_signal(self):
        for state in ("stopped", "failed", "blocked", "disabled", "starting", "waiting"):
            self.assertEqual(self.activity(sl.REACTION_WORKING, 1 * MIN, service=state)["activity"], "away", state)

    def test_joy_and_ymir_use_their_own_file(self):
        self.signal("working_signal-joy.json", sl.REACTION_WORKING, 1 * MIN)
        roster = [agent("erwin", "C:/x/channels/erwin"), agent("joy", "C:/x/channels/joy"),
                  agent("ymir", "C:/x/channels/ymir-admin")]
        svc = [{"id": i, "state": "running"} for i in ("erwin", "joy", "ymir")]
        got = {a["id"]: a["activity"] for a in self.estado(roster, svc)["agents"]}
        self.assertEqual(got, {"erwin": "idle", "joy": "working", "ymir": "idle"})
        self.signal("working_signal-ymir-admin.json", sl.REACTION_DONE, 1 * MIN)
        got = {a["id"]: a["activity"] for a in self.estado(roster, svc)["agents"]}
        self.assertEqual(got["ymir"], "done")

    def test_vacant_desk(self):
        vacant = {"id": "health", "service": "health", "state_dir": None, "helpers": [], "vacant": True}
        a = self.estado([vacant], [{"id": "health", "state": "disabled"}])["agents"][0]
        self.assertEqual((a["activity"], a["service"], a["since"]), ("vacant", "disabled", None))

    def test_helpers(self):
        out = self.estado([agent(helpers=["erwin-announce", "erwin-x"])],
                          [{"id": "erwin", "state": "running"}, {"id": "erwin-announce", "state": "failed"}])
        self.assertEqual(out["agents"][0]["helpers"],
                         [{"id": "erwin-announce", "state": "failed"}, {"id": "erwin-x", "state": "unknown"}])

    def test_no_supervisor(self):
        self.signal("working_signal.json", sl.REACTION_WORKING, 2 * MIN)
        out = self.estado([agent(), agent("joy", "C:/x/channels/joy")], [], supervisor=False)
        self.assertFalse(out["supervisor"])
        self.assertEqual([a["service"] for a in out["agents"]], ["unknown", "unknown"])
        self.assertEqual([a["activity"] for a in out["agents"]], ["working", "away"])

    def test_never_leaks_message_ids(self):
        self.signal("working_signal.json", sl.REACTION_WORKING, 1 * MIN)
        text = json.dumps(self.estado([agent()], [{"id": "erwin", "state": "running"}]))
        for secret in ("-100999", "4242", '"on"', "chat", "message"):
            self.assertNotIn(secret, text)

    def test_never_raises(self):
        with open(os.path.join(self.dir, "working_signal.json"), "w") as fh:
            fh.write("{not json")
        self.assertEqual(self.activity(None, 0)["activity"], "idle")

        def boom():
            raise RuntimeError("x")
        with mock.patch.object(sl, "office_roster", boom), mock.patch.object(sl, "ymir_status", boom):
            out = sl.office_estado(now=NOW)
        self.assertEqual((out["supervisor"], out["agents"]), (False, []))

    def test_real_registry_roster(self):
        roster = sl.office_roster()
        ids = [a["id"] for a in roster]
        self.assertNotIn("dashboard", ids)
        self.assertIn("ymir", ids)            # service ymir-agent
        self.assertNotIn("ymir-agent", ids)
        self.assertIn("health", ids)
        by = {a["id"]: a for a in roster}
        self.assertIn("ymir-watch", by["ymir"]["helpers"])
        self.assertIn("joy-remind", by["joy"]["helpers"])


class RoutesTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="office_site_")
        for rel, body in {"index.html": "<html>oficina</html>", "office.css": "a{}", "js/main.js": "//",
                          "refs/1.webp": "x", "shots/a.png": "x", "PLAN.md": "x", "tool.py": "x",
                          "secret.txt": "x", ".hidden.js": "x"}.items():
            full = os.path.join(cls.dir, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w") as fh:
                fh.write(body)
        cls.patch = mock.patch.object(sl, "OFFICE_DIR", cls.dir)
        cls.patch.start()
        cls.rebuilds = mock.patch.object(sl, "needs_rebuild", side_effect=AssertionError("rebuild check on /oficina"))
        cls.rebuilds.start()
        cls.status = mock.patch.object(sl, "ymir_status", lambda: None)
        cls.status.start()
        cls.httpd = sl.Server(("127.0.0.1", 0), sl.Handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        for p in (cls.patch, cls.rebuilds, cls.status):
            p.stop()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def get(self, path):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", path)
        r = c.getresponse()
        body = r.read()
        c.close()
        return r.status, r, body

    def test_allowed(self):
        self.assertEqual(self.get("/oficina/")[0], 200)
        self.assertIn(b"oficina", self.get("/oficina/")[2])
        self.assertEqual(self.get("/oficina/office.css")[0], 200)
        self.assertEqual(self.get("/oficina/js/main.js")[0], 200)

    def test_redirect(self):
        status, r, _ = self.get("/oficina")
        self.assertEqual((status, r.getheader("Location")), (301, "/oficina/"))

    def test_estado(self):
        status, r, body = self.get("/oficina/estado.json")
        self.assertEqual(status, 200)
        self.assertEqual(r.getheader("Cache-Control"), "no-store")
        data = json.loads(body)
        self.assertEqual(set(data), {"generated", "supervisor", "agents"})
        self.assertFalse(data["supervisor"])

    def test_blocked(self):
        for path in ("/oficina/../EXCEL%20DATA/x", "/oficina/refs/1.webp", "/oficina/shots/a.png",
                     "/oficina/PLAN.md", "/oficina/tool.py", "/oficina/secret.txt", "/oficina/.hidden.js",
                     "/oficina/%2e%2e/serve_lan.py", "/oficina/..%2fserve_lan.py", "/oficina/js/../../serve_lan.py",
                     "/oficina/..%5cserve_lan.py", "/oficina/js/", "/oficina/missing.js",
                     "/EXCEL%20DATA/", "/BACKUPS/", "/ARCHIVE/", "/SRC/etl/build_data.py", "/serve_lan.py",
                     "/oficinax/index.html"):
            self.assertEqual(self.get(path)[0], 404, path)


if __name__ == "__main__":
    unittest.main()
