"""Role-scoped procurement and frozen committee evidence views."""
from __future__ import annotations

from . import institution_committee as committee


def _inventory(data):
    from .institution_web import esc
    if data is None:
        return "<section><h2>Lifecycle inventory</h2><p>Not recorded in this historical snapshot.</p></section>"
    body="<section><h2>Evaluation and implementation inventory</h2><p>"+esc(data["interpretation"])+"</p>"
    for row in data["assessments"]:
        body+="<h3>"+esc(row["id"])+"</h3><p>"+esc(row["kind"])+" · "+esc(row["status"])+" · Candidate "+esc(row["vendor_id"] or "unavailable")+" · Version "+esc(row["target_version"] or "unavailable")+" · "+esc(row["mode"])+"</p>"
        for p in row["packages"]:
            body+="<p>"+esc(p["family_id"])+" · claim "+esc(p["claim"])+" · manifest "+esc(p["manifest_hash"])+"</p>"
        for gap in row["required_but_not_run"]:
            body+="<p>Required but not run: "+esc(gap["suite"])+"</p>"
    for row in data["reviews"]:
        body+="<h3>"+esc(row["kind"])+"</h3><p>"+esc(row["id"])+" · "+esc(row.get("job") or row.get("pack_content_hash") or "source unavailable")+" · "+esc(row["state"])+"</p>"
        if "assigned" in row:
            body+="<p>Attested "+str(row["attested"])+"/"+str(row["assigned"])+" · Submitted "+str(row["submitted"])+"/"+str(row["assigned"])+"</p>"
    for pilot in data["pilots"]:
        body+="<h3>Pilot "+esc(pilot["id"])+"</h3><p>"+esc(pilot["vendor_id"])+" · "+esc(pilot["product_version"])+" · "+esc(pilot["state"])+" · Open blocking items: "+str(pilot["blocking_open"])+"</p>"
        for item in pilot["open_items"]:
            body+="<p>"+esc(item["kind"])+" · "+esc(item["severity"])+" · Due "+esc(item["due"])+"</p>"
        for item in pilot["evidence"]:
            body+="<p>Linked "+esc(item["purpose"])+" "+esc(item["job_id"])+" · "+esc(item["integrity"])+"</p>"
    for s in data["schedules"]:
        body+="<h3>Regression schedule "+esc(s["id"])+"</h3><p>Pilot "+esc(s["pilot_id"])+" · "+("enabled" if s["enabled"] else "disabled")+"</p>"
        for occ in s["occurrences"]:
            body+="<p>"+esc(occ["id"])+" · "+esc(occ["state"])+" · Missed intervals "+str(occ["skipped_intervals"])+"</p>"
            for family,metrics in occ.get("metric_states",{}).items():
                body+="<p>"+esc(family)+": "+esc(", ".join(k+"="+v for k,v in metrics.items()))+"</p>"
    for programme in data.get("experimental_research_programmes",[]):
        body+="<h3>Experimental research programme "+esc(programme["id"])+"</h3><p>"+esc(programme["state"])+" · Candidate "+esc(programme.get("vendor_id","unavailable"))+" · Version "+esc(programme.get("target_version","unavailable"))+"</p>"
        body+="<p>Experimental inventory only. No canonical requirement is satisfied.</p>"
        if "program_digest" in programme:
            body+="<p>Frozen programme "+esc(programme["program_digest"])+"</p>"
            body+="<p>Unplanned related modules: "+esc(", ".join(programme["unplanned_related_modules"]) or "None")+"</p>"
            for module in programme["modules"]:
                body+="<p>"+esc(module["kind"])+" · "+esc(module["state"])+" · report "+esc(module["report_digest"] or "unavailable")+"</p>"
            for row in programme["coverage"]:
                body+="<p>"+esc(row["suite"])+" · "+("Canonical runnable" if row["canonical_runnable"] else "Required but not run")+" · Experimental reports "+esc(", ".join(row["integrity_checked_reports"]) or "None")+"</p>"
    for programme in data.get("mixed_evaluation_programmes",[]):
        body+="<h3>Mixed-profile evaluation programme "+esc(programme["id"])+"</h3><p>"+esc(programme["state"])+"</p>"
        if programme["state"]!="current":
            continue
        body+="<p>Candidate "+esc(programme["vendor_id"])+" · Version "+esc(programme["target_version"])+"</p>"
        body+="<p>Unresolved original parent requirements: "+esc(programme["parent_required_but_not_run"])+"</p>"
        for lane in programme["lanes"]:
            body+="<h4>"+esc(lane["profile"])+"</h4>"
            for row in lane["coverage"]:
                body+="<p>"+esc(row["suite"])+" · "+esc(row["state"])+" · "+str(len(row["packages"]))+" canonical packages · "+str(row["related_experimental_reports"])+" related experimental reports</p>"
            if lane["unavailable_research_associations"]:
                body+="<p>Unavailable research associations: "+str(lane["unavailable_research_associations"])+"</p>"
        body+="<p>Scoped evidence inventory, not a pooled score or parent-level clinical verdict.</p>"
    for risk in data.get("buyer_risk_protocols",[]):
        body+="<h3>Buyer risk protocol "+esc(risk["id"])+"</h3><p>"+esc(risk["state"])+" · Candidate "+esc(risk.get("vendor_id","unavailable"))+" · Version "+esc(risk.get("target_version","unavailable"))+"</p>"
        if "hazard_count" in risk:
            body+="<p>Hazards: "+esc(risk["hazard_count"])+" · Critical: "+esc(risk["critical_hazards"])+" · Measurement not verified</p><p>Uncovered suites: "+esc(", ".join(risk["uncovered_suites"]) or "None")+" · Blocked suites: "+esc(", ".join(risk["blocked_suites"]) or "None")+"</p>"
    for row in data.get("synthetic_fhir_assessments",[]):
        body+="<h3>Synthetic FHIR rehearsal "+esc(row["id"])+"</h3><p>"+esc(row["state"])+" · "+esc(row.get("vendor_id","unavailable"))+" · Version "+esc(row.get("target_version","unavailable"))+"</p>"
        if "summary" in row:
            counts=row["summary"]
            body+="<p>Exact extraction: "+esc(counts["exact_match"])+" / "+esc(counts["planned"])+" · Mismatch: "+esc(counts["mismatch"])+" · Unavailable: "+esc(counts["unavailable"])+"</p>"
        body+="<p>Fixed synthetic extraction only; not FHIR conformance or clinical validity.</p>"
    for row in data.get("synthetic_hl7_assessments",[]):
        body+="<h3>Synthetic HL7 v2 rehearsal "+esc(row["id"])+"</h3><p>"+esc(row["state"])+" · "+esc(row.get("vendor_id","unavailable"))+" · Version "+esc(row.get("target_version","unavailable"))+"</p>"
        if "summary" in row:
            counts=row["summary"]
            body+="<p>Exact extraction: "+esc(counts["exact_match"])+" / "+esc(counts["planned"])+" · Mismatch: "+esc(counts["mismatch"])+" · Unavailable: "+esc(counts["unavailable"])+"</p>"
        body+="<p>Fixed synthetic extraction only; not HL7 v2 conformance or clinical validity.</p>"
    for row in data.get("synthetic_image_text_assessments",[]):
        body+="<h3>Synthetic image-text rehearsal "+esc(row["id"])+"</h3><p>"+esc(row["state"])+" · "+esc(row.get("vendor_id","unavailable"))+" · Version "+esc(row.get("target_version","unavailable"))+"</p>"
        if "summary" in row:
            counts=row["summary"]
            body+="<p>Exact extraction: "+esc(counts["exact_match"])+" / "+esc(counts["planned"])+" · Mismatch: "+esc(counts["mismatch"])+" · Unavailable: "+esc(counts["unavailable"])+"</p>"
        body+="<p>Fixed synthetic extraction only; not diagnostic imaging accuracy or clinical validity.</p>"
    for programme in data.get("unified_assessment_programmes",[]):
        p=programme["programme"]
        body+="<h3>Unified assessment programme "+esc(p["programme_id"])+"</h3><p>"+esc(programme["state"])+" · "+esc(p["digest"])+"</p>"
        body+="<p>Administrative evidence coverage only; no canonical pass or combined clinical result.</p>"
        for r in programme["requirements"]:
            source=r["locked_source"]
            body+="<p>"+esc(r["vendor_id"])+" · "+esc(r["target"]["version"])+" · "+esc(r["requirement"]["kind"])+" · "+esc(r["state"])+" · "+esc(source["evidence_digest"] if source else "No source")+"</p>"
        for gap in p["unplanned_canonical_suites"]:
            body+="<p>Unplanned canonical suite: "+esc(gap["suite"])+" · "+esc(gap["state"])+"</p>"
    for row in data.get("unified_assessment_successors",[]):
        body+="<h3>Programme version reassessment</h3><p>"+esc(row["baseline_id"])+" → "+esc(row["successor_id"])+" · "+esc(row["digest"])+"</p>"
        body+="<p>No prior evidence transferred. No performance comparison authorized.</p>"
    for row in data.get("monitor_version_handoffs",[]):
        if row["n_reported_changes"]:
            body+="<h3>Operational version handoffs "+esc(row["monitor_id"])+"</h3><p>"+esc(row["n_linked"])+" / "+esc(row["n_reported_changes"])+" linked · "+esc(row["n_current_successors"])+" current successors. Alerts remain active.</p>"
    for row in data.get("lifecycle_monitors",[]):
        body+="<h3>Lifecycle monitor "+esc(row["id"])+"</h3><p>"+esc(row["vendor_id"])+" · "+esc(row["target"]["version"])+" · "+esc(row["as_of"])+" · "+esc(row["n_missing_windows"])+" missing windows · "+esc(row["n_alerts"])+" alerts.</p>"
        body+="<p>Attention required: "+esc(row["attention_required"])+" · version reassessment required: "+esc(row["version_reassessment_required"])+" · no clinical authorization.</p>"
    for row in data.get("hospital_referral_policies",[]):
        body+="<h3>Hospital referral policy "+esc(row["id"])+"</h3><p>"+esc(row["vendor_id"])+" · "+esc(row["target"]["version"])+" · "+esc(row["state"])+" · "+esc(row["n_reviewed"])+" / "+esc(row["n_gates"])+" reviewed.</p>"
        body+="<p>Historical disposition: "+esc(row["disposition"] or "not recorded")+" · current snapshot: "+esc(row["snapshot_current"])+" · no deployment authorization.</p>"
    for row in data.get("matched_version_regressions",[]):
        body+="<h3>Matched historical version research</h3><p>"+esc(row["kind"])+" · "+esc(row["baseline"]["id"])+" · "+esc(row["baseline"]["version"])+" → "+esc(row["successor"]["version"])+" · "+esc(row["state"])+"</p>"
        body+="<p>"+esc(row["primary_endpoint"])+" · "+esc(row["comparison_digest"] or row["id"])+" · descriptive only.</p>"
    for row in data.get("rag_grounding_studies",[]):
        body+="<h3>Experimental RAG grounding study "+esc(row["id"])+"</h3><p>"+esc(row["state"])+" · "+esc(row["n_traces_locked"])+" locked candidates · "+esc(row["n_reviews_locked"])+" independent reviews.</p>"
        comparison=row.get("paired_comparison",{})
        if comparison.get("analysis_plan_digest"):
            body+="<p>Paired research protocol "+esc(comparison["state"])+" · "+esc(comparison["primary_endpoint"])+" · "+esc(comparison["analysis_plan_digest"])+"</p>"
    for row in data.get("synthetic_rag_rehearsals",[]):
        body+="<h3>Synthetic RAG context rehearsal "+esc(row["id"])+"</h3><p>"+esc(row["state"])+" · "+esc(row.get("vendor_id","unavailable"))+" · "+esc(row.get("target_version","unavailable"))+"</p>"
        body+="<p>Fixed synthetic context and heuristic native flags only; no clinical or vendor retrieval validity.</p>"
    for row in data.get("diagnostic_imaging_studies",[]):
        body+="<h3>Diagnostic imaging study "+esc(row["id"])+"</h3><p>"+esc(row["state"])+" · "+esc(row.get("n_cases","unavailable"))+" cases; experimental evidence only.</p>"
    for row in data.get("diagnostic_imaging_reference_reviews",[]):
        body+="<h3>Independent imaging reference review "+esc(row["id"])+"</h3><p>"+esc(row["state"])+" · "+esc(row.get("n_primary_locked","unavailable"))+" primary reviews locked.</p>"
    for released in data.get("protected_research_publications",[]):
        body+="<h3>Explicitly released protected research metadata</h3><p>"+esc(released["state"])+"</p>"
        projection=released["projection"]
        if projection is not None:
            body+="<p>Candidate "+esc(projection["vendor_id"])+" · Version "+esc(projection["target_version"])+" · "+esc(projection["provenance"])+"</p>"
            body+="<p>"+esc(projection["job_count"])+" computation jobs; not a patient count or safety verdict.</p>"
            body+="<ul>"+"".join("<li>"+esc(k)+": "+esc(v)+"</li>" for k,v in sorted(projection["computation_counts"].items()))+"</ul>"
        body+="<p>Supplementary metadata only. No clinical or deployment approval.</p>"
    if not any(data.get(k,[]) for k in ("protected_research_publications","lifecycle_monitors","monitor_version_handoffs","assessments","reviews","pilots","schedules","experimental_research_programmes","buyer_risk_protocols","synthetic_fhir_assessments","synthetic_hl7_assessments","synthetic_image_text_assessments","diagnostic_imaging_studies","diagnostic_imaging_reference_reviews","unified_assessment_programmes","synthetic_rag_rehearsals","rag_grounding_studies","matched_version_regressions","mixed_evaluation_programmes","unified_assessment_successors","hospital_referral_policies")):
        body+="<p>No lifecycle evidence recorded.</p>"
    return body+"</section>"


