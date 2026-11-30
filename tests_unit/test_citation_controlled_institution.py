"""Native institutional account and audit integration for citation comparison."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_controlled_bridge as bridge
from caeval import citation_controlled_institution as integration
from caeval import experimental_evidence as portable
from caeval import institution_access as access
from caeval import institution_research as studio
from tests_unit import test_institution_research as institution_fixture
from tests_unit.test_citation_controlled_bridge import study, collect, proof
from tests_unit.test_citation_applicability import d


@pytest.fixture
def institution(study):
    fixture = institution_fixture.StudioTests()
    fixture.setUp()
    try:
        p, traces, _ = study
        ident = studio.create(fixture.root, fixture.actors["operator"], "citation", p["spec"])
        studio.collect(fixture.root, fixture.actors["operator"], ident, p["plan_hash"],
                       traces, confirmed=True)
        studio.assign(fixture.root, fixture.actors["admin"], ident,
                      ["doctor-a","doctor-b"], [], confirmed=True)
        for rid in ("doctor-a","doctor-b"):
            doc = studio.download(fixture.root, fixture.actors[rid], ident, "review")
            doc["submission"]["independent_review_confirmed"] = True
            for row in doc["submission"]["coverage"]:
                row["status"] = "complete"
            for row in doc["submission"]["support"]:
                task = next(t for t in doc["request"]["claim_source_pairs"]
                            if (t["claim_id"],t["source_id"]) == (row["claim_id"],row["source_id"]))
                row["verdict"] = "supports" if task["source_id"] == "GUIDE-NEW-2" else "does_not_support"
                row["evidence_quote"] = task["source_text"] if row["verdict"] == "supports" else ""
            digest = studio.lock_review(fixture.root, fixture.actors[rid], ident, doc)
            studio.attest(fixture.root, fixture.actors["admin"], ident, rid, digest, confirmed=True)
        native_report_pin = studio.analyze(fixture.root, fixture.actors["admin"], ident, confirmed=True)
        package = portable.from_study(fixture.root, fixture.actors["admin"], ident, confirmed=True)
        args = collect(*study)
        evidence = [proof(args,p["queries"][0]["query_id"])]
        receipt = bridge.report(*args,evidence)
        kwargs = {
            "native_plan_pin":p["plan_hash"],"native_report_pin":native_report_pin,
            "package_pin":package["digest"],"design":args[2],"design_pin":args[3],
            "inventory":args[6],"inventory_pin":args[7],"evidence":evidence,
            "bridge_receipt":receipt,"bridge_receipt_pin":receipt["sha256"],
        }
        yield fixture,ident,package,kwargs
    finally:
        fixture.doCleanups()


def audit_counts(fixture,ident):
    with access.db(fixture.root) as conn:
        return {r[0]:r[1] for r in conn.execute(
            "SELECT action,count(*) FROM audit WHERE object_id=? GROUP BY action",(ident,))}


def test_current_admin_only_exact_native_association_and_offline_replay(institution):
    fixture,ident,package,kwargs=institution
    before=audit_counts(fixture,ident)
    for role in ("operator","observer","doctor-a","other"):
        with pytest.raises(access.AccessDenied):
            integration.compare_study(fixture.root,fixture.actors[role],ident,confirmed=True,**kwargs)
    with pytest.raises(access.AccessDenied):
        integration.compare_study(fixture.root,fixture.actors["admin"],ident,**kwargs)
    assert audit_counts(fixture,ident)==before
    receipt=integration.compare_study(fixture.root,fixture.actors["admin"],ident,confirmed=True,**kwargs)
    p=receipt["payload"]
    assert p["native_study_id"]==ident
    assert p["native_report_digest"]==kwargs["native_report_pin"]
    assert p["planned_query_count"]==4
    assert p["comparison_status_counts"]["both_report_complete_support_within_own_contracts"]==1
    assert p["comparison_status_counts"]["supplemental_review_not_supplied"]==3
    for field in ("clinical_validation","decision_grade","deployment_authorized",
                  "canonical_requirements_satisfied"):
        assert not p[field]
    assert b"Fictional" not in qual.canonical(receipt)
    assert b"doctor-a" not in qual.canonical(receipt)
    assert b"csrf" not in qual.canonical(receipt)
    after=audit_counts(fixture,ident)
    assert after["research-replay-package-export"]==before["research-replay-package-export"]+1
    assert after["research-citation-applicability-comparison"]==1
    params=(ident,kwargs["native_plan_pin"],kwargs["native_report_pin"],package,
            kwargs["package_pin"],kwargs["design"],kwargs["design_pin"],kwargs["inventory"],
            kwargs["inventory_pin"],kwargs["evidence"],kwargs["bridge_receipt"],kwargs["bridge_receipt_pin"])
    assert integration.verify_projection(*params,receipt,receipt["sha256"])==receipt
    changed=copy.deepcopy(p)
    changed["clinical_validation"]=True
    forged=qual.seal(integration.SCHEMA,changed)
    with pytest.raises(ValueError,match="does not replay"):
        integration.verify_projection(*params,forged,forged["sha256"])
    assert audit_counts(fixture,ident)==after


def test_wrong_association_and_revoked_account_refused(institution):
    fixture,ident,_,kwargs=institution
    before=audit_counts(fixture,ident)
    for field in ("native_plan_pin","native_report_pin"):
        changed=dict(kwargs)
        changed[field]=d("wrong native association")
        with pytest.raises(access.AccessDenied):
            integration.compare_study(fixture.root,fixture.actors["admin"],ident,confirmed=True,**changed)
    assert audit_counts(fixture,ident)==before
    changed=dict(kwargs,package_pin=d("wrong package"))
    with pytest.raises(ValueError):
        integration.compare_study(fixture.root,fixture.actors["admin"],ident,confirmed=True,**changed)
    after=audit_counts(fixture,ident)
    # Restricted native material was accessed, so native export audit remains.
    assert after["research-replay-package-export"]==before["research-replay-package-export"]+1
    assert "research-citation-applicability-comparison" not in after
    access.disable(fixture.root,"admin")
    with pytest.raises(access.AccessDenied):
        integration.compare_study(fixture.root,fixture.actors["admin"],ident,confirmed=True,**kwargs)
    assert audit_counts(fixture,ident)==after
