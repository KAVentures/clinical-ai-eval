"""Read-only native institutional view adapter for protected replay metadata.

Mount only after the canonical InstitutionApp has authenticated the
request and applied its host, origin, SSO, session and response-header
controls. No standalone web server, new login, upload endpoint, browser
actor parsing or write route is supplied here. The integration owner
must mount the explicit GET route in the canonical router after branch
consolidation. The native store checks current account/owner roles again.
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


def render(directory, actor, plan_id):
    """Render only authorized metadata; never expose native input/results."""
    from .institution_web import page, esc

    view = store.overview(directory, actor, plan_id)["payload"]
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
    body.append("</tbody></table><h2>Restricted research associations</h2>")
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
        body.append("</tbody></table></section>")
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