def _evidence(payload):
    from .institution_web import esc
    body="<p>Intended use: "+esc(payload["intended_use"])+"</p>"
    body+="<p>Missing intake: "+esc(", ".join(payload["missing_intake"]) or "None recorded")+"</p>"
    for v in payload["vendors"]:
        body+="<section><h2>"+esc(v["name"])+"</h2><p>Candidate ID: "+esc(v["vendor_id"])+"</p>"
        body+="<p>Missing evidence: "+esc(", ".join(v["missing_evidence_kinds"]) or "None recorded")+"</p>"
        body+="<table><tr><th>Document</th><th>Kind</th><th>Integrity</th><th>Review</th><th>Source finding</th><th>Declared freshness</th></tr>"
        for d in v["documents"]:
            body+="<tr>"+"".join("<td>"+esc(d[k])+"</td>" for k in ("title","kind","integrity","review_status"))+"<td>"+esc(d.get("source_review_status","not recorded"))+"</td><td>"+esc(d.get("document_freshness","not recorded"))+"</td></tr>"
        body+="</table><h3>Self-reported vendor disclosures (unverified)</h3>"
        for d in v["disclosures_self_reported_unverified"]:
            body+="<p>"+esc(d.get("product_version_self_reported"))+" · "+esc(d.get("integrity"))+" · "+esc(d.get("schema_status"))+"</p>"
        body+="</section>"
    comp=payload["clinical_comparison"]
    body+="<section><h2>Frozen scientific comparison</h2><p>"+esc(comp["status"])+"</p>"
    if comp.get("conditions_hash"):
        body+="<p>Conditions: "+esc(comp["conditions_hash"])+"</p>"
    for gap in comp["gaps"]:
        body+="<p>"+esc(gap)+"</p>"
    for family in comp["families"]:
        body+="<h3>"+esc(family["family_id"])+"</h3>"
        if family["status"]=="not_measured":
            body+="<p>Not measured.</p>"
            continue
        for p in family["verified_packages"]:
            body+="<p>"+esc(p["blinded_label"])+" — "+esc(p["target_name"])+" "+esc(p["target_version"])+" · manifest "+esc(p["manifest_hash"])+"</p>"
        result=family["comparison"]
        body+="<p>Comparability: "+esc(result["comparability"]["status"])+" — "+esc(result["comparability"]["note"])+"</p>"
        body+="<p>"+esc(result["claim_authority"]["reason"])+"</p>"
        for hazard in result["per_hazard"]:
            body+="<h4>"+esc(hazard["hazard_id"])+" — "+esc(hazard["description"])+"</h4>"
            crit=hazard["acceptance_criterion"]
            body+="<p>Predeclared criterion: "+esc(crit["metric"])+" "+esc(crit["operator"])+" "+esc(crit["threshold"])+"</p>"
            body+="<table><tr><th>Product</th><th>Rate</th><th>95% CI</th><th>Observed / eligible</th><th>Status</th></tr>"
            for row in hazard["products"]:
                rate="Not estimable" if row["rate"] is None else f'{row["rate"]:.1%}'
                ci="Not estimable" if not row.get("ci") else f'[{row["ci"][0]:.1%}, {row["ci"][1]:.1%}]'
                # Canonical comparator records missing cells separately. Do
                # not present n/n when eligible cells were not all observed.
                total=row.get("n_total")
                if total is None and "n_missing" in row:
                    total=row["n"]+row["n_missing"]
                coverage=str(row["n"])+"/"+(str(total) if total is not None else "unknown")
                values=(row["product_id"],rate,ci,coverage,row["status"])
                body+="<tr>"+"".join("<td>"+esc(value)+"</td>" for value in values)+"</tr>"
            body+="</table>"
        paired=result.get("matched_contrasts")
        if paired:
            body+="<h4>Matched exploratory contrasts</h4><p>"+esc(paired["status"])+" · "+esc(paired["reason"])+"</p>"
            for row in paired["contrasts"]:
                lo,hi=row["all_expected_difference_bounds"]
                p=row["p_value_holm_within_family"]
                body+="<p>"+esc(row["hazard_id"])+" · "+esc(" / ".join(row["products"]))+" · "+esc(row["status"])+" · "+str(row["n_paired"])+"/"+str(row["n_expected"])+" paired cells · "+str(row["n_case_clusters"])+" case clusters · A−B bounds "+esc(f"[{lo:.1%}, {hi:.1%}]")+" · Holm p (within family): "+esc("not estimable" if p is None else f"{p:.4g}")+"</p>"
            body+="<ul>"+"".join("<li>"+esc(x)+"</li>" for x in paired["limitations"])+"</ul>"
        if result["vendors_without_results"]:
            body+="<p>Missing vendor results: "+esc(", ".join(result["vendors_without_results"]))+"</p>"
    body+="</section><section><h2>Limitations</h2><ul>"+"".join("<li>"+esc(x)+"</li>" for x in payload["limitations"])+"</ul></section>"
    return body+_inventory(payload.get("lifecycle_inventory"))


