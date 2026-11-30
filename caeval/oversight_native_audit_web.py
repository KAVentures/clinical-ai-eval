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
SOURCE = "/protected-audit-source"
SOURCE_VERDICT = "/protected-audit-source-verdict"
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
    from . import oversight_native_source as source
    mode=source.reviewer_mode(directory,actor,identifier)
    body=["<p><a href='/protected-audit'>Your protected studies</a></p>",
          "<p>Review only the independently delivered source corresponding to each exact "
          "opaque source commitment. Only source-bound studies can deliver a verified reviewer projection here. "
          "Do not infer a verdict from a digest; use the approved endpoint rubric and case delivery. "
          "If the source cannot be independently reviewed, leave the item unsubmitted or record "
          "indeterminate when justified by the protocol.</p>",
          "<p>Endpoint: "+esc(p["endpoint_id"])+"</p>",
          "<p><a href='"+esc(_link(PACKET,identifier))+"'>Download own opaque assignment packet</a></p>"]
    if not assignments:
        body.append("<p>No current items are assigned to your account.</p>")
        return page("Own protected reference assignment","".join(body))
    if mode==source.MODE:
        body.append("<h2>Verified source delivery</h2><p>Open each assigned source before submitting its verdict. "
                    "The server verifies the exact committed projection and records the release, not proof of reading.</p>")
        for item in assignments:
            body.append("<form method='post' action='"+SOURCE+"'>"+_hidden("csrf",actor["csrf"])+
                        _hidden("study",identifier)+_hidden("packet_sha256",packet["sha256"])+
                        _hidden("unit",item["unit_id"])+
                        "<button>Open source for "+esc(item["unit_id"])+"</button></form>")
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


def source_page(directory,actor,form,root):
    """Render one explicitly requested own source; native router checks CSRF."""
    from .institution_web import page,esc,_hidden
    from . import oversight_native_source as source
    access.require(actor,"reviewer")
    audit._fields(form,("study","packet_sha256","unit"),"invalid protected source request")
    identifier=audit._digest(form["study"])
    value=source.release(directory,actor,identifier,form["packet_sha256"],form["unit"],root)
    return page("Own verified reference source",
        "<p><a href='"+esc(_link(REVIEW,identifier))+"'>Return to own reference assignments</a></p>"
        "<p>Opaque source commitment: <code>"+esc(value["source_sha256"])+"</code></p>"
        "<p>Exact permitted source projection verified by the server. "
        "Clinical accuracy and independent review are not established.</p>"
        "<h2>Case as shown</h2><p class='case'>"+esc(value["case_as_shown"])+
        "</p><h2>Candidate response</h2><p class='case'>"+esc(value["candidate_response"])+"</p>"+
        "<form method='post' action='"+SOURCE_VERDICT+"'>"+
        _hidden("csrf",actor["csrf"])+_hidden("study",identifier)+
        _hidden("packet_sha256",form["packet_sha256"])+_hidden("unit",value["unit_id"])+
        "<label>Independent endpoint verdict <select name='label' required>"
        "<option value=''>Choose verdict</option><option value='event'>Event</option>"
        "<option value='non_event'>Non-event</option><option value='indeterminate'>Indeterminate</option>"
        "</select></label><label>Self-reported active review seconds "
        "<input name='seconds' type='number' min='1' max='"+str(audit.MAX_DURATION_SECONDS)+
        "' required></label><label><input type='checkbox' name='confirm' value='yes' required> "
        "I independently reviewed the permitted source using the approved endpoint rubric.</label>"
        "<button>Submit this reference immutably</button></form>")


def source_verdict(directory,actor,form):
    """Single-item verdict from the source page; current packet rechecked."""
    from . import oversight_native_source as source
    access.require(actor,"reviewer")
    audit._fields(form,("study","packet_sha256","unit","label","seconds","confirm"),
                  "invalid protected source verdict")
    audit._require(form["confirm"]=="yes","explicit independent reference confirmation required")
    identifier=audit._digest(form["study"])
    audit._require(source.reviewer_mode(directory,actor,identifier)==source.MODE,
                   "study does not support verified native source delivery")
    native.submit(directory,actor,identifier,audit._digest(form["packet_sha256"]),
        [{"unit_id":audit._token(form["unit"]),"label":form["label"],
          "duration_seconds":audit._integer(int(form["seconds"]),1,audit.MAX_DURATION_SECONDS)}],
        confirmed=True)
    return _link(REVIEW,identifier)
