"""Real temporary SQLite custody tests, using only synthetic review artifacts."""
import concurrent.futures
import copy
import sqlite3

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_custody as custody
from tests_unit.test_citation_applicability import plan, submit, d


AT = "2026-01-03T10:00:00Z"


@pytest.fixture
def local(tmp_path):
    tmp_path.chmod(0o700)
    p = plan()
    path = tmp_path / "custody.sqlite3"
    initial = custody.create(path, p, p["sha256"])
    assert initial["payload"]["event_head_sha256"] == custody.ZERO
    return path, p


def issued(local, reviewer="s-one", head=custody.ZERO):
    path,p = local
    return custody.issue(path,p,p["sha256"],head,"owner",reviewer,AT)


def head(result):
    return result["checkpoint"]["payload"]["event_head_sha256"]


def register(local, reviewer, prior):
    path,p = local
    envelope = submit(p, reviewer)
    result = custody.register(path,p,p["sha256"],prior,reviewer,AT,envelope)
    return result, envelope


def get(local, expected):
    path,p = local
    return custody.export(path,p,p["sha256"],expected)


def test_lifecycle_and_restore(local,tmp_path):
    path,p = local
    prior = custody.ZERO
    reviews = []
    for reviewer in ("c-one","c-two","s-one","s-two"):
        issue = issued(local,reviewer,prior)
        registration,envelope = register(local,reviewer,head(issue))
        prior = head(registration)
        reviews.append(envelope)
    final = custody.finalize(path,p,p["sha256"],prior,"owner",AT,reviews)
    prior = head(final)
    report = final["report"]
    assert report["payload"]["complete_declared_coverage_and_reviewed_support"]
    package = get(local,prior)
    assert package["checkpoint"]["payload"]["event_count"] == 9
    assert package["checkpoint"]["payload"]["current_final_report_sha256"] == report["sha256"]
    assert custody.verify_final(p,p["sha256"],package["events"],prior,reviews,report,
                                report["sha256"]) == package["checkpoint"]
    restored = tmp_path/"restored.sqlite3"
    assert custody.restore(restored,p,p["sha256"],package["events"],prior) == package["checkpoint"]
    assert custody.export(restored,p,p["sha256"],prior) == package
    assert b"Synthetic action" not in path.read_bytes()
    assert b"Synthetic evidence" not in path.read_bytes()
    with pytest.raises(FileExistsError):
        custody.restore(restored,p,p["sha256"],package["events"],prior)


def test_withdrawal_and_incomplete_finalization(local):
    path,p = local
    issue = issued(local)
    registration,envelope = register(local,"s-one",head(issue))
    withdrawal = custody.withdraw(path,p,p["sha256"],head(registration),"s-one","s-one",
                                  AT,"reviewer_withdrawal",d("reason"))
    prior = head(withdrawal)
    with pytest.raises(ValueError):
        custody.finalize(path,p,p["sha256"],prior,"owner",AT,[envelope])
    final = custody.finalize(path,p,p["sha256"],prior,"owner",AT,[])
    report = final["report"]
    assert not report["payload"]["all_mapped_claims_reviewed_support"]
    assert len(report["payload"]["missing_reviewers"]) == 4
    assert final["checkpoint"]["payload"]["withdrawn_count"] == 1
    assert final["checkpoint"]["payload"]["active_submission_count"] == 0
    assert final["checkpoint"]["payload"]["registered_count"] == 1


def test_invalidate_preserves_historical_receipt(local):
    path,p = local
    final = custody.finalize(path,p,p["sha256"],custody.ZERO,"owner",AT,[])
    report = final["report"]
    invalid = custody.invalidate(path,p,p["sha256"],head(final),"owner",AT,
                                 "source_changed",d("new source"))
    package = get(local,head(invalid))
    state = package["checkpoint"]["payload"]
    assert state["current_final_report_sha256"] is None
    assert state["historical_final_report_sha256"] == report["sha256"]
    assert state["invalidated"]
    assert custody.verify_final(p,p["sha256"],package["events"],head(invalid),[],report,
                                report["sha256"]) == package["checkpoint"]
    with pytest.raises(ValueError):
        issued(local,"c-one",head(invalid))


def test_stale_head_cannot_append(local):
    first = issued(local)
    with pytest.raises(ValueError,match="retained head"):
        issued(local,"s-two")
    assert len(get(local,head(first))["events"]) == 1


