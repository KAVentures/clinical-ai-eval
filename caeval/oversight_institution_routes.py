"""Native authenticated browser routing for protected replay metadata.

The existing InstitutionApp performs exact HTTPS host/origin checks,
session or SSO authentication, CSRF validation for POST and security
response headers. The adapter does not parse user identities, accept
file paths, upload packages, execute models or perform expensive
native package replays. Full package operations remain local and
explicitly authenticated through the existing access service.
"""
from urllib.parse import urlencode

from . import institution_access as access
from . import oversight_audit as audit
from . import oversight_institution_store as store
from . import oversight_institution_web as view

LANDING = "/protected-replay"
COVERAGE = view.PATH
SCOPE = "/protected-replay-scope"
WITHDRAW = "/protected-replay-withdraw"


def _landing(actor):
    from .institution_web import page
    access.require(actor,"admin","operator")
    return page("Protected research replay evidence",
        "<p><a href='/'>Workspace</a> · <a href='/setup'>Saved buyer plans</a></p>"
        "<p>Use an exact saved native buyer plan. This is supplementary research "
        "metadata only, not a clinical or procurement finding.</p>"
        "<form method='get' action='/protected-replay-coverage'>"
        "<label>Saved buyer plan SHA-256 <input name='plan_id' required "
        "minlength='64' maxlength='64' pattern='[0-9a-f]{64}'></label>"
        "<button>Open research evidence</button></form>"
        "<h2>Local research custody</h2><p>The institution's approved local "
        "operator uses the protected replay CLI to attach an independently "
        "pinned full package. A distinct administrator independently replays "
        "it before acknowledging its metadata. No full package is uploaded "
        "to this browser. Current coverage and withdrawal are available here.</p>")


def read(directory, actor, path, query):
    access.require(actor,"admin","operator")
    if path == LANDING and query == {}:
        # Recheck active role even for this content-only landing.
        with access.db(directory) as conn:
            store._actor(conn, actor, "admin", "operator")
        return _landing(actor)
    if path == COVERAGE and isinstance(query,dict) and set(query) == {"plan_id"}:
        return view.render(directory,actor,audit._digest(query["plan_id"]),actions=True)
    raise access.AccessDenied("exact protected replay read route required")


def write(directory, actor, path, form):
    """Return a response type and body, after native router CSRF validation.

    Only preparation of a scope receipt and terminal supplementary
    metadata withdrawal are supported. Scope preparation is not a
    clinical state change; withdrawal changes only this research
    association. Do not mount this helper independently of native auth.
    """
    access.require(actor,"admin","operator")
    if path == SCOPE:
        audit._fields(form, ("plan_id","target_identity_sha256","confirm"),
                      "unexpected protected scope fields")
        audit._require(form["confirm"] == "yes", "explicit research scope confirmation required")
        receipt = store.scope(directory,actor,audit._digest(form["plan_id"]),
                              audit._digest(form["target_identity_sha256"]))
        return "scope",audit._canonical(receipt)
    if path == WITHDRAW:
        access.require(actor,"admin")
        audit._fields(form, ("plan_id","association","expected_head","reason","basis_sha256","confirm"),
                      "unexpected protected withdrawal fields")
        audit._require(form["confirm"] == "yes", "explicit withdrawal confirmation required")
        plan = audit._digest(form["plan_id"])
        store.withdraw(directory,actor,audit._digest(form["association"]),
                       audit._digest(form["expected_head"]),form["reason"],
                       audit._digest(form["basis_sha256"]),confirmed=True,expected_plan=plan)
        return "redirect", COVERAGE+"?"+urlencode({"plan_id":plan})
    if path in ("/protected-replay-publish","/protected-replay-retract"):
        from . import oversight_committee_release as release
        access.require(actor,"admin")
        fields=("plan_id","basis_sha256","confirm")
        audit._fields(form,fields+(("association","expected_head") if path.endswith("publish") else ("release",)),
                      "unexpected committee sharing fields")
        audit._require(form["confirm"]=="yes","explicit committee sharing confirmation required")
        plan=audit._digest(form["plan_id"])
        if path.endswith("publish"):
            release.publish(directory,actor,plan,form["association"],form["expected_head"],form["basis_sha256"],confirmed=True)
        else:
            release.retract(directory,actor,plan,form["release"],form["basis_sha256"],confirmed=True)
        return "redirect", COVERAGE+"?"+urlencode({"plan_id":plan})
    raise access.AccessDenied("unsupported protected replay mutation")