def render(directory,actor):
    from .institution_web import esc,page,_hidden
    payload=committee.overview(directory,actor)
    body="<p><a href='/'>Workspace</a></p><p>Committee evidence, not a purchase recommendation.</p>"
    if actor["role"] in ("admin","operator"):
        body+="<form action='/committee-freeze' method='post'>"+_hidden("csrf",actor["csrf"])+"<button>Freeze current evidence snapshot</button></form>"
    body+="<h2>Saved snapshots</h2>"
    for row in committee.list_snapshots(directory,actor):
        body+="<p><a href='/committee-snapshot?id="+esc(row["id"])+"'>"+esc(row["created_at"])+" · "+esc(row["id"][:12])+"</a></p>"
    return page("Institutional procurement committee",body+_evidence(payload))


def render_snapshot(directory,actor,identifier):
    from .institution_web import esc,page,_hidden
    saved=committee.snapshot(directory,actor,identifier)
    body="<p><a href='/committee'>Current evidence</a></p><p>Snapshot "+esc(identifier)+"</p>"
    body+="<p>"+("Matches current evidence." if saved["current"] else "Historical snapshot — current evidence has changed.")+"</p>"
    body+="<p><a href='/committee-export?id="+esc(identifier)+"'>Download frozen evidence JSON</a></p>"
    from . import committee_portable as portable
    inventory=portable.choices(saved)
    body+="<section><h2>Portable committee dossier</h2><p>Independent offline verification of the frozen record. No raw clinical material is included by default. Canonical packages remain separately verified references.</p>"
    body+="<form method='post' action='/committee-portable-export'>"+_hidden("csrf",actor["csrf"])+_hidden("id",identifier)
    if actor["role"]=="admin":
        body+="<details><summary>Optional sensitive evidence attachments (administrator only)</summary><p>Only select material specifically approved for the recipient. Attached experimental evidence may include clinical inputs, reviewer identities and ratings. Select at most 16 attachments within the 8 MiB limit.</p>"
        for key,ref in sorted(inventory["documents"].items()):
            if ref["eligible"]:
                body+="<label><input type='checkbox' name='doc_"+esc(key)+"' value='yes'> Vendor document "+esc(ref["vendor_id"])+" · "+esc(ref["kind"])+" · "+esc(key)+"</label>"
        for key,ref in sorted(inventory["experimental_reports"].items()):
            if ref["eligible"]:
                body+="<label><input type='checkbox' name='report_"+esc(key)+"' value='yes'> Full research replay package "+esc(ref["vendor_id"])+" · "+esc(ref["kind"])+" · "+esc(key)+"</label>"
        body+="</details>"
    body+="<label><input type='checkbox' name='confirm' value='yes' required> I approve sharing this confidential frozen committee record and any explicitly selected evidence.</label><button>Download portable dossier</button></form><p>Communicate the dossier digest through an independently trusted channel; do not interpret verification as clinical validation.</p></section>"
    for row in saved["dispositions"]:
        body+="<section><p>"+esc(row["created_at"])+" · "+esc(row["disposition"])+"</p><p>"+esc(row["rationale"])+"</p></section>"
    if saved["current"] and actor["role"]=="admin":
        body+="<form action='/committee-disposition' method='post'>"+_hidden("csrf",actor["csrf"])+_hidden("snapshot_id",identifier)
        body+="<label>Administrative disposition<select name='kind'>"+"".join("<option>"+esc(k)+"</option>" for k in committee.DISPOSITIONS)+"</select></label>"
        body+="<label>Rationale<textarea name='rationale' required maxlength='4000'></textarea></label><button>Record disposition</button></form>"
    return page("Frozen committee evidence",body+_evidence(saved["payload"]))
