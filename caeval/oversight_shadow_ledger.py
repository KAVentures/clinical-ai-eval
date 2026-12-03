"""Append-only prospective shadow evidence replay.

This is a bounded pure research state machine, not a live ingestion API,
clinical source vault, authenticated store or a durable transactional
service. Persist each validated event with an independent head pin under
institutional custody. Actor IDs and recorded times are attestations only.
No actual prediction, clinician action, or patient follow-up is performed.
"""
from collections import Counter, defaultdict

from . import oversight_audit as audit
from . import oversight_change_identity as identity
from . import oversight_shadow_protocol as protocol

EVENT_SCHEMA = "protected-shadow-event/1"
CHECKPOINT_SCHEMA = "protected-shadow-checkpoint/1"
GENESIS = "0" * 64
MAX_EVENTS = 120000
MAX_RECONCILIATIONS = 20
KINDS = frozenset(("exposure", "prediction", "outcome_source",
                   "primary", "adjudication", "feed_reconciliation",
                   "noninterference_concern", "identity_concern"))
LABELS = frozenset(("event", "non_event", "indeterminate"))
PREDICTION_STATES = frozenset(("available", "failed", "withheld"))
SCREEN_CATEGORIES = frozenset(("flag", "clear", "abstain"))
LINKAGE = frozenset(("verified_by_custodian", "ambiguous", "unlinked"))
SOURCE_STATES = frozenset(("complete_horizon", "event_observed", "partial",
                           "unavailable"))
FEED_STATES = frozenset(("complete_attested", "partial", "unavailable"))
CONCERN_KINDS = frozenset(("possible_influence", "confirmed_influence",
                           "blinding_uncertain", "unexpected_output_delivery"))
IDENTITY_KINDS = frozenset(("observed_version_mismatch", "observed_scope_mismatch",
                            "unverifiable_runtime_identity"))


def _enum(value, allowed, message):
    audit._require(isinstance(value, str) and value in allowed, message)
    return value


def _optional_digest(value):
    return None if value is None else audit._digest(value)


def _event(index, parent, expected_protocol, raw):
    audit._fields(raw, ("kind", "site_id", "actor_id", "recorded_at", "data"),
                  "invalid shadow event")
    kind = _enum(raw["kind"], KINDS, "unknown shadow event kind")
    identity.timestamp(raw["recorded_at"])
    audit._require(isinstance(raw["data"], dict), "invalid shadow event data")
    return audit._seal(EVENT_SCHEMA, {
        "sequence": index, "parent_sha256": parent,
        "protocol_sha256": expected_protocol,
        "kind": kind, "site_id": audit._token(raw["site_id"]),
        "actor_id": audit._token(raw["actor_id"]),
        "recorded_at": raw["recorded_at"], "data": raw["data"],
    })


