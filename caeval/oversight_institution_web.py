"""Read-only native institutional view adapter for protected replay metadata.

Used only after the canonical InstitutionApp has authenticated the
request and applied its host, origin, SSO, session and response-header
controls. No standalone web server, new login, upload endpoint, browser
actor parsing or write route is supplied here. The canonical router mounts the read-only view and separately
handles bounded metadata-only actions using native CSRF checks. The native store checks current account/owner roles again.
"""
from . import institution_access as access
from . import oversight_institution_store as store

PATH = "/protected-replay-coverage"
STATUS = {
    "awaiting_independent_acknowledgement": "Awaiting independent acknowledgement",
    "acknowledged_metadata_only": "Acknowledged supplementary metadata",
    "native_scope_stale": "Historical association — native scope is stale",
    "withdrawn": "Withdrawn association",
    "metadata_unavailable": "Metadata unavailable — investigate",
}
COMPUTATION = {
    "recomputed": "Recomputed; inspect native results separately",
    "inputs_pending": "Inputs pending",
    "dependency_not_recomputed": "Dependency incomplete",
    "input_or_computation_rejected": "Input or computation rejected",
    "result_size_limit": "Result exceeds bounded package budget",
}


def render(directory, actor, plan_id, *, actions=False):
    """Render only authorized metadata; never expose native input/results."""
    from .institution_web import page, esc, _hidden

    view = store.overview(directory, actor, plan_id)["payload"]
    publications={}
    if actions and actor["role"]=="admin":
        from . import oversight_committee_release
        publications=oversight_committee_release.admin_status(directory,actor,plan_id)
    body = [
        "<p><a href='/'>Workspace</a></p>",
        "<p>Supplementary research metadata only. No clinical approval, "
        "canonical suite execution, procurement decision or deployment "
        "authorization is established. The restricted research package "
        "is not replayed during this view.</p>",
        "<h2>Exact saved buyer plan</h2><p><code>" + esc(view["buyer_plan_id"]) + "</code></p>",
        "<p>Native scope: " + ("current" if view["native_plan_current"] else "stale; historical only") + "</p>",
        "<h2>Canonical selection and related research</h2>",
        "<table><thead><tr><th>Native suite</th><th>Canonical selection</th>"
        "<th>Related acknowledged research jobs</th></tr></thead><tbody>",
    ]
    for row in view["native_suites"]:
        body.append("<tr><td>" + esc(row["suite"]) + "</td><td>" +
                    esc(row["canonical_selection_status"]) + "</td><td>" +
                    esc(len(row["supplementary_research_jobs"])) + "</td></tr>")
    body.append("</tbody></table>")
    if actions:
        body.append("<h2>Prepare a research scope receipt</h2>")
        if view["native_plan_current"]:
            body.append("<p>Supply the independently governed target identity digest. "
                        "Use the resulting scope receipt when freezing each replay job. "
                        "Full package replay and attachment take place in the approved local CLI.</p>"
                        "<form method='post' action='/protected-replay-scope'>" +
                        _hidden("csrf",actor["csrf"]) + _hidden("plan_id",view["buyer_plan_id"]) +
                        "<label>Target identity SHA-256 <input name='target_identity_sha256' "
                        "required minlength='64' maxlength='64' pattern='[0-9a-f]{64}'></label>"
                        "<label><input type='checkbox' name='confirm' value='yes' required> "
                        "Confirm this exact scope and identity commitment for research.</label>"
                        "<button>Download scope receipt</button></form>")
        else:
            body.append("<p>A stale native scope cannot prepare new receipts.</p>")
    body.append("<h2>Restricted research associations</h2>")
    if not view["associations"]:
        body.append("<p>No visible associations. This is not evidence that the evaluation is complete.</p>")
    for row in view["associations"]:
        body.extend([
            "<section><h3>" + esc(STATUS.get(row["association_status"], "Unavailable")) + "</h3>",
            "<p>Association digest: <code>" + esc(row["association_sha256"]) + "</code></p>",
        ])
        if row["handoff"] is None:
            body.append("<p>Stored metadata failed verification. No related evidence inferred.</p></section>")
            continue
        p = row["handoff"]["payload"]
        if "native_study_replay_provenance" in p:
            body.append("<p>Exact native physician study-to-replay provenance recorded. "
                        "Original reports reproduced during attachment; linked provenance must "
                        "be independently replayed for acknowledgement and reverification. "
                        "Preregistration timing, clinical equivalence and source authenticity "
                        "are not established.</p>")
        elif "signed_federation_replay_provenance" in p:
            body.append("<p>Signed terminal multisite shadow replay recorded. Original site signatures and "
                        "terminal coordinator history reproduced during attachment. Local source authenticity, "
                        "clinical scope equivalence and key ownership are not established. "
                        "The native lock registration and association order were checked, not external preregistration time.</p>")
            for evidence in p["signed_federation_replay_provenance"]["payload"]["federations"]:
                body.append("<p>"+esc(evidence["source_mode"])+" · "+esc(evidence["received_sites"])+
                            " of "+esc(evidence["planned_sites"])+" site receipts received. Site counts only.</p>")
                body.append("<ul>"+"".join("<li>"+esc(k)+": "+esc(v)+"</li>" for k,v in
                            sorted(evidence["site_state_counts"].items()))+"</ul>")
            for custody in row.get("federation_custody_reviews",[]):
                status=custody["state"]
                body.append("<p>Independent custody review: "+esc(status.replace("_"," "))+
                            ". Not a clinical safety finding.</p>")
                if custody.get("active_hold_count",0):
                    body.append("<p><strong>Active post-review evidence hold: "+
                        esc(custody["active_hold_count"])+" unresolved integrity concern(s). "
                        "Supplementary sharing is suppressed; no live clinical action taken.</strong></p>")
                    body.append("<ul>"+"".join("<li>"+esc(k.replace("_"," "))+": "+esc(v)+"</li>"
                        for k,v in sorted(custody["active_hold_reason_counts"].items()))+"</ul>")
                if custody.get("historical_hold_count",0):
                    body.append("<p>Historical integrity concerns: "+esc(custody["historical_hold_count"])+
                                ". Hold history head: <code>"+esc(custody["hold_head_sha256"])+"</code></p>")
                if custody["summary"] is not None:
                    c=custody["summary"]["payload"]
                    body.append("<ul>"+"".join("<li>"+esc(k.replace("_"," "))+": "+esc(v)+"</li>"
                        for k,v in sorted(c["site_review_state_counts"].items()))+"</ul>")
                    if c["requires_governance_review"]:
                        body.append("<p><strong>Unresolved custody review: current committee sharing "
                                    "is suppressed pending a governance decision. No live clinical action taken.</strong></p>")
        else:
            body.append("<p>Standalone research replay; native physician study provenance not established.</p>")
        body.extend([
            "<p>Package digest: <code>" + esc(p["package_sha256"]) + "</code></p>",
            "<p>Event head: <code>" + esc(row["event_head_sha256"]) + "</code></p>",
            "<table><thead><tr><th>Job</th><th>Method</th><th>Computation state</th>"
            "<th>Related suites</th></tr></thead><tbody>",
        ])
        for job in p["job_associations"]:
            body.append("<tr><td>" + esc(job["job_id"]) + "</td><td>" +
                        esc(job["method_id"]) + "</td><td>" +
                        esc(COMPUTATION.get(job["computation_status"], "Unavailable")) +
                        "</td><td>" + esc(", ".join(job["related_suites"]) or "None declared") +
                        "</td></tr>")
        body.append("</tbody></table>")
        if actions and actor["role"] == "admin" and row["recorded_association_status"] != "withdrawn":
            options = "".join("<option value='" + esc(reason) + "'>" +
                              esc(reason.replace("_"," ")) + "</option>"
                              for reason in sorted(store.REASONS - {"scope_association_reviewed"}))
            body.append("<form method='post' action='/protected-replay-withdraw'>" +
                        _hidden("csrf",actor["csrf"]) + _hidden("plan_id",view["buyer_plan_id"]) +
                        _hidden("association",row["association_sha256"]) +
                        _hidden("expected_head",row["event_head_sha256"]) +
                        "<label>Withdrawal reason <select name='reason' required>" + options +
                        "</select></label><label>External withdrawal basis SHA-256 "
                        "<input name='basis_sha256' required minlength='64' maxlength='64' "
                        "pattern='[0-9a-f]{64}'></label>"
                        "<label><input type='checkbox' name='confirm' value='yes' required> "
                        "Record terminal supplementary metadata withdrawal. "
                        "This does not change patient care or deployment state.</label>"
                        "<button>Withdraw association</button></form>")
        if actions and actor["role"]=="admin":
            prior=publications.get(row["association_sha256"])
            from . import oversight_native_custody_holds as holds
            unresolved=holds.blocks_sharing(row.get("federation_custody_reviews",[]))
            if prior is None and row["association_status"]=="acknowledged_metadata_only" and not unresolved:
                body.append("<form method=\'post\' action=\'/protected-replay-publish\'>"+
                    _hidden("csrf",actor["csrf"])+_hidden("plan_id",plan_id)+
                    _hidden("association",row["association_sha256"])+_hidden("expected_head",row["event_head_sha256"])+
                    "<label>Sharing basis SHA-256 <input name=\'basis_sha256\' required pattern=\'[0-9a-f]{64}\'></label>"+
                    "<label><input type=\'checkbox\' name=\'confirm\' value=\'yes\' required> Release redacted computation counts to committee members; frozen snapshots may retain them.</label>"+
                    "<button>Release committee metadata</button></form>")
            elif prior is not None and not prior["retracted"]:
                body.append("<form method=\'post\' action=\'/protected-replay-retract\'>"+
                    _hidden("csrf",actor["csrf"])+_hidden("plan_id",plan_id)+_hidden("release",prior["release_sha256"])+
                    "<label>Retraction basis SHA-256 <input name=\'basis_sha256\' required pattern=\'[0-9a-f]{64}\'></label>"+
                    "<label><input type=\'checkbox\' name=\'confirm\' value=\'yes\' required> Retract future sharing; historical snapshots remain.</label>"+
                    "<button>Retract committee metadata</button></form>")
        body.append("</section>")
    return page("Protected research replay coverage", "".join(body))


def dispatch(directory, actor, method, path, query):
    """Return canonical page bytes for exactly the mounted read-only route.

    The caller invokes this after authentication and parses query using
    the existing native _query helper. It MUST NOT expose this adapter
    directly to a network client or synthesize an actor from request data.
    """
    if path != PATH:
        return None
    if method != "GET" or not isinstance(query, dict) or set(query) != {"plan_id"}:
        raise access.AccessDenied("exact read-only protected replay query required")
    return render(directory, actor, query["plan_id"])
