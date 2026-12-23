"""Native monitor -> real loopback worker -> durable relay/health acceptance.

Actual WSGI monitor and relay applications are used. Synthetic aggregate
inputs and local credentials never represent real patients or operational
permission. Transport acknowledgements, externally attested review
records and clinical incident resolution remain distinct.
"""
import copy
import hashlib
import json
import os
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch
from wsgiref.simple_server import make_server

from caeval import institution_access as access
from caeval import institution_committee as committee
from caeval import institution_lifecycle_monitor as monitor
from caeval import lifecycle_monitor as core
from caeval import monitor_alert_health as health
from caeval import monitor_alert_relay as relay
from caeval import monitor_alert_store as store
from caeval import monitor_alert_worker as worker
from caeval import monitor_ingestion as ingestion
from tests_unit.test_lifecycle_monitor import spec, report, incident, action
from tests_unit.test_unified_assessment import UnifiedAssessmentTests


def secret_file(path, token):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as output:
        output.write(token + "\n")
    return path


def pin(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def expected_alerts(plan, entries):
    # Derive stable identities from independent expected native condition
    # names, never from the observed transport envelope.
    from caeval import diagnostic_imaging as d
    return {d._digest([plan["digest"], ident]): {"id": d._digest([plan["digest"], ident]),
                                               "kind": kind, "severity": severity}
            for ident, kind, severity in entries}


def transition_oracle(previous, current):
    result = []
    for key in sorted(current.keys() - previous.keys()):
        result.append({"transition": "newly_reported", "alert": current[key]})
    for key in sorted(previous.keys() & current.keys()):
        if previous[key]["severity"] != current[key]["severity"]:
            result.append({"transition": "severity_changed", "alert": current[key],
                           "previous_severity": previous[key]["severity"]})
    for key in sorted(previous.keys() - current.keys()):
        result.append({"transition": "no_longer_reported", "alert": previous[key]})
    return result


class NativeMonitorDeliveryTests(unittest.TestCase):
    plan = UnifiedAssessmentTests.plan
    freeze = UnifiedAssessmentTests.freeze

    def audit_time(self):
        return int(datetime.fromisoformat(self.day).replace(
            hour=12, tzinfo=timezone.utc).timestamp()) + self.audit_seconds

    def setUp(self):
        self.day = "2020-01-08"
        self.clock = 1000
        self.audit_seconds = 0
        # The monitor reconstructs each persisted event at its actual
        # audit timestamp. Keep synthetic audit and grant clocks aligned
        # with the monitor date, including initial account creation.
        # Do not patch process-global time.time: HTTP and relay timing
        # and the test runner should remain real.
        clock = SimpleNamespace(time=self.audit_time)
        for module in (access, ingestion):
            patcher = patch.object(module, "time", clock)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(monitor, "_today", side_effect=lambda: self.day)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(health, "_now", side_effect=lambda: self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)
        UnifiedAssessmentTests.setUp(self)

    def advance_day(self, day):
        # A weekly schedule is longer than ten-minute source grants.
        # Do not silently extend expired credentials or sessions.
        prior = {k: v["grant"] for k, v in self.pipelines.items()}
        self.assertGreater(day, self.day)
        self.day = day
        for role in ("admin", "operator", "observer"):
            with self.assertRaises(access.AccessDenied):
                access.session(self.root, self.tokens[role])
            self.tokens[role] = access.login(self.root, role, self.password)
            self.actors[role] = access.session(self.root, self.tokens[role])
        self.admin = self.actors["admin"]
        self.operator = self.actors["operator"]
        self.observer = self.actors["observer"]
        for vendor, pipe in self.pipelines.items():
            previous = prior[vendor]
            self.assertGreaterEqual(self.audit_time(), previous["expires"])
            with self.assertRaises(access.AccessDenied):
                ingestion.check(self.root, previous["bearer_token"])
            pipe["grant"] = self.grant(pipe["id"])
            self.assertNotEqual(pipe["grant"]["grant_id"], previous["grant_id"])
            pipe["source_secret"].write_text(
                pipe["grant"]["bearer_token"] + "\n", encoding="ascii")
            with self.assertRaises(access.AccessDenied):
                ingestion.check(self.root, previous["bearer_token"])

    def initialize(self):
        self.admin = self.actors["admin"]
        self.operator = self.actors["operator"]
        self.observer = self.actors["observer"]
        a = self.plan(vid="a", version="v1")
        b = self.plan(vid="b", version="v1")
        self.programme = self.freeze({
            "programme_id": "native-delivery-programme", "plans": [a, b],
            "requirements": [
                {"id": "fhir-a", "kind": "fhir", "plan_id": a, "family": None},
                {"id": "fhir-b", "kind": "fhir", "plan_id": b, "family": None},
            ],
        })
        self.pipelines = {}
        self.source_available = True
        self.source_calls = []

        def source_app(port):
            application = ingestion.App(self.root, port)

            def wrapped(env, start):
                self.source_calls.append((env["REQUEST_METHOD"], env["PATH_INFO"]))
                if not self.source_available:
                    raw = b'{"error":"unavailable"}'
                    start("503 Service Unavailable", [
                        ("Content-Type", "application/json"), ("Content-Length", str(len(raw)))])
                    return [raw]
                return application(env, start)
            return wrapped

        self.source = self.server(source_app, ingestion.QuietHandler)
        for vendor in ("a", "b"):
            self.pipelines[vendor] = self.make_pipeline(vendor)

    def server(self, factory, handler):
        server = make_server("127.0.0.1", 0, lambda env, start: [],
                             handler_class=handler)
        server.set_app(factory(server.server_port))
        thread = threading.Thread(target=server.serve_forever,
                                  kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        return server

    def grant(self, ident):
        return ingestion.issue(self.root, self.admin, {
            "monitor_id": ident, "owner": self.operator["user_id"],
            "scopes": ["report", "incident", "check"], "ttl_seconds": 600,
            "max_uses": 20,
        }, confirmed=True)

    def make_pipeline(self, vendor):
        raw = spec(self.programme)
        raw.update(monitor_id="native-delivery-" + vendor, vendor_id=vendor)
        plan = monitor.preview(self.root, self.admin, raw)
        ident = monitor.freeze(self.root, self.admin, raw, plan["digest"], confirmed=True)
        grant = self.grant(ident)
        directory = self.root.parent / ("delivery-" + vendor)
        directory.mkdir(mode=0o700)
        source_secret = secret_file(directory / "source.secret", grant["bearer_token"])
        sink_secret = secret_file(directory / "sink.secret", pin("fictional-relay-" + vendor))
        local_store = directory / "outbox.sqlite3"
        local_relay = directory / "relay.sqlite3"
        heartbeat = directory / "health.sqlite3"
        store.initialize(local_store, ident, plan["digest"])
        relay.initialize(local_relay, ident, plan["digest"])
        requests = []
        available = {"sink": True}

        def sink_app(port):
            application = relay.App(local_relay, port, sink_secret)

            def wrapped(env, start):
                # Record only delivery key/path; never retain bearer headers.
                requests.append((env.get("HTTP_IDEMPOTENCY_KEY"), env["PATH_INFO"]))
                if not available["sink"]:
                    raw = b'{"error":"unavailable"}'
                    start("503 Service Unavailable", [
                        ("Content-Type", "application/json"), ("Content-Length", str(len(raw)))])
                    return [raw]
                return application(env, start)
            return wrapped

        sink = self.server(sink_app, relay.QuietHandler)
        cfg = {"source_port": self.source.server_port, "sink_port": sink.server_port, "timeout": 3}
        preview = worker.preview(local_store, **cfg)
        worker.bind(local_store, cfg, preview["digest"], confirmed=True)
        health.initialize(heartbeat, preview["digest"], 120, 30)
        return {"plan": plan, "id": ident, "grant": grant, "store": local_store,
                "relay": local_relay, "health": heartbeat, "source_secret": source_secret,
                "sink_secret": sink_secret, "approval": preview["digest"],
                "requests": requests, "available": available}

    def cycle(self, pipe):
        self.clock += 1
        return health.run_cycle(pipe["health"], pipe["approval"], lambda: worker.cycle(
            pipe["store"], pipe["approval"], pipe["source_secret"], pipe["sink_secret"]))

    def submit(self, pipe, request_id, *events):
        document = {"schema": "lifecycle-ingestion/1", "request_id": request_id,
                    "events": [{"kind": kind, "document": doc} for kind, doc in events],
                    "confirmed": True}
        token = pipe["grant"]["bearer_token"]
        receipt = ingestion.submit(self.root, token, document)
        self.assertEqual(ingestion.submit(self.root, token, document), receipt)
        return receipt

    def feed(self, pipe, expected):
        value = ingestion.check(self.root, pipe["grant"]["bearer_token"])
        self.assertEqual(value["monitor_id"], pipe["id"])
        self.assertEqual(value["plan_digest"], pipe["plan"]["digest"])
        self.assertEqual(value["as_of"], self.day)
        self.assertEqual({a["id"]: a for a in value["alerts"]}, expected)
        self.assertEqual(len(value["alerts"]), len(expected))
        self.assertEqual(value["attention_required"], bool(expected))
        self.assertFalse(value["decision_grade"])
        self.assertFalse(value["deployment_authorized"])
        self.assertTrue(all(set(r) == {"id", "kind", "severity"} for r in value["alerts"]))
        return value

    def delivered(self, pipe, result, previous, current, expected_feed):
        self.assertEqual(result["events"], len(transition_oracle(previous, current)))
        self.assertEqual(result["destination_acceptance_attested"], bool(result["events"]))
        self.assertFalse(result["human_delivery_verified"])
        self.assertFalse(result["deployment_authorized"])
        state = store.status(pipe["store"])
        self.assertIsNone(state["pending"])
        self.assertEqual(state["checkpoint"]["feed"], expected_feed)
        self.assertEqual(state["last_ack"]["attempt_digest"], result["attempt_digest"])
        self.assertFalse(state["delivery_verified"])
        self.assertFalse(health.status(pipe["health"])["attention_required"])
        self.assertFalse(health.status(pipe["health"])["human_delivery_verified"])
        if result["events"]:
            inbox = relay.inbox(pipe["relay"])
            row = next(r for r in inbox["batches"]
                       if r["envelope"]["attempt_digest"] == result["attempt_digest"])
            envelope = row["envelope"]
            self.assertEqual(envelope["monitor_id"], pipe["id"])
            self.assertEqual(envelope["plan_digest"], pipe["plan"]["digest"])
            self.assertEqual(envelope["as_of"], self.day)
            self.assertEqual(envelope["sequence"], state["sequence"])
            self.assertEqual(envelope["events"], transition_oracle(previous, current))
            self.assertEqual(set(envelope), {
                "schema", "attempt_digest", "monitor_id", "plan_digest", "as_of", "sequence", "events"})
            raw = json.dumps(envelope)
            for private in (pipe["grant"]["bearer_token"], "fictional-incident", "numerator",
                            "denominator", "external_record_digest", "source_digest", "target"):
                self.assertNotIn(private, raw)
            self.assertFalse(inbox["human_delivery_verified"])
            self.assertFalse(inbox["clinical_safety_established"])
            return row
        return None

    def test_native_two_scope_delivery_and_clinical_resolution_boundary(self):
        self.initialize()
        a, b = self.pipelines["a"], self.pipelines["b"]
        initial_a = expected_alerts(a["plan"], [("missing_window:0", "missing_window", "moderate")])
        initial_b = expected_alerts(b["plan"], [("missing_window:0", "missing_window", "moderate")])
        self.assertFalse(set(initial_a) & set(initial_b))
        for pipe, expected in ((a, initial_a), (b, initial_b)):
            row = self.delivered(pipe, self.cycle(pipe), {}, expected, self.feed(pipe, expected))
            self.assertEqual(relay.inbox(pipe["relay"])["pending_count"], 1)
            review = relay.review(pipe["relay"], row["envelope"]["attempt_digest"],
                                  row["payload_digest"], pin("external-review-" + pipe["id"]),
                                  confirmed=True)
            self.assertFalse(review["alert_resolved"])
            self.assertFalse(review["human_delivery_verified"])
            self.assertEqual(relay.inbox(pipe["relay"])["pending_count"], 0)
            self.assertEqual(self.feed(pipe, expected)["alerts"], list(expected.values()))
            before = len(pipe["requests"])
            self.delivered(pipe, self.cycle(pipe), expected, expected, self.feed(pipe, expected))
            self.assertEqual(len(pipe["requests"]), before)

        before_b = store.status(b["store"])
        # Late aggregate delivery resolves a missing-window condition.
        # It is not proof of clinical safety; all authority flags remain false.
        self.submit(a, "late-window-a", ("report", report(a["plan"], n=0)))
        self.delivered(a, self.cycle(a), initial_a, {}, self.feed(a, {}))
        self.assertEqual(store.status(b["store"]), before_b)
        self.feed(b, initial_b)
        self.advance_day("2020-01-15")
        # Candidate b still missing the first window. Candidate a has a
        # boundary-equal threshold and an externally recorded incident.
        self.submit(a, "second-window-a", ("report", report(a["plan"], 1, n=1)),
                    ("incident", incident(a["plan"])))
        alerts_a = expected_alerts(a["plan"], [
            ("threshold:1:adverse", "threshold", "serious"),
            ("threshold:1:success", "threshold", "serious"),
            ("incident:fictional-incident", "incident", "serious"),
        ])
        row = self.delivered(a, self.cycle(a), {}, alerts_a, self.feed(a, alerts_a))
        # Recording a relay review of the transport batch cannot make any
        # native source alert disappear or change the native monitor.
        before = monitor.detail(self.root, self.admin, a["id"])
        relay.review(a["relay"], row["envelope"]["attempt_digest"], row["payload_digest"],
                     pin("external-review-threshold"), confirmed=True)
        self.assertEqual(monitor.detail(self.root, self.admin, a["id"]), before)
        self.feed(a, alerts_a)
        snap = committee.freeze(self.root, self.admin)["snapshot_id"]
        with self.assertRaises(access.AccessDenied):
            monitor.record_action(self.root, self.operator, a["id"],
                                  action(a["plan"], "incident:fictional-incident",
                                         "document_external_resolution"), confirmed=True)
        monitor.record_action(self.root, self.admin, a["id"],
                              action(a["plan"], "incident:fictional-incident", "acknowledge"),
                              confirmed=True)
        self.feed(a, alerts_a)
        monitor.record_action(self.root, self.admin, a["id"],
                              action(a["plan"], "incident:fictional-incident",
                                     "document_external_resolution"), confirmed=True)
        threshold_only = {k: v for k, v in alerts_a.items() if v["kind"] == "threshold"}
        self.delivered(a, self.cycle(a), alerts_a, threshold_only, self.feed(a, threshold_only))
        status = monitor.detail(self.root, self.admin, a["id"])["status"]
        self.assertTrue(status["attention_required"])
        self.assertFalse(status["clinical_safety_established"])
        self.assertFalse(status["deployment_authorized"])
        historical = committee.snapshot(self.root, self.observer, snap)
        self.assertEqual(historical["snapshot_id"], snap)
        # The committee inventory is a minimized coverage projection, not
        # the full monitor event ledger. The incident may cease requiring
        # attention without changing the coarse alert count or attention flag.
        frozen_monitors = historical["payload"]["lifecycle_inventory"]["lifecycle_monitors"]
        current_monitors = committee.overview(self.root, self.observer)["lifecycle_inventory"]["lifecycle_monitors"]
        self.assertEqual(frozen_monitors, current_monitors)
        alerts_b = expected_alerts(b["plan"], [
            ("missing_window:0", "missing_window", "moderate"),
            ("missing_window:1", "missing_window", "moderate"),
        ])
        self.delivered(b, self.cycle(b), initial_b, alerts_b, self.feed(b, alerts_b))
        self.assertFalse(set(threshold_only) & set(alerts_b))
        # A genuinely changed coverage date and completed window roster
        # makes the frozen committee evidence stale. This is separate
        # from review of a relay delivery or an incident action.
        self.advance_day("2020-01-22")
        ended_a = dict(threshold_only)
        ended_a.update(expected_alerts(a["plan"], [
            ("missing_window:2", "missing_window", "moderate"),
            ("schedule_ended", "schedule_ended", "moderate"),
        ]))
        self.delivered(a, self.cycle(a), threshold_only, ended_a, self.feed(a, ended_a))
        self.assertFalse(committee.snapshot(self.root, self.observer, snap)["current"])
        with self.assertRaises(access.AccessDenied):
            committee.disposition(self.root, self.admin, snap, "defer", "Synthetic stale coverage")

    def test_real_transport_interruption_retry_scope_and_revocation(self):
        self.initialize()
        a, b = self.pipelines["a"], self.pipelines["b"]
        first = expected_alerts(a["plan"], [("missing_window:0", "missing_window", "moderate")])
        initial = self.feed(a, first)
        # Relay really commits the delivery, but the worker's local
        # acknowledgement is interrupted after the HTTP response.
        with patch.object(store, "acknowledge", side_effect=RuntimeError("synthetic interruption")):
            with self.assertRaises(RuntimeError):
                self.cycle(a)
        pending = store.status(a["store"])["pending"]
        self.assertIsNotNone(pending)
        self.assertEqual(store.status(a["store"])["sequence"], 0)
        self.assertEqual(relay.inbox(a["relay"])["pending_count"], 1)
        self.assertIn("last_cycle_failed", health.status(a["health"])["issues"])
        before = len(self.source_calls)
        first_request = a["requests"][-1]
        self.source_available = False
        resumed = self.cycle(a)
        self.assertTrue(resumed["resumed_pending"])
        self.assertEqual(resumed["attempt_digest"], pending["digest"])
        self.assertEqual(len(self.source_calls), before)
        self.assertEqual(a["requests"][-1], first_request)
        self.delivered(a, resumed, {}, first, initial)
        self.assertEqual(relay.inbox(a["relay"])["pending_count"], 1)
        # The next poll fails rather than treating an outage as empty.
        checkpoint = store.status(a["store"])
        with self.assertRaises(ValueError):
            self.cycle(a)
        self.assertEqual(store.status(a["store"]), checkpoint)
        self.source_available = True

        # A valid credential for a different source monitor cannot be
        # consumed by this bound outbox. Checkpoint and relay unchanged.
        a["source_secret"].write_text(b["grant"]["bearer_token"] + "\n", encoding="ascii")
        before_relay = relay.inbox(a["relay"])
        with self.assertRaises(ValueError):
            self.cycle(a)
        self.assertEqual(store.status(a["store"]), checkpoint)
        self.assertEqual(relay.inbox(a["relay"]), before_relay)
        a["source_secret"].write_text(a["grant"]["bearer_token"] + "\n", encoding="ascii")

        # A genuinely revoked native capability fails closed. Reissue an
        # explicitly scoped replacement; old token never becomes valid.
        old_grant = a["grant"]
        ingestion.revoke(self.root, self.admin, old_grant["grant_id"])
        with self.assertRaises(access.AccessDenied):
            ingestion.check(self.root, old_grant["bearer_token"])
        with self.assertRaises(ValueError):
            self.cycle(a)
        self.assertEqual(store.status(a["store"]), checkpoint)
        a["grant"] = self.grant(a["id"])
        a["source_secret"].write_text(a["grant"]["bearer_token"] + "\n", encoding="ascii")
        self.delivered(a, self.cycle(a), first, first, self.feed(a, first))
        self.assertEqual(relay.inbox(a["relay"]), before_relay)
        with self.assertRaises(access.AccessDenied):
            ingestion.check(self.root, old_grant["bearer_token"])

        # A sink outage retains the exact prepared transition. No new
        # source poll is allowed until it is durably acknowledged.
        self.submit(a, "late-window-recovery", ("report", report(a["plan"], n=0)))
        a["available"]["sink"] = False
        with self.assertRaises(ValueError):
            self.cycle(a)
        pending = store.status(a["store"])["pending"]
        self.assertEqual(pending["batch"]["events"], transition_oracle(first, {}))
        calls = len(self.source_calls)
        a["available"]["sink"] = True
        resumed = self.cycle(a)
        self.assertEqual(resumed["attempt_digest"], pending["digest"])
        self.assertTrue(resumed["resumed_pending"])
        self.assertEqual(len(self.source_calls), calls)
        self.delivered(a, resumed, first, {}, self.feed(a, {}))
        self.assertEqual(relay.inbox(a["relay"])["pending_count"], 2)

        # A second valid monitor remains isolated from the failed one.
        second = expected_alerts(b["plan"], [("missing_window:0", "missing_window", "moderate")])
        self.delivered(b, self.cycle(b), {}, second, self.feed(b, second))
        self.assertEqual(relay.inbox(b["relay"])["pending_count"], 1)
        self.assertFalse(health.status(b["health"])["attention_required"])
        self.clock += 120
        self.assertIn("success_overdue", health.status(a["health"])["issues"])
        self.assertIn("success_overdue", health.status(b["health"])["issues"])
        self.delivered(b, self.cycle(b), second, second, self.feed(b, second))
        self.assertIn("success_overdue", health.status(a["health"])["issues"])

    def native_history(self, pipe):
        """Actual committed event and ingestion-receipt rows, not a feed proxy."""
        with access.db(self.root) as conn:
            ingestion._inventory(conn)
            events = [dict(r) for r in conn.execute(
                "SELECT e.kind,e.item,e.digest,e.actor,e.audit_seq,a.at "
                "FROM lifecycle_monitor_events e JOIN audit a ON a.seq=e.audit_seq "
                "WHERE e.monitor=? ORDER BY e.audit_seq", (pipe["id"],))]
            requests = [dict(r) for r in conn.execute(
                "SELECT r.grant_id,r.request_id,r.request_digest,r.digest,r.audit_seq,"
                "r.payload,a.at FROM lifecycle_ingestion_requests r "
                "JOIN lifecycle_ingestion_grants g ON g.id=r.grant_id "
                "JOIN audit a ON a.seq=r.audit_seq WHERE g.monitor=? ORDER BY r.audit_seq",
                (pipe["id"],))]
        return {"events": events, "requests": requests}

    def scoped_grant(self, pipe, scopes, max_uses=4, ttl=600):
        return ingestion.issue(self.root, self.admin, {
            "monitor_id": pipe["id"], "owner": self.operator["user_id"],
            "scopes": list(scopes), "ttl_seconds": ttl, "max_uses": max_uses,
        }, confirmed=True)

    def usage(self, grant):
        rows = ingestion.grants(self.root, self.admin)
        return next(r for r in rows if r["id"] == grant["grant_id"])

    @staticmethod
    def request_document(request_id, *events):
        return {"schema": "lifecycle-ingestion/1", "request_id": request_id,
                "events": [{"kind": kind, "document": document}
                           for kind, document in events], "confirmed": True}

    def verify_receipt_rows(self, pipe, grants):
        """Check exact request-to-event lineage, order and native lifetime."""
        from caeval import diagnostic_imaging as d
        history = self.native_history(pipe)
        events = {r["digest"]: r for r in history["events"]}
        self.assertEqual(len(events), len(history["events"]))
        self.assertEqual(sorted(r["audit_seq"] for r in history["events"]),
                         [r["audit_seq"] for r in history["events"]])
        by_id = {g["grant_id"]: g for g in grants}
        for row in history["requests"]:
            payload = json.loads(row["payload"])
            grant = by_id[row["grant_id"]]
            self.assertEqual(d._digest(payload), row["digest"])
            self.assertEqual(payload["grant_id"], grant["grant_id"])
            self.assertEqual(payload["request_id"], row["request_id"])
            self.assertEqual(payload["monitor_id"], pipe["id"])
            self.assertFalse(payload["decision_grade"])
            self.assertLess(row["at"], grant["expires"])
            for digest in payload["event_digests"]:
                event = events[digest]
                self.assertLess(event["audit_seq"], row["audit_seq"])
                self.assertLessEqual(event["at"], row["at"])
                self.assertIn(event["kind"], grant["scopes"])
                self.assertEqual(event["actor"], self.operator["user_id"])
        return history

    def test_scoped_http_poll_and_transactional_ingestion_lifetime(self):
        self.initialize()
        a, b = self.pipelines["a"], self.pipelines["b"]
        # Commission the actual worker with a separate check-only
        # credential. Submit writes using a different grant, not via a
        # browser session or a privileged polling token.
        old = a["grant"]
        reader = self.scoped_grant(a, ("check",), max_uses=1)
        writer = self.scoped_grant(a, ("report", "incident"), max_uses=4)
        a["grant"] = reader
        a["source_secret"].write_text(reader["bearer_token"] + "\n", encoding="ascii")
        ingestion.revoke(self.root, self.admin, old["grant_id"])
        token, read_token = writer["bearer_token"], reader["bearer_token"]
        self.assertNotEqual(token, read_token)
        approval = ingestion.check_polling_credential(
            self.root, read_token, a["id"], a["plan"]["digest"], minimum_remaining=600)
        self.assertEqual(approval["scope"], "check")
        self.assertEqual(approval["remaining_seconds"], 600)
        self.assertTrue(approval["source_authentication_checked"])
        self.assertFalse(approval["live_http_checked"])
        for monitor_id, digest, remaining in (
                (b["id"], b["plan"]["digest"], 60),
                (a["id"], b["plan"]["digest"], 60),
                (a["id"], a["plan"]["digest"], 601)):
            with self.assertRaises((ValueError, access.AccessDenied)):
                ingestion.check_polling_credential(
                    self.root, read_token, monitor_id, digest, minimum_remaining=remaining)
        with self.assertRaises(ValueError):
            ingestion.check_polling_credential(
                self.root, token, a["id"], a["plan"]["digest"], minimum_remaining=60)
        with self.assertRaises(access.AccessDenied):
            ingestion.check(self.root, token)
        with self.assertRaises(access.AccessDenied):
            ingestion.check(self.root, old["bearer_token"])

        first = expected_alerts(a["plan"], [
            ("missing_window:0", "missing_window", "moderate")])
        second = expected_alerts(b["plan"], [
            ("missing_window:0", "missing_window", "moderate")])
        self.delivered(a, self.cycle(a), {}, first, self.feed(a, first))
        self.delivered(b, self.cycle(b), {}, second, self.feed(b, second))
        state_a = store.status(a["store"])
        state_b = store.status(b["store"])
        inbox_b = relay.inbox(b["relay"])
        native_b = self.native_history(b)

        # A missing-window action is valid at its historical date. It
        # must remain auditable after the report removes that alert.
        acknowledged = action(a["plan"], "missing_window:0", "acknowledge")
        ack_digest = monitor.record_action(
            self.root, self.admin, a["id"], acknowledged, confirmed=True)
        self.assertEqual(ack_digest, core.action(
            a["plan"], acknowledged, {"missing_window:0"})["digest"])
        self.feed(a, first)
        before = self.native_history(a)
        self.assertEqual([r["kind"] for r in before["events"]], ["action"])
        self.assertEqual(before["requests"], [])
        good = report(a["plan"], n=0)
        foreign = report(b["plan"], n=0)
        future = report(a["plan"], 1, n=0)
        changed = copy.deepcopy(good)
        changed["metrics"][0]["numerator"] = 11
        # Valid first event + invalid second event must roll back both
        # the event and receipt. No partially committed source condition
        # may change either candidate's durable delivery.
        for invalid in (foreign, future, changed):
            req = self.request_document(
                "same-retry-id", ("report", good), ("report", invalid))
            with self.assertRaises((ValueError, access.AccessDenied)):
                ingestion.submit(self.root, token, req)
            self.assertEqual(self.native_history(a), before)
            self.assertEqual(self.usage(writer)["used"], 0)
            self.assertEqual(store.status(a["store"]), state_a)
            self.assertEqual(store.status(b["store"]), state_b)
            self.feed(a, first)
            self.feed(b, second)
        req = self.request_document("same-retry-id", ("report", good))
        with self.assertRaises(ValueError):
            ingestion.submit(self.root, read_token, req)
        self.assertEqual(self.usage(reader)["used"], 0)

        # Force the receipt audit to occur at the exact exclusive grant
        # expiry, after the report has been staged in the transaction.
        # The native receipt-lifetime check must roll back all writes.
        real_audit = ingestion.u._audit
        crossed = []
        def delayed_receipt(conn, actor, kind, object_id):
            if kind == ingestion.USE:
                crossed.append(kind)
                offset = self.audit_seconds + writer["expires"] - self.audit_time()
                with patch.object(self, "audit_seconds", offset):
                    return real_audit(conn, actor, kind, object_id)
            return real_audit(conn, actor, kind, object_id)
        with patch.object(ingestion.u, "_audit", side_effect=delayed_receipt):
            with self.assertRaises(ValueError):
                ingestion.submit(self.root, token, req)
        self.assertEqual(crossed, [ingestion.USE])
        self.assertEqual(self.native_history(a), before)
        self.assertEqual(self.usage(writer)["used"], 0)
        self.feed(a, first)

        # With one second remaining, the identical previously rolled
        # back request is valid. Both the actual event and receipt are
        # now durable, exactly ordered and strictly before grant expiry.
        self.audit_seconds = 599
        receipt = ingestion.submit(self.root, token, req)
        self.assertEqual(receipt["event_digests"], [core.report(a["plan"], good)["digest"]])
        self.assertEqual(ingestion.submit(self.root, token, req), receipt)
        self.assertEqual(self.usage(writer)["used"], 1)
        durable = self.verify_receipt_rows(a, (writer,))
        self.assertEqual(len(durable["events"]), 2)
        self.assertEqual(len(durable["requests"]), 1)
        self.assertEqual(durable["requests"][0]["at"], writer["expires"] - 1)
        self.assertEqual(durable["events"][-1]["at"], writer["expires"] - 1)
        # Exact historical action is idempotent after the alert no
        # longer exists. A novel action on that absent alert is refused.
        self.assertEqual(monitor.record_action(
            self.root, self.admin, a["id"], acknowledged, confirmed=True), ack_digest)
        with self.assertRaises(ValueError):
            monitor.record_action(
                self.root, self.admin, a["id"],
                action(a["plan"], "missing_window:0", "document_external_resolution"),
                confirmed=True)
        self.assertEqual(self.native_history(a), durable)

        # A polling grant's use cap applies to ingestion, not reads.
        # Multiple exact HTTP reads do not consume its one write slot.
        for _ in range(2):
            self.delivered(a, self.cycle(a), first if _ == 0 else {}, {}, self.feed(a, {}))
        self.assertEqual(self.usage(reader)["used"], 0)
        self.assertEqual(self.usage(writer)["used"], 1)
        self.assertEqual(store.status(b["store"]), state_b)
        self.assertEqual(relay.inbox(b["relay"]), inbox_b)
        self.assertEqual(self.native_history(b), native_b)

        self.audit_seconds = 600
        # At exact expiry, neither a historical write retry nor a
        # historical polling approval authorizes further access.
        for grant in (reader, writer):
            self.assertEqual(self.usage(grant)["state"], "expired")
        with self.assertRaises(access.AccessDenied):
            ingestion.submit(self.root, token, req)
        with self.assertRaises(access.AccessDenied):
            ingestion.check(self.root, read_token)
        with self.assertRaises(ValueError):
            ingestion.check_polling_credential(
                self.root, read_token, a["id"], a["plan"]["digest"], minimum_remaining=1)
        prior_checkpoint = store.status(a["store"])
        with self.assertRaises(ValueError):
            self.cycle(a)
        self.assertEqual(store.status(a["store"]), prior_checkpoint)
        self.assertEqual(self.native_history(a), durable)

        # A fresh credential is a different authorization and leaves
        # the historical request and its original grant untouched.
        replacement = self.scoped_grant(a, ("check",), max_uses=1)
        a["grant"] = replacement
        a["source_secret"].write_text(replacement["bearer_token"] + "\n", encoding="ascii")
        self.delivered(a, self.cycle(a), {}, {}, self.feed(a, {}))
        self.assertEqual(self.native_history(a), durable)
        self.assertEqual(self.usage(reader)["state"], "expired")
        self.assertEqual(self.usage(writer)["used"], 1)
        self.assertEqual(self.usage(replacement)["used"], 0)
        self.assertFalse(health.status(a["health"])["attention_required"])
        self.assertFalse(monitor.detail(self.root, self.admin, a["id"])["status"]["deployment_authorized"])

    def race(self, calls):
        """Start native transactions together; accept only documented policy errors.

        Each closure calls a public API, which opens its own SQLite
        connection. No monkeypatched authorization or write lock.
        A timeout or database error is a test failure, not a refusal.
        """
        start = threading.Barrier(len(calls), timeout=15)

        def invoke(name, callback):
            start.wait()
            try:
                return name, True, callback()
            except ValueError as exc:
                return name, False, str(exc)

        with ThreadPoolExecutor(max_workers=len(calls)) as pool:
            futures = [pool.submit(invoke, name, callback) for name, callback in calls.items()]
            rows = [future.result(timeout=30) for future in futures]
        self.assertEqual({row[0] for row in rows}, set(calls))
        return {name: (ok, result) for name, ok, result in rows}

    def race_submissions(self, grant, requests):
        token = grant["bearer_token"]
        return self.race({
            name: lambda request=request: ingestion.submit(self.root, token, request)
            for name, request in requests.items()
        })

    def assert_receipt_count(self, grant, count):
        self.assertEqual(self.usage(grant)["used"], count)
        with access.db(self.root) as conn:
            ingestion._inventory(conn)
            actual = conn.execute(
                "SELECT count(*) FROM lifecycle_ingestion_requests WHERE grant_id=?",
                (grant["grant_id"],)).fetchone()[0]
            self.assertEqual(actual, count)

    def test_native_concurrent_identical_and_conflicting_retries_are_linearizable(self):
        self.initialize()
        a, b = self.pipelines["a"], self.pipelines["b"]
        writer = self.scoped_grant(a, ("report", "incident"), max_uses=4)
        other = self.scoped_grant(b, ("report", "incident"), max_uses=4)
        a_missing = expected_alerts(a["plan"], [
            ("missing_window:0", "missing_window", "moderate")])
        b_missing = expected_alerts(b["plan"], [
            ("missing_window:0", "missing_window", "moderate")])
        self.delivered(a, self.cycle(a), {}, a_missing, self.feed(a, a_missing))
        self.delivered(b, self.cycle(b), {}, b_missing, self.feed(b, b_missing))

        good = report(a["plan"], n=0)
        notice = incident(a["plan"])
        req = self.request_document(
            "shared-native-retry", ("report", good), ("incident", notice))
        same = self.race_submissions(writer, {"retry-%d" % i: req for i in range(6)})
        self.assertTrue(all(ok for ok, _ in same.values()), same)
        receipt = same["retry-0"][1]
        self.assertTrue(all(value == receipt for _, value in same.values()))
        self.assertEqual(receipt["event_digests"], [
            core.report(a["plan"], good)["digest"], core.incident(a["plan"], notice)["digest"]])
        self.assert_receipt_count(writer, 1)
        history = self.verify_receipt_rows(a, (writer,))
        self.assertEqual([r["kind"] for r in history["events"]], ["report", "incident"])
        self.assertEqual(len(history["requests"]), 1)
        self.assertEqual(history["requests"][0]["request_id"], "shared-native-retry")
        self.assertEqual(json.loads(history["requests"][0]["payload"]), receipt)
        self.assertEqual(self.native_history(b), {"events": [], "requests": []})

        # A conflicting retry must fail even when the new document
        # would have been admissible as a fresh independent incident.
        second_notice = dict(notice, incident_id="new-fictional-incident")
        mismatched = self.request_document(
            "shared-native-retry", ("report", good), ("incident", second_notice))
        retry = self.race_submissions(writer, {
            "old": req, "old-again": req, "conflict": mismatched,
        })
        self.assertEqual(retry["old"], (True, receipt))
        self.assertEqual(retry["old-again"], (True, receipt))
        self.assertFalse(retry["conflict"][0])
        self.assertIn("request identity already used", retry["conflict"][1])
        self.assertEqual(self.native_history(a), history)

        # Same request ID in a different grant is a different request
        # namespace, while same-window competing contents remain
        # mutually exclusive under the immutable monitor record rule.
        low = report(b["plan"], n=0)
        high = report(b["plan"], n=2)
        choices = {
            "low": self.request_document("shared-native-retry", ("report", low)),
            "high": self.request_document("shared-native-retry", ("report", high)),
        }
        competing = self.race_submissions(other, choices)
        winners = [name for name, (ok, _) in competing.items() if ok]
        losers = [name for name, (ok, _) in competing.items() if not ok]
        self.assertEqual(len(winners), 1)
        self.assertEqual(len(losers), 1)
        winner, loser = winners[0], losers[0]
        self.assertIn("request identity already used", competing[loser][1])
        b_report = choices[winner]["events"][0]["document"]
        b_receipt = competing[winner][1]
        self.assertEqual(b_receipt["event_digests"], [core.report(b["plan"], b_report)["digest"]])
        self.assert_receipt_count(other, 1)
        b_history = self.verify_receipt_rows(b, (other,))
        self.assertEqual(len(b_history["events"]), 1)
        self.assertEqual(len(b_history["requests"]), 1)
        self.assertEqual(ingestion.submit(self.root, other["bearer_token"], choices[winner]), b_receipt)
        # Reusing a different request ID cannot bypass immutable report
        # content; a failed write cannot leave a receipt or use count.
        new_id = dict(choices[loser], request_id="different-request")
        with self.assertRaisesRegex(access.AccessDenied, "immutable monitor record"):
            ingestion.submit(self.root, other["bearer_token"], new_id)
        self.assertEqual(self.native_history(b), b_history)
        self.assertEqual(self.native_history(a), history)

        a_alerts = expected_alerts(a["plan"], [
            ("incident:fictional-incident", "incident", "serious")])
        b_alerts = {} if winner == "low" else expected_alerts(b["plan"], [
            ("threshold:0:adverse", "threshold", "serious"),
            ("threshold:0:success", "threshold", "serious")])
        self.delivered(a, self.cycle(a), a_missing, a_alerts, self.feed(a, a_alerts))
        self.delivered(b, self.cycle(b), b_missing, b_alerts, self.feed(b, b_alerts))
        self.assertFalse(set(a_alerts) & set(b_alerts))
        self.assertEqual(relay.inbox(a["relay"])["pending_count"], 2)
        self.assertEqual(relay.inbox(b["relay"])["pending_count"], 2)

    def test_concurrent_distinct_receipts_cannot_exceed_grant_capacity(self):
        self.initialize()
        a, b = self.pipelines["a"], self.pipelines["b"]
        writer = self.scoped_grant(a, ("report", "check"), max_uses=2)
        good = report(a["plan"], n=0)
        sealed = core.report(a["plan"], good)
        requests = {"request-%d" % i: self.request_document(
            "request-%d" % i, ("report", good)) for i in range(6)}
        a_before = expected_alerts(a["plan"], [
            ("missing_window:0", "missing_window", "moderate")])
        self.delivered(a, self.cycle(a), {}, a_before, self.feed(a, a_before))
        b_before = self.native_history(b)
        results = self.race_submissions(writer, requests)
        succeeded = {key: value for key, (ok, value) in results.items() if ok}
        refused = {key: value for key, (ok, value) in results.items() if not ok}
        self.assertEqual(len(succeeded), 2)
        self.assertEqual(len(refused), 4)
        self.assertTrue(all("grant usage limit" in msg for msg in refused.values()))
        self.assert_receipt_count(writer, 2)
        history = self.verify_receipt_rows(a, (writer,))
        self.assertEqual(len(history["events"]), 1)
        self.assertEqual(history["events"][0]["digest"], sealed["digest"])
        self.assertEqual(len(history["requests"]), 2)
        self.assertEqual({row["request_id"] for row in history["requests"]}, set(succeeded))
        self.assertTrue(all(r["event_digests"] == [sealed["digest"]]
                            for r in succeeded.values()))
        self.assertEqual(self.native_history(b), b_before)
        # Exact prior receipt retries remain available at capacity.
        # A different previously refused request still cannot write.
        repeated = self.race_submissions(writer, requests)
        for key in succeeded:
            self.assertEqual(repeated[key], (True, succeeded[key]))
        for key in refused:
            self.assertFalse(repeated[key][0])
            self.assertIn("grant usage limit", repeated[key][1])
        self.assertEqual(self.native_history(a), history)
        # A check-scoped grant is still allowed to read when all its
        # write slots have been consumed. The bound worker obtains the
        # same exact native feed using its separate original grant.
        self.assertEqual(ingestion.check(self.root, writer["bearer_token"]), self.feed(a, {}))
        self.delivered(a, self.cycle(a), a_before, {}, self.feed(a, {}))
        self.assert_receipt_count(writer, 2)

    def test_concurrent_valid_and_rolled_back_batch_share_request_identity(self):
        self.initialize()
        a, b = self.pipelines["a"], self.pipelines["b"]
        writer = self.scoped_grant(a, ("report", "incident"), max_uses=3)
        good = report(a["plan"], n=0)
        bad = report(b["plan"], n=0)
        notice = incident(a["plan"])
        successful = self.request_document(
            "contested-request", ("report", good))
        rejected = self.request_document(
            "contested-request", ("incident", notice), ("report", bad))
        results = self.race_submissions(writer, {
            "valid": successful, "invalid": rejected})
        self.assertTrue(results["valid"][0], results)
        self.assertFalse(results["invalid"][0], results)
        history = self.verify_receipt_rows(a, (writer,))
        self.assertEqual(len(history["events"]), 1)
        self.assertEqual(history["events"][0]["kind"], "report")
        self.assertEqual(len(history["requests"]), 1)
        self.assertEqual(self.native_history(b), {"events": [], "requests": []})
        self.assert_receipt_count(writer, 1)
        # No half-written incident can survive the invalid batch,
        # regardless of which transaction acquired the lock first.
        self.feed(a, {})
        incident_only = self.request_document("fresh-incident", ("incident", notice))
        self.assertEqual(ingestion.submit(
            self.root, writer["bearer_token"], incident_only)["event_digests"],
            [core.incident(a["plan"], notice)["digest"]])
        new = self.verify_receipt_rows(a, (writer,))
        self.assertEqual(new["events"][:1], history["events"])
        self.assertEqual(new["requests"][:1], history["requests"])
        self.assertEqual(len(new["events"]), 2)
        self.assertEqual(len(new["requests"]), 2)
        self.assert_receipt_count(writer, 2)

    def test_native_revocation_races_never_commit_after_revocation_audit(self):
        self.initialize()
        a, b = self.pipelines["a"], self.pipelines["b"]
        unrelated = self.scoped_grant(b, ("report", "check"), max_uses=2)
        b_before = self.native_history(b)
        grants, committed = [], {}
        for i in range(4):
            grant = self.scoped_grant(a, ("incident", "check"), max_uses=1)
            grants.append(grant)
            notice = dict(incident(a["plan"]), incident_id="race-incident-%d" % i)
            req = self.request_document("revocation-race", ("incident", notice))
            token = grant["bearer_token"]
            outcome = self.race({
                "submit": lambda: ingestion.submit(self.root, token, req),
                "revoke": lambda: ingestion.revoke(self.root, self.admin, grant["grant_id"]),
            })
            self.assertEqual(outcome["revoke"], (True, None))
            self.assertEqual(self.usage(grant)["state"], "revoked")
            self.assert_receipt_count(grant, int(outcome["submit"][0]))
            with self.assertRaises(access.AccessDenied):
                ingestion.check(self.root, token)
            with self.assertRaises(access.AccessDenied):
                ingestion.submit(self.root, token, req)
            with access.db(self.root) as conn:
                row = conn.execute(
                    "SELECT audit_seq,revoked_seq FROM lifecycle_ingestion_grants WHERE id=?",
                    (grant["grant_id"],)).fetchone()
                self.assertLess(row["audit_seq"], row["revoked_seq"])
                receipts = conn.execute(
                    "SELECT audit_seq FROM lifecycle_ingestion_requests WHERE grant_id=?",
                    (grant["grant_id"],)).fetchall()
                self.assertEqual(len(receipts), int(outcome["submit"][0]))
                if receipts:
                    self.assertLess(row["audit_seq"], receipts[0]["audit_seq"])
                    self.assertLess(receipts[0]["audit_seq"], row["revoked_seq"])
                    expected = core.incident(a["plan"], notice)["digest"]
                    self.assertEqual(outcome["submit"][1]["event_digests"], [expected])
                    committed[notice["incident_id"]] = expected
                else:
                    self.assertIn("invalid capability", outcome["submit"][1])
        # Each race allows either legal serialization; never infer that
        # a scheduler happened to exercise both orders. The audit rows
        # identify the actual observed linearization for every case.
        history = self.verify_receipt_rows(a, grants)
        self.assertEqual(len(history["events"]), len(committed))
        self.assertEqual(len(history["requests"]), len(committed))
        self.assertEqual({r["item"]: r["digest"] for r in history["events"]}, committed)
        self.assertEqual(self.native_history(b), b_before)
        self.assertEqual(self.usage(unrelated)["state"], "time_active")
        self.assertEqual(self.usage(unrelated)["used"], 0)

        a_alerts = expected_alerts(a["plan"], [
            ("missing_window:0", "missing_window", "moderate"),
            *(("incident:" + key, "incident", "serious") for key in sorted(committed)),
        ])
        self.delivered(a, self.cycle(a), {}, a_alerts, self.feed(a, a_alerts))
        self.assertEqual(self.native_history(a), history)
        self.assertFalse(monitor.detail(self.root, self.admin, a["id"])["status"]["deployment_authorized"])

    @contextmanager
    def replace_one_cell(self, table, column, predicate, parameters, replacement):
        """Temporary targeted corruption in this disposable synthetic database.

        The helper only uses the explicitly enumerated test tables and
        columns below, never accepts externally provided SQL. A test
        failure still restores the original cell before fixture cleanup.
        """
        permitted = {
            "lifecycle_ingestion_grants": {"expires", "scopes", "owner", "max_uses"},
            "lifecycle_ingestion_requests": {"request_digest", "digest", "payload"},
            "lifecycle_monitor_events": {"payload", "digest"},
            "audit": {"object_id", "at", "outcome"},
        }
        self.assertIn(table, permitted)
        self.assertIn(column, permitted[table])
        self.assertIn(predicate, ("id=?", "grant_id=? AND request_id=?",
                                  "monitor=? AND kind=? AND item=?", "seq=?"))
        select = "SELECT " + column + " FROM " + table + " WHERE " + predicate
        update = "UPDATE " + table + " SET " + column + "=? WHERE " + predicate
        with access.db(self.root) as conn:
            rows = conn.execute(select, parameters).fetchall()
            self.assertEqual(len(rows), 1)
            original = rows[0][0]
            self.assertNotEqual(original, replacement)
            self.assertEqual(conn.execute(update, (replacement, *parameters)).rowcount, 1)
        try:
            yield
        finally:
            with access.db(self.root) as conn:
                self.assertEqual(conn.execute(update, (original, *parameters)).rowcount, 1)
                self.assertEqual(conn.execute(select, parameters).fetchone()[0], original)

    def rejected_poll_preserves_delivery(self, pipe, expected_state, expected_inbox):
        # A failed source integrity check must never create a new
        # empty checkpoint, deliver a disappearance or clear a pending
        # acknowledgement. The worker's durable health is independent.
        source_count = len(self.source_calls)
        sink_count = len(pipe["requests"])
        with self.assertRaises(ValueError):
            self.cycle(pipe)
        self.assertEqual(len(self.source_calls), source_count + 1)
        self.assertEqual(len(pipe["requests"]), sink_count)
        self.assertEqual(store.status(pipe["store"]), expected_state)
        self.assertEqual(relay.inbox(pipe["relay"]), expected_inbox)
        status = health.status(pipe["health"])
        self.assertTrue(status["attention_required"])
        self.assertIn("last_cycle_failed", status["issues"])

    def test_native_source_partial_corruption_does_not_create_alert_disappearance(self):
        self.initialize()
        a, b = self.pipelines["a"], self.pipelines["b"]
        writer = self.scoped_grant(a, ("report", "incident"), max_uses=4)
        other = self.scoped_grant(b, ("report", "incident"), max_uses=4)
        a_missing = expected_alerts(a["plan"], [
            ("missing_window:0", "missing_window", "moderate")])
        b_missing = expected_alerts(b["plan"], [
            ("missing_window:0", "missing_window", "moderate")])
        for pipe, expected in ((a, a_missing), (b, b_missing)):
            self.delivered(pipe, self.cycle(pipe), {}, expected, self.feed(pipe, expected))
        first = self.request_document(
            "initial-report", ("report", report(a["plan"], n=1)))
        second = self.request_document(
            "initial-report", ("report", report(b["plan"], n=0)))
        self.assertTrue(ingestion.submit(self.root, writer["bearer_token"], first))
        self.assertTrue(ingestion.submit(self.root, other["bearer_token"], second))
        a_thresholds = expected_alerts(a["plan"], [
            ("threshold:0:adverse", "threshold", "serious"),
            ("threshold:0:success", "threshold", "serious")])
        self.delivered(a, self.cycle(a), a_missing, a_thresholds, self.feed(a, a_thresholds))
        self.delivered(b, self.cycle(b), b_missing, {}, self.feed(b, {}))
        history_a = self.verify_receipt_rows(a, (writer,))
        history_b = self.verify_receipt_rows(b, (other,))
        baseline = {pipe["id"]: (store.status(pipe["store"]), relay.inbox(pipe["relay"]))
                    for pipe in (a, b)}
        event = history_a["events"][0]
        request = history_a["requests"][0]
        request_identity = (writer["grant_id"], request["request_id"])
        event_identity = (a["id"], event["kind"], event["item"])
        with access.db(self.root) as conn:
            grant_row = dict(conn.execute(
                "SELECT * FROM lifecycle_ingestion_grants WHERE id=?",
                (writer["grant_id"],)).fetchone())
            audit_row = dict(conn.execute(
                "SELECT * FROM audit WHERE seq=?", (request["audit_seq"],)).fetchone())
            raw = conn.execute(
                "SELECT payload FROM lifecycle_monitor_events WHERE monitor=? AND kind=? AND item=?",
                event_identity).fetchone()[0]
        receipt = json.loads(request["payload"])
        original_report = json.loads(raw)
        forged_scope = dict(receipt, monitor_id=b["id"])
        forged_count = copy.deepcopy(original_report)
        forged_count["report"]["metrics"][0]["numerator"] = 0
        forged_claim = dict(receipt, decision_grade=True)
        for description, table, column, predicate, parameters, replacement, global_refusal in (
            ("modified grant lifetime", "lifecycle_ingestion_grants", "expires",
             "id=?", (writer["grant_id"],), grant_row["expires"] + 1, True),
            ("modified grant scope", "lifecycle_ingestion_grants", "scopes",
             "id=?", (writer["grant_id"],), json.dumps(["check"]), True),
            ("modified grant use limit", "lifecycle_ingestion_grants", "max_uses",
             "id=?", (writer["grant_id"],), grant_row["max_uses"] + 1, True),
            ("modified request commitment", "lifecycle_ingestion_requests", "request_digest",
             "grant_id=? AND request_id=?", request_identity, pin("changed-request"), True),
            ("modified receipt commitment", "lifecycle_ingestion_requests", "digest",
             "grant_id=? AND request_id=?", request_identity, pin("changed-receipt"), True),
            ("foreign receipt scope", "lifecycle_ingestion_requests", "payload",
             "grant_id=? AND request_id=?", request_identity, json.dumps(forged_scope), True),
            ("invented receipt authority", "lifecycle_ingestion_requests", "payload",
             "grant_id=? AND request_id=?", request_identity, json.dumps(forged_claim), True),
            ("modified event commitment", "lifecycle_monitor_events", "digest",
             "monitor=? AND kind=? AND item=?", event_identity, pin("changed-event"), True),
            ("modified receipt audit identity", "audit", "object_id",
             "seq=?", (request["audit_seq"],), audit_row["object_id"] + ":altered", True),
            ("receipt at exclusive expiry", "audit", "at",
             "seq=?", (request["audit_seq"],), writer["expires"], True),
            ("modified receipt audit outcome", "audit", "outcome",
             "seq=?", (request["audit_seq"],), "failed", True),
            ("altered candidate metric", "lifecycle_monitor_events", "payload",
             "monitor=? AND kind=? AND item=?", event_identity, json.dumps(forged_count), False),
            ("future candidate event", "audit", "at",
             "seq=?", (event["audit_seq"],), event["at"] + 86400, False),
        ):
            with self.subTest(corruption=description):
                with self.replace_one_cell(table, column, predicate, parameters, replacement):
                    # Some mutations invalidate the global structural
                    # inventory. Others invalidate only the selected
                    # candidate's replay; do not infer global health
                    # merely because candidate b remains readable.
                    with self.assertRaises(ValueError):
                        ingestion.check(self.root, a["grant"]["bearer_token"])
                    self.rejected_poll_preserves_delivery(a, *baseline[a["id"]])
                    if global_refusal:
                        with self.assertRaises(ValueError):
                            ingestion.check(self.root, b["grant"]["bearer_token"])
                        self.rejected_poll_preserves_delivery(b, *baseline[b["id"]])
                    else:
                        self.assertEqual(self.feed(b, {})["alerts"], [])
                        self.assertEqual(store.status(b["store"]), baseline[b["id"]][0])
                        self.assertEqual(relay.inbox(b["relay"]), baseline[b["id"]][1])
                # Recovery means the originally committed rows are
                # restored, not silently rebuilt or auto-accepted.
                self.assertEqual(self.native_history(a), history_a)
                self.assertEqual(self.native_history(b), history_b)
                self.feed(a, a_thresholds)
                self.feed(b, {})
                for pipe in (a, b):
                    self.assertEqual(store.status(pipe["store"]), baseline[pipe["id"]][0])
                    self.assertEqual(relay.inbox(pipe["relay"]), baseline[pipe["id"]][1])

        # An authorized poll after restoring every original cell
        # reuses the actual unchanged source facts. Recovery cannot
        # manufacture a new delivery or attest clinical resolution.
        for pipe, expected in ((a, a_thresholds), (b, {})):
            prior = len(pipe["requests"])
            self.delivered(pipe, self.cycle(pipe), expected, expected, self.feed(pipe, expected))
            self.assertEqual(len(pipe["requests"]), prior)
            self.assertEqual(relay.inbox(pipe["relay"]), baseline[pipe["id"]][1])
            self.assertFalse(health.status(pipe["health"])["attention_required"])
        self.assertEqual(self.native_history(a), history_a)
        self.assertEqual(self.native_history(b), history_b)
        self.assertEqual(self.usage(writer)["used"], 1)
        self.assertEqual(self.usage(other)["used"], 1)

    def test_clock_mismatch_refuses_future_audit_event_without_clearing_outbox(self):
        self.initialize()
        a = self.pipelines["a"]
        first = expected_alerts(a["plan"], [
            ("missing_window:0", "missing_window", "moderate")])
        self.delivered(a, self.cycle(a), {}, first, self.feed(a, first))
        checkpoint = store.status(a["store"])
        delivery = relay.inbox(a["relay"])
        receipt = self.submit(a, "valid-audit-date", ("report", report(a["plan"], n=0)))
        self.assertEqual(len(receipt["event_digests"]), 1)
        # Inspect the actual stored event audit date.
        with access.db(self.root) as conn:
            audit_row = conn.execute(
                "SELECT a.at FROM lifecycle_monitor_events e "
                "JOIN audit a ON a.seq=e.audit_seq WHERE e.monitor=? AND e.digest=?",
                (a["id"], receipt["event_digests"][0])).fetchone()
        self.assertIsNotNone(audit_row)
        self.assertEqual(datetime.fromtimestamp(
            audit_row["at"], timezone.utc).date().isoformat(), self.day)

        # A future-dated audit record must not become an empty feed.
        # Failure must not acknowledge or clear the previous alerts.
        with patch.object(monitor, "_today", return_value="2020-01-07"):
            with self.assertRaises(access.AccessDenied):
                ingestion.check(self.root, a["grant"]["bearer_token"])
            with self.assertRaises(ValueError):
                self.cycle(a)
        self.assertEqual(store.status(a["store"]), checkpoint)
        self.assertEqual(relay.inbox(a["relay"]), delivery)
        self.assertIn("last_cycle_failed", health.status(a["health"])["issues"])
        # Correcting the source clock permits the genuine transition.
        self.delivered(a, self.cycle(a), first, {}, self.feed(a, {}))
        self.assertEqual(relay.inbox(a["relay"])["pending_count"], 2)

    def test_native_version_incident_cannot_be_cleared_by_delivery_review(self):
        self.initialize()
        a = self.pipelines["a"]
        first = expected_alerts(a["plan"], [("missing_window:0", "missing_window", "moderate")])
        self.delivered(a, self.cycle(a), {}, first, self.feed(a, first))
        self.submit(a, "version-change", ("incident", incident(a["plan"], changed=True)))
        changed = expected_alerts(a["plan"], [
            ("missing_window:0", "missing_window", "moderate"),
            ("version_overlap:0", "version_overlap", "critical"),
            ("version_change:fictional-incident", "version_change", "critical"),
        ])
        row = self.delivered(a, self.cycle(a), first, changed, self.feed(a, changed))
        relay.review(a["relay"], row["envelope"]["attempt_digest"], row["payload_digest"],
                     pin("external-version-review"), confirmed=True)
        monitor.record_action(self.root, self.admin, a["id"],
                              action(a["plan"], "version_change:fictional-incident",
                                     "document_external_resolution"), confirmed=True)
        self.feed(a, changed)
        with self.assertRaises(access.AccessDenied):
            self.submit(a, "unsafe-new-report", ("report", report(a["plan"], n=0)))
        self.delivered(a, self.cycle(a), changed, changed, self.feed(a, changed))
        p = monitor.export_preview(self.root, self.admin, a["id"])
        package = monitor.export(self.root, self.admin, a["id"], p["digest"], confirmed=True)
        verified = core.verify(package, p["digest"])
        self.assertTrue(verified["expected_digest_matched"])
        self.assertFalse(verified["source_records_verified"])
        self.assertTrue(package["status"]["version_reassessment_required"])
        self.assertFalse(package["status"]["deployment_authorized"])
        # No envelope can gain authority merely by recomputing its outer digest.
        altered = copy.deepcopy(package)
        altered["status"]["deployment_authorized"] = True
        from caeval import diagnostic_imaging as d
        altered["digest"] = d._digest({k: v for k, v in altered.items() if k != "digest"})
        with self.assertRaises(ValueError):
            core.verify(altered, altered["digest"])


if __name__ == "__main__":
    unittest.main()