def test_concurrent_append_only_one_winner(local):
    def attempt(reviewer):
        try:
            return issued(local,reviewer)
        except ValueError:
            return None
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt,("s-one","s-two")))
    winners = [r for r in results if r is not None]
    assert len(winners) == 1
    assert len(get(local,head(winners[0]))["events"]) == 1


def test_finalization_cannot_omit_registered_submission(local):
    path,p = local
    first = issued(local)
    registration,envelope = register(local,"s-one",head(first))
    prior = head(registration)
    with pytest.raises(ValueError,match="registered roster"):
        custody.finalize(path,p,p["sha256"],prior,"owner",AT,[])
    assert get(local,prior)["checkpoint"]["payload"]["event_count"] == 2


def test_wrong_actor_wrong_packet_and_duplicate_rejected(local):
    path,p = local
    envelope = submit(p,"s-one")
    with pytest.raises(ValueError):
        custody.register(path,p,p["sha256"],custody.ZERO,"s-one",AT,envelope)
    with pytest.raises(ValueError):
        custody.issue(path,p,p["sha256"],custody.ZERO,"s-one","s-two",AT)
    issue = issued(local)
    prior = head(issue)
    with pytest.raises(ValueError):
        custody.register(path,p,p["sha256"],prior,"s-two",AT,envelope)
    with pytest.raises(ValueError):
        issued(local,"s-one",prior)
    registration,_ = register(local,"s-one",prior)
    with pytest.raises(ValueError):
        register(local,"s-one",head(registration))


@pytest.mark.parametrize("at",["2026-01-02T10:00:00Z","2026-02-30T10:00:00Z",
                              "2026-01-03T10:00:00+00:00","2026-01-03"])
def test_chronology_validation(local,at):
    path,p = local
    first = issued(local)
    with pytest.raises(ValueError):
        custody.issue(path,p,p["sha256"],head(first),"owner","s-two",at)
    assert len(get(local,head(first))["events"]) == 1


def test_finalized_state_refuses_late_review(local):
    path,p = local
    first = issued(local)
    final = custody.finalize(path,p,p["sha256"],head(first),"owner",AT,[])
    with pytest.raises(ValueError):
        register(local,"s-one",head(final))


def test_wrong_plan_pin_and_untrusted_restore(local,tmp_path):
    path,p = local
    first = issued(local)
    package = get(local,head(first))
    with pytest.raises(ValueError):
        custody.export(path,p,"f"*64,head(first))
    target = tmp_path/"bad.sqlite3"
    with pytest.raises(ValueError):
        custody.restore(target,p,p["sha256"],package["events"],custody.ZERO)
    assert not target.exists()


def test_resealed_packet_mutation_detected_even_with_new_pin(local):
    _,p = local
    first = issued(local)
    event = copy.deepcopy(first["event"]["payload"])
    event["data"]["packet_sha256"] = d("forged")
    forged = qual.seal(custody.EVENT,event)
    with pytest.raises(ValueError,match="packet does not replay"):
        custody.replay(p,p["sha256"],[forged],forged["sha256"])


@pytest.mark.parametrize("mutate",[
    "DELETE FROM events",
    "UPDATE events SET digest='fake'",
    "UPDATE events SET body=x'7B7D'",
    "UPDATE meta SET schema='fake'",
    "UPDATE events SET seq=4",
])
def test_sqlite_tamper_refused(local,mutate):
    path,_ = local
    first = issued(local)
    with sqlite3.connect(path) as conn:
        conn.execute(mutate)
    with pytest.raises((ValueError,KeyError)):
        get(local,head(first))


def test_final_report_requires_actual_external_artifacts(local):
    path,p = local
    first = issued(local)
    registration,envelope = register(local,"s-one",head(first))
    final = custody.finalize(path,p,p["sha256"],head(registration),"owner",AT,[envelope])
    package = get(local,head(final))
    report = final["report"]
    with pytest.raises(ValueError):
        custody.verify_final(p,p["sha256"],package["events"],head(final),[],report,report["sha256"])
    wrong = qual.report(p,p["sha256"],[])
    with pytest.raises(ValueError):
        custody.verify_final(p,p["sha256"],package["events"],head(final),[envelope],wrong,wrong["sha256"])
