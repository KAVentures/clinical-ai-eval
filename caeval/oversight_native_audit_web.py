"""Account-bound protected audit reviewer pages in the native application.

No case source resolution, hidden model score, queue membership or
other reviewer verdict is exposed. Clinicians use the separately
approved source-delivery process for the opaque source commitments.
The native InstitutionApp authenticates and checks CSRF before dispatch.
"""
from urllib.parse import urlencode

from . import institution_access as access
from . import oversight_audit as audit
from . import oversight_native_audit as native

INDEX = "/protected-audit"
REVIEW = "/protected-audit-review"
PACKET = "/protected-audit-packet"
SUBMIT = "/protected-audit-submit"
PAGE_SIZE = 20


def _link(path, identifier):
    return path+"?"+urlencode({"study":identifier})


def _index(directory,actor):
    from .institution_web import page,esc
    body = ["<p><a href='/'>Workspace</a></p>",
            "<p>Protected probability audit research only. This workflow does not "
            "authorize clinical deployment or establish independent clinical validity.</p>"]
    if actor["role"] == "reviewer":
        result=native.reviewer_index(directory,actor)["payload"]
        body.append("<h2>Your assigned protected studies</h2>")
        if not result["own_assignments"]:
            body.append("<p>No visible assigned studies.</p>")
        for row in result["own_assignments"]:
            body.append("<section><h3>Study "+esc(row["native_study_id"])+"</h3><p>"+
                        esc(row["own_role"] or "Unavailable")+" · "+esc(row["status"])+"</p>")
            if row["status"]=="assignments_available":
                body.append("<p>Own available items: "+esc(row["own_available_assignments"])+"</p>"
                            "<p><a href='"+esc(_link(REVIEW,row["native_study_id"]))+"'>Open own reference assignment</a></p>")
            body.append("</section>")
    else:
        access.require(actor,"admin","operator")
        result=native.manager_index(directory,actor)["payload"]
        body.append("<h2>Protected study management</h2><p>Use the approved local authenticated "
                    "audit CLI to freeze protocols, screening rosters, protected draws and fixed study ends. "
                    "The browser lists restricted progress; it does not export raw reference histories here.</p>")
        if not result["studies"]:
            body.append("<p>No visible protected studies.</p>")
        for row in result["studies"]:
            body.append("<section><h3>Study "+esc(row["native_study_id"])+"</h3><p>Phase: "+
                        esc(row["phase"])+"</p>")
            if row["head_sha256"]:
                body.append("<p>Current ledger head: <code>"+esc(row["head_sha256"])+"</code></p>")
            counts=row["review_progress"]
            if counts is not None:
                body.append("<p>Primary references: "+esc(counts["primary_submissions_received"])+" / "+
                            esc(counts["primary_submissions_required"])+" · unresolved selected units: "+
                            esc(counts["unresolved_selected_units"])+" · adjudications pending: "+
                            esc(counts["adjudication_pending"])+"</p>")
            body.append("</section>")
    return page("Protected physician audit research","".join(body))