class State:
    """Internal replay projection; never an authorization boundary."""

    def __init__(self, p, expected):
        self.p = p
        self.expected = expected
        self.sites = {r["site_id"]: r for r in p["sites"]}
        self.episodes = {}
        self.feeds = defaultdict(list)
        self.concerns = defaultdict(list)
        self.head = GENESIS
        self.count = 0
        self.last_at = identity.timestamp(p["start_at"])
        self.exposure_counts = Counter()
        self.patient_groups = defaultdict(set)
        self.source_keys = set()

    def _role(self, p, role):
        audit._require(p["actor_id"] == self.sites[p["site_id"]]["actors"][role],
                       "shadow actor not in required site role")

    def _episode(self, p):
        key = audit._digest(p["data"].get("episode_key"))
        audit._require(key in self.episodes, "unknown shadow exposure")
        episode = self.episodes[key]
        audit._require(episode["site_id"] == p["site_id"], "cross-site exposure access")
        return episode

    def apply(self, event):
        payload = audit._open(event, EVENT_SCHEMA,
                              event.get("sha256") if isinstance(event, dict) else None)
        keys = ("kind", "site_id", "actor_id", "recorded_at", "data")
        audit._require(isinstance(payload, dict) and all(k in payload for k in keys),
                       "invalid shadow event payload")
        rebuilt = _event(self.count + 1, self.head, self.expected,
                         {k: payload[k] for k in keys})
        audit._require(audit._canonical(rebuilt) == audit._canonical(event),
                       "shadow event chain mismatch")
        site = payload["site_id"]
        audit._require(site in self.sites, "unknown shadow site")
        at = identity.timestamp(payload["recorded_at"])
        audit._require(at >= self.last_at, "shadow event chronology reversed")
        fn = getattr(self, "_" + payload["kind"])
        fn(payload, at, event["sha256"])
        self.count += 1
        self.head = event["sha256"]
        self.last_at = at

    def _exposure(self, p, at, event_sha):
        self._role(p, "exposure_custodian")
        d = audit._fields(p["data"], ("episode_key", "patient_group_key",
                                      "exposure_source_sha256", "exposed_at",
                                      "eligibility_sha256", "observed_snapshot_sha256"),
                          "invalid exposure event")
        key = audit._digest(d["episode_key"])
        group = audit._digest(d["patient_group_key"])
        source = audit._digest(d["exposure_source_sha256"])
        audit._require(key not in self.episodes and source not in self.source_keys,
                       "duplicate shadow exposure or source")
        audit._require(len(self.episodes) < protocol.MAX_EPISODES,
                       "shadow exposure limit exceeded")
        exposed = identity.timestamp(d["exposed_at"])
        audit._require(exposed <= at, "exposure recorded before occurrence")
        window = protocol.locate(self.p, d["exposed_at"])
        snapshot = audit._digest(d["observed_snapshot_sha256"])
        site = p["site_id"]
        self.episodes[key] = {
            "episode_key": key, "patient_group_key": group, "site_id": site,
            "window": window, "exposure_source_sha256": source,
            "exposed_at": d["exposed_at"], "exposure_recorded_at": p["recorded_at"],
            "eligibility_sha256": audit._digest(d["eligibility_sha256"]),
            "observed_snapshot_sha256": snapshot, "exposure_event_sha256": event_sha,
            "prediction": None, "outcome_source": None, "outcome_source_history": [], "primary": {},
            "adjudication": None, "concerns": [],
        }
        self.source_keys.add(source)
        self.exposure_counts[(site, window)] += 1
        # Repeated episodes are retained but are not independent patients.
        # Keys must be generated by a governed common pseudonymization
        # protocol to detect repeats across sites; software cannot verify it.
        self.patient_groups[group].add(key)

    def _prediction(self, p, at, event_sha):
        self._role(p, "prediction_custodian")
        d = audit._fields(p["data"], ("episode_key", "status", "predicted_at",
                                      "output_sha256", "provenance_sha256",
                                      "observed_snapshot_sha256",
                                      "screen_category", "risk_score_bp",
                                      "not_delivered_to_care_team_attested"),
                          "invalid prediction record")
        episode = self._episode(p)
        audit._require(episode["prediction"] is None, "prediction already recorded")
        audit._require(episode["outcome_source"] is None and not episode["primary"],
                       "prediction recorded after outcome evidence")
        status = _enum(d["status"], PREDICTION_STATES, "invalid prediction status")
        predicted = identity.timestamp(d["predicted_at"])
        exposed = identity.timestamp(episode["exposed_at"])
        audit._require(exposed <= predicted <= at, "invalid prediction chronology")
        output = d["output_sha256"]
        if status == "available":
            output = audit._digest(output)
        else:
            audit._require(output is None, "failed prediction claims output")
        category, score = d["screen_category"], d["risk_score_bp"]
        if self.p["prediction_projection_mode"] == "binary_screen" and status == "available":
            _enum(category, SCREEN_CATEGORIES, "available screening projection requires category")
            if score is not None:
                audit._integer(score, 0, 10000)
        else:
            audit._require(category is None and score is None,
                           "opaque or unavailable prediction claims screening projection")
        audit._require(type(d["not_delivered_to_care_team_attested"]) is bool,
                       "explicit shadow delivery attestation required")
        episode["prediction"] = {
            **d, "output_sha256": output,
            "provenance_sha256": audit._digest(d["provenance_sha256"]),
            "observed_snapshot_sha256": audit._digest(d["observed_snapshot_sha256"]),
            "recorded_at": p["recorded_at"], "event_sha256": event_sha,
        }

    def _outcome_source(self, p, at, event_sha):
        self._role(p, "outcome_custodian")
        d = audit._fields(p["data"], ("episode_key", "status", "linkage",
                                      "source_sha256", "linkage_basis_sha256",
                                      "observed_through", "source_available_at", "prior_source_event_sha256"),
                          "invalid outcome source record")
        episode = self._episode(p)
        # Delayed acquisition may extend an incomplete source prior to
        # reference review. Keep all earlier acquisitions. Once a reader
        # sees a source, do not overwrite that evidence; a correction then
        # requires a separately governed, versioned protocol.
        prior = episode["outcome_source"]
        audit._require(d["prior_source_event_sha256"] == (prior["event_sha256"] if prior else None),
                       "outcome source revision does not bind prior source")
        audit._require(not episode["primary"] and episode["adjudication"] is None,
                       "reviewed outcome source cannot be revised")
        if prior is not None:
            audit._require(prior["status"] in ("partial", "unavailable") and
                           len(episode["outcome_source_history"]) < MAX_RECONCILIATIONS,
                           "source revision only extends incomplete acquisition")
        status = _enum(d["status"], SOURCE_STATES, "invalid outcome source status")
        linkage = _enum(d["linkage"], LINKAGE, "invalid linkage status")
        source = d["source_sha256"]
        if status == "unavailable":
            audit._require(source is None and d["observed_through"] is None,
                           "unavailable outcome claims observations")
            audit._require(linkage != "verified_by_custodian",
                           "unavailable source cannot claim verified linkage")
        else:
            source = audit._digest(source)
            observed = identity.timestamp(d["observed_through"])
            exposed = identity.timestamp(episode["exposed_at"])
            available = identity.timestamp(d["source_available_at"])
            audit._require(exposed <= observed <= available <= at,
                           "outcome observation chronology invalid")
            if status == "complete_horizon":
                audit._require(observed >= protocol.deadlines(
                    self.p, episode["exposed_at"])["outcome_due"],
                    "complete horizon source lacks full follow-up")
        available = identity.timestamp(d["source_available_at"])
        audit._require(identity.timestamp(episode["exposed_at"]) <= available <= at,
                       "invalid outcome source availability")
        if prior is not None:
            audit._require(available >= identity.timestamp(prior["source_available_at"]),
                           "source revision predates prior availability")
            if prior["observed_through"] is not None:
                audit._require(d["observed_through"] is not None and
                               identity.timestamp(d["observed_through"]) >=
                               identity.timestamp(prior["observed_through"]),
                               "source revision removes observed follow-up")
            episode["outcome_source_history"].append(prior)
        episode["outcome_source"] = {
            **d, "source_sha256": source,
            "linkage_basis_sha256": audit._digest(d["linkage_basis_sha256"]),
            "recorded_at": p["recorded_at"], "event_sha256": event_sha,
        }

    def _reference_label(self, p, at, episode):
        d = audit._fields(p["data"], ("episode_key", "outcome_source_event_sha256",
                                      "label", "reference_basis_sha256",
                                      "endpoint_event_at", "blinded_attested"),
                          "invalid shadow reference label")
        source = episode["outcome_source"]
        audit._require(source is not None and
                       audit._digest(d["outcome_source_event_sha256"]) == source["event_sha256"],
                       "reference not bound to exact outcome source")
        audit._require(source["status"] != "unavailable",
                       "unavailable source cannot be reviewed")
        audit._require(source["linkage"] == "verified_by_custodian",
                       "ambiguous or unlinked outcome cannot be adjudicated")
        label = _enum(d["label"], LABELS, "invalid reference label")
        event_at = d["endpoint_event_at"]
        if label == "event":
            event = identity.timestamp(event_at)
            exposed = identity.timestamp(episode["exposed_at"])
            due = protocol.deadlines(self.p, episode["exposed_at"])["outcome_due"]
            observed = identity.timestamp(source["observed_through"])
            audit._require(exposed <= event <= due and event <= observed,
                           "reference event outside locked outcome horizon")
        else:
            audit._require(event_at is None, "non-event or indeterminate claims event time")
        if label == "non_event":
            audit._require(source["status"] == "complete_horizon",
                           "non-event requires complete horizon")
        audit._require(type(d["blinded_attested"]) is bool, "explicit blinding attestation required")
        return {
            **d, "reference_basis_sha256": audit._digest(d["reference_basis_sha256"]),
            "actor_id": p["actor_id"], "recorded_at": p["recorded_at"],
        }

    def _primary(self, p, at, event_sha):
        site = self.sites[p["site_id"]]
        actor = p["actor_id"]
        audit._require(actor in (site["actors"]["primary_a"], site["actors"]["primary_b"]),
                       "unassigned primary reviewer")
        episode = self._episode(p)
        audit._require(actor not in episode["primary"] and episode["adjudication"] is None,
                       "primary review already recorded or adjudicated")
        row = self._reference_label(p, at, episode)
        episode["primary"][actor] = {**row, "event_sha256": event_sha}

    def _adjudication(self, p, at, event_sha):
        self._role(p, "adjudicator")
        episode = self._episode(p)
        primaries = list(episode["primary"].values())
        audit._require(len(primaries) == 2 and episode["adjudication"] is None,
                       "adjudication requires two distinct completed primaries")
        audit._require(primaries[0]["label"] != primaries[1]["label"] or
                       primaries[0]["label"] == "indeterminate",
                       "adjudication not warranted for concordant determinate labels")
        row = self._reference_label(p, at, episode)
        episode["adjudication"] = {**row, "event_sha256": event_sha}

    def _feed_reconciliation(self, p, at, event_sha):
        self._role(p, "feed_reconciler")
        d = audit._fields(p["data"], ("window_index", "state",
                                      "source_expected_exposures", "source_sha256",
                                      "prior_reconciliation_sha256",
                                      "roster_basis_sha256"),
                          "invalid feed reconciliation")
        index = audit._integer(d["window_index"], 0, self.p["windows"] - 1)
        deadlines = protocol.window_deadlines(self.p, index)
        audit._require(at >= deadlines["end"], "feed reconciled before accrual window closed")
        status = _enum(d["state"], FEED_STATES, "invalid feed status")
        expected = d["source_expected_exposures"]
        source = d["source_sha256"]
        if status == "complete_attested":
            expected = audit._integer(expected, 0, protocol.MAX_EPISODES)
            source = audit._digest(source)
        elif status == "unavailable":
            audit._require(expected is None and source is None,
                           "unavailable feed claims reconciliation evidence")
        else:
            expected = None if expected is None else audit._integer(
                expected, 0, protocol.MAX_EPISODES)
            source = audit._digest(source)
        history = self.feeds[(p["site_id"], index)]
        audit._require(len(history) < MAX_RECONCILIATIONS, "feed revision limit exceeded")
        prior = history[-1]["event_sha256"] if history else None
        audit._require(d["prior_reconciliation_sha256"] == prior,
                       "feed correction does not bind prior revision")
        history.append({
            **d, "source_expected_exposures": expected, "source_sha256": source,
            "roster_basis_sha256": audit._digest(d["roster_basis_sha256"]),
            "recorded_at": p["recorded_at"], "event_sha256": event_sha,
        })

    def _concern(self, p, event_sha, allowed):
        # Custodians and reference reviewers may flag concerns; never
        # allow silent withdrawal or automatic dismissal of a concern.
        site = self.sites[p["site_id"]]
        audit._require(p["actor_id"] in site["actors"].values(), "unassigned concern reporter")
        d = audit._fields(p["data"], ("episode_key", "window_index", "category",
                                      "basis_sha256"), "invalid shadow concern")
        key = d["episode_key"]
        index = audit._integer(d["window_index"], 0, self.p["windows"] - 1)
        if key is not None:
            episode = self._episode(p)
            audit._require(episode["window"] == index, "concern window mismatch")
        category = _enum(d["category"], allowed, "unknown shadow concern")
        row = {
            "episode_key": key, "window_index": index, "category": category,
            "basis_sha256": audit._digest(d["basis_sha256"]),
            "actor_id": p["actor_id"], "recorded_at": p["recorded_at"],
            "event_sha256": event_sha,
        }
        self.concerns[(p["site_id"], index)].append(row)
        if key is not None:
            self.episodes[key]["concerns"].append(row)

    def _noninterference_concern(self, p, at, event_sha):
        self._concern(p, event_sha, CONCERN_KINDS)

    def _identity_concern(self, p, at, event_sha):
        self._concern(p, event_sha, IDENTITY_KINDS)

    def checkpoint(self):
        return audit._seal(CHECKPOINT_SCHEMA, {
            "protocol_sha256": self.expected, "event_count": self.count,
            "head_sha256": self.head, "last_recorded_at": protocol.format_time(self.last_at),
            "registered_exposures": len(self.episodes),
            "declared_patient_groups": len(self.patient_groups),
            "feed_reconciliation_events": sum(map(len, self.feeds.values())),
            "concern_events": sum(map(len, self.concerns.values())),
            "actor_authenticity_verified": False, "chronology_independently_verified": False,
            "clinical_validation": False, "decision_grade": False,
            "deployment_authorized": False,
        })


def replay(snapshot, expected_snapshot, locked, expected_protocol, events, expected_head):
    p = protocol.verify(snapshot, expected_snapshot, locked, expected_protocol)
    expected_head = audit._digest(expected_head)
    state = State(p, expected_protocol)
    for event in audit._array(events, MAX_EVENTS):
        state.apply(event)
    audit._require(state.head == expected_head, "shadow ledger head differs from independent pin")
    return state


def append(snapshot, expected_snapshot, locked, expected_protocol, events, expected_head, raw):
    """Validate a next event; the caller must persist it atomically."""
    state = replay(snapshot, expected_snapshot, locked, expected_protocol, events, expected_head)
    audit._require(state.count < MAX_EVENTS, "shadow event limit exceeded")
    event = _event(state.count + 1, expected_head, expected_protocol, raw)
    state.apply(event)
    return event


def checkpoint(snapshot, expected_snapshot, locked, expected_protocol, events, expected_head):
    return replay(snapshot, expected_snapshot, locked, expected_protocol,
                  events, expected_head).checkpoint()