def _review(directory,actor,identifier):
    from .institution_web import page,esc,_hidden
    packet=native.reviewer_packet(directory,actor,identifier)
    p=packet["payload"]
    assignments=p["assignments"][:PAGE_SIZE]
    body=["<p><a href='/protected-audit'>Your protected studies</a></p>",
          "<p>Review only the independently delivered source corresponding to each exact "
          "opaque source commitment. The browser does not deliver clinical case content. "
          "Do not infer a verdict from a digest; use the approved endpoint rubric and case delivery. "
          "If the source cannot be independently reviewed, leave the item unsubmitted or record "
          "indeterminate when justified by the protocol.</p>",
          "<p>Endpoint: "+esc(p["endpoint_id"])+"</p>",
          "<p><a href='"+esc(_link(PACKET,identifier))+"'>Download own opaque assignment packet</a></p>"]
    if not assignments:
        body.append("<p>No current items are assigned to your account.</p>")
        return page("Own protected reference assignment","".join(body))
    body.append("<form method='post' action='"+SUBMIT+"'>"+
                _hidden("csrf",actor["csrf"])+_hidden("study",identifier)+
                _hidden("packet_sha256",packet["sha256"])+_hidden("displayed_count",len(assignments)))
    for i,item in enumerate(assignments):
        body.append("<section><h2>Reference item "+esc(i+1)+"</h2>"
                    "<p>Opaque unit: <code>"+esc(item["unit_id"])+"</code></p>"
                    "<p>Source commitment: <code>"+esc(item["source_sha256"])+"</code></p>"+
                    _hidden("unit_"+str(i),item["unit_id"])+
                    "<label>Independent endpoint verdict <select name='label_"+str(i)+"'>"
                    "<option value=''>Not submitted</option><option value='event'>Event</option>"
                    "<option value='non_event'>Non-event</option>"
                    "<option value='indeterminate'>Indeterminate</option></select></label>"
                    "<label>Self-reported active review seconds <input name='seconds_"+str(i)+
                    "' type='number' min='1' max='"+str(audit.MAX_DURATION_SECONDS)+"'></label></section>")
    body.append("<label><input type='checkbox' name='confirm' value='yes' required> "
                "I confirm independent review of the submitted sources using the approved rubric, "
                "without consulting other reviewers or screening results. Time is self-reported.</label>"
                "<button>Submit completed items immutably</button></form>")
    return page("Own protected reference assignment","".join(body))


def read(directory,actor,path,query):
    if path==INDEX and query=={}:
        return "page",_index(directory,actor)
    if path in (REVIEW,PACKET) and isinstance(query,dict) and set(query)=={"study"}:
        access.require(actor,"reviewer")
        ident=audit._digest(query["study"])
        if path==REVIEW:
            return "page",_review(directory,actor,ident)
        packet=native.reviewer_packet(directory,actor,ident)
        return "packet",audit._canonical(packet)
    raise access.AccessDenied("exact protected audit read route required")


def submit(directory,actor,path,form):
    access.require(actor,"reviewer")
    audit._require(path==SUBMIT and isinstance(form,dict),"unsupported protected audit mutation")
    base={"study","packet_sha256","displayed_count","confirm"}
    audit._require(base <= set(form),"missing protected audit fields")
    audit._require(form["confirm"]=="yes","explicit independent review confirmation required")
    ident=audit._digest(form["study"])
    expected=audit._digest(form["packet_sha256"])
    count=audit._integer(int(form["displayed_count"]),1,PAGE_SIZE)
    fields=base|{prefix+str(i) for i in range(count) for prefix in ("unit_","label_","seconds_")}
    audit._require(set(form)==fields,"unexpected native review form fields")
    # The service recomputes this exact packet again under the write lock.
    # This first check ensures browser submissions bind only the displayed
    # page, not another assigned item supplied by a crafted hidden field.
    packet=native.reviewer_packet(directory,actor,ident)
    shown=packet["payload"]["assignments"][:PAGE_SIZE]
    audit._require(packet["sha256"]==expected and len(shown)==count,
                   "protected review form is stale")
    rows=[]
    for i,item in enumerate(shown):
        audit._require(form["unit_"+str(i)]==item["unit_id"],"displayed reference unit changed")
        label,seconds=form["label_"+str(i)],form["seconds_"+str(i)]
        if label=="":
            audit._require(seconds=="","unsubmitted reference cannot declare time")
            continue
        audit._require(label in audit.LABELS,"invalid reference verdict")
        rows.append({"unit_id":item["unit_id"],"label":label,
                     "duration_seconds":audit._integer(int(seconds),1,audit.MAX_DURATION_SECONDS)})
    native.submit(directory,actor,ident,expected,rows,confirmed=True)
    return _link(REVIEW,ident)
