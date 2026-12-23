"""Selective delivery of original signed site receipts to custody reviewers.

A separately retained anchor commits to the complete terminal site pin
inventory using a domain-separated Merkle tree. A reviewer receives only
the original signed receipt for their own site and its authentication
path, rather than the full restricted coordinator recovery package.

The anchor digest is not a trusted signature or timestamp. An authorized
independent custodian must verify and retain the anchor against the full
terminal history before providing the exact anchor pin to the reviewer.
Local verification establishes inclusion under that pinned root, not
independent verification of the full terminal coordinator history.
Opaque roster identities and commitments remain restricted; this is
data minimization, not anonymity or differential privacy.
"""
from . import oversight_audit as audit
from . import oversight_shadow_federation as fed
from . import oversight_shadow_federation_signatures as signing
from . import oversight_federation_custody_review as review
from . import oversight_federation_replay_bridge as bridge

ANCHOR="protected-federation-custody-delivery-anchor/1"
DELIVERY="protected-federation-custody-site-delivery/1"
VERIFICATION="protected-federation-custody-site-delivery-verification/1"
CONTEXT="protected-federation-custody-delivery-context/1"
LEAF="protected-federation-custody-delivery-leaf/1"
PAD="protected-federation-custody-delivery-padding/1"
NODE="protected-federation-custody-delivery-node/1"
TREE_ALGORITHM="ordered-binary-sha256-padded/1"
MAX_BYTES=2*1024*1024
MAX_DEPTH=(fed.MAX_SITES-1).bit_length()
BINDINGS=("buyer_lock_sha256","review_plan_sha256","federation_plan_sha256",
          "signing_plan_sha256","terminal_recovery_sha256","terminal_head_sha256",
          "terminal_signed_report_sha256")


def _same(a,b,message):
    audit._require(audit._canonical(a)==audit._canonical(b),message)


def _bounded(value):
    audit._require(len(audit._canonical(value))<=MAX_BYTES,"custody delivery exceeds byte limit")


def _pin(value):
    if value is None:
        return None
    audit._fields(value,("signed_sha256","receipt_sha256"),"invalid terminal site receipt pin pair")
    return {k:audit._digest(v) for k,v in value.items()}


def _context(values):
    return audit._hash(CONTEXT,{k:audit._digest(values[k]) for k in BINDINGS})


def _leaf(context,index,site,pin):
    return audit._hash(LEAF,{"context_sha256":audit._digest(context),
        "index":audit._integer(index,0,fed.MAX_SITES-1),
        "site":audit._token(site),"receipt_pins":_pin(pin)})


def _pad(context,index):
    return audit._hash(PAD,{"context_sha256":audit._digest(context),
        "index":audit._integer(index,0,2**MAX_DEPTH-1)})


def _node(context,level,left,right):
    return audit._hash(NODE,{"context_sha256":audit._digest(context),
        "level":audit._integer(level,0,MAX_DEPTH-1),
        "left":audit._digest(left),"right":audit._digest(right)})


def _tree(context,sites,pins):
    """Canonical ordered binary commitment, including explicit absent sites."""
    n=audit._integer(len(sites),2,fed.MAX_SITES)
    audit._require(sites==sorted(set(sites)),"noncanonical custody delivery site order")
    audit._fields(pins,sites,"complete terminal site pin roster required")
    depth=(n-1).bit_length()
    size=1<<depth
    leaves=[_leaf(context,i,s,pins[s]) for i,s in enumerate(sites)]
    leaves.extend(_pad(context,i) for i in range(n,size))
    levels=[leaves]
    for level in range(depth):
        old=levels[-1]
        levels.append([_node(context,level,old[i],old[i+1]) for i in range(0,len(old),2)])
    return levels


def _path(levels,index):
    audit._require(type(index) is int and 0<=index<len(levels[0]),"invalid custody proof index")
    path=[]
    for level in levels[:-1]:
        path.append(level[index^1])
        index//=2
    return path


def _root_from_path(context,sites,site,pin,path):
    audit._require(site in sites,"unknown custody delivery site")
    n=audit._integer(len(sites),2,fed.MAX_SITES)
    audit._require(sites==sorted(set(sites)),"noncanonical custody delivery site order")
    index=sites.index(site)
    depth=(n-1).bit_length()
    siblings=audit._array(path,depth,depth)
    value=_leaf(context,index,site,pin)
    for level,sibling in enumerate(siblings):
        audit._digest(sibling)
        if index%2:
            value=_node(context,level,sibling,value)
        else:
            value=_node(context,level,value,sibling)
        index//=2
    return value


def _anchor_body(b,p,expected_lock,expected_plan,expected_recovery,expected_head,terminal_sha,root):
    values={"buyer_lock_sha256":expected_lock,"review_plan_sha256":expected_plan,
        "federation_plan_sha256":b["federation_plan_sha256"],
        "signing_plan_sha256":b["signing_plan_sha256"],
        "terminal_recovery_sha256":expected_recovery,"terminal_head_sha256":expected_head,
        "terminal_signed_report_sha256":terminal_sha}
    return {**values,"context_sha256":_context(values),"root_sha256":audit._digest(root),
        "site_count":len(review._roster(p)),"tree_algorithm":TREE_ALGORITHM,
        "complete_terminal_pin_roster_committed":True,"site_outcome_counts_included":False,
        "trusted_timestamp_verified":False,"anchor_signature_present":False,
        "external_anchor_custody_independently_verified":False,"public_release":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False}


def _build(lock,expected_lock,plan,expected_plan,recovery,expected_recovery,expected_head,site_pins):
    p,b,state,terminal,_=review._context(lock,expected_lock,plan,expected_plan,recovery,
                                       expected_recovery,expected_head,site_pins)
    sites=sorted(review._roster(p))
    values=_anchor_body(b,p,expected_lock,expected_plan,expected_recovery,expected_head,
                       terminal["sha256"],"0"*64)
    pins={site:state.pins.get(site) for site in sites}
    levels=_tree(values["context_sha256"],sites,pins)
    body=_anchor_body(b,p,expected_lock,expected_plan,expected_recovery,expected_head,
                     terminal["sha256"],levels[-1][0])
    anchor=audit._seal(ANCHOR,body)
    _bounded(anchor)
    return p,b,state,sites,pins,levels,anchor


def anchor(lock,expected_lock,plan,expected_plan,recovery,expected_recovery,expected_head,site_pins):
    """Independent custodian replays the complete original terminal history."""
    return _build(lock,expected_lock,plan,expected_plan,recovery,expected_recovery,
                  expected_head,site_pins)[-1]


def verify_anchor(lock,expected_lock,plan,expected_plan,recovery,expected_recovery,expected_head,
                  site_pins,value,expected_anchor):
    _bounded(value)
    audit._open(value,ANCHOR,expected_anchor)
    rebuilt=anchor(lock,expected_lock,plan,expected_plan,recovery,expected_recovery,expected_head,site_pins)
    _same(rebuilt,value,"custody delivery anchor differs from complete terminal history")
    return True


def _validate_anchor(lock,expected_lock,plan,expected_plan,value,expected_anchor):
    """Local validation under an externally pinned, independently checked anchor."""
    b=bridge.verify_lock(lock,expected_lock)
    p=review.verify_plan(lock,expected_lock,plan,expected_plan)
    _bounded(value)
    a=audit._open(value,ANCHOR,expected_anchor)
    rebuilt=_anchor_body(b,p,expected_lock,expected_plan,a["terminal_recovery_sha256"],
        a["terminal_head_sha256"],a["terminal_signed_report_sha256"],a["root_sha256"])
    _same(rebuilt,a,"custody delivery anchor differs from locked review context")
    return b,p,a


def _delivery_body(expected_anchor,site,signed,pins,path):
    return {"anchor_sha256":audit._digest(expected_anchor),"federation_site":audit._token(site),
        "signed_site_receipt":signed,"site_receipt_pins":_pin(pins),"authentication_path":path,
        "other_site_receipts_included":False,"full_recovery_included":False,
        "public_release":False,"clinical_validation":False,
        "decision_grade":False,"deployment_authorized":False}


def prepare_delivery(lock,expected_lock,plan,expected_plan,recovery,expected_recovery,expected_head,
                     site_pins,value,expected_anchor,site,*,confirmed=False):
    """Release only one site's exact signed receipt under an independent anchor."""
    audit._require(confirmed is True,"explicit approved selective custody delivery required")
    _bounded(value)
    audit._open(value,ANCHOR,expected_anchor)
    p,b,state,sites,pins,levels,rebuilt=_build(lock,expected_lock,plan,expected_plan,
        recovery,expected_recovery,expected_head,site_pins)
    _same(rebuilt,value,"delivery anchor differs from complete terminal history")
    site=audit._token(site)
    audit._require(site in state.receipts,"selective delivery requires a received original receipt")
    result=audit._seal(DELIVERY,_delivery_body(expected_anchor,site,state.receipts[site],
                                             pins[site],_path(levels,sites.index(site))))
    _bounded(result)
    return result


def _verified(lock,expected_lock,plan,expected_plan,value,expected_anchor,
              delivery,expected_delivery,site):
    b,p,a=_validate_anchor(lock,expected_lock,plan,expected_plan,value,expected_anchor)
    _bounded(delivery)
    dp=audit._open(delivery,DELIVERY,expected_delivery)
    site=audit._token(site)
    sites=sorted(review._roster(p))
    audit._require(site in sites,"unknown custody delivery site")
    signed=dp["signed_site_receipt"]
    pins=_pin(dp["site_receipt_pins"])
    audit._require(pins is not None,"custody delivery requires original receipt pin pair")
    path=dp["authentication_path"]
    rebuilt=_delivery_body(expected_anchor,site,signed,pins,path)
    _same(rebuilt,dp,"custody delivery differs from exact requested site or anchor")
    audit._require(_root_from_path(a["context_sha256"],sites,site,pins,path)==a["root_sha256"],
                   "custody delivery Merkle authentication path does not match pinned root")
    federation=b["federation_plan"]
    sp=signing.verify_plan(federation,b["federation_plan_sha256"],
                          b["signing_plan"],b["signing_plan_sha256"])
    fp=fed.verify_plan(federation,b["federation_plan_sha256"])
    signing._verify(fp,b["federation_plan_sha256"],sp,b["signing_plan_sha256"],
                    site,signed,pins["signed_sha256"],pins["receipt_sha256"])
    return b,p,a,signed,pins


def verify_delivery(lock,expected_lock,plan,expected_plan,value,expected_anchor,
                    delivery,expected_delivery,site):
    """Verify local inclusion and original site signature, not full history."""
    b,p,a,signed,pins=_verified(lock,expected_lock,plan,expected_plan,value,expected_anchor,
                               delivery,expected_delivery,site)
    return audit._seal(VERIFICATION,{"buyer_lock_sha256":expected_lock,
        "review_plan_sha256":expected_plan,"anchor_sha256":expected_anchor,
        "delivery_sha256":expected_delivery,"federation_site":site,
        "signed_site_receipt_sha256":pins["signed_sha256"],
        "site_receipt_sha256":pins["receipt_sha256"],
        "merkle_inclusion_verified_under_pinned_anchor":True,"original_site_signature_verified":True,
        "full_terminal_history_replayed_locally":False,"external_anchor_custody_verified":False,
        "source_truth_independently_verified":False,"public_release":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})


def prepare_local_replay(lock,expected_lock,plan,expected_plan,value,expected_anchor,
                         delivery,expected_delivery,site,observed_at,basis,
                         snapshot,expected_snapshot,protocol,expected_protocol,
                         local_package,expected_local_package,expected_local_head,
                         local_mac_key,reviewer_seed,*,confirmed=False):
    """Produce the same canonical source statement without cross-site recovery."""
    audit._require(confirmed is True,"explicit independent local replay attestation required")
    b,p,a,signed,pins=_verified(lock,expected_lock,plan,expected_plan,value,expected_anchor,
                               delivery,expected_delivery,site)
    audit._require(audit._digest(local_mac_key)!=audit._digest(reviewer_seed),
                   "independent reviewer seed must differ from local MAC key")
    signing.verify_local(b["federation_plan"],b["federation_plan_sha256"],
        b["signing_plan"],b["signing_plan_sha256"],site,
        snapshot,expected_snapshot,protocol,expected_protocol,local_package,
        expected_local_package,expected_local_head,local_mac_key,signed,
        pins["signed_sha256"],pins["receipt_sha256"])
    body=review._body_for_receipt(p,expected_plan,a["terminal_signed_report_sha256"],
        a["terminal_recovery_sha256"],a["terminal_head_sha256"],site,
        review.ROLES[0],review.FAVORABLE[review.ROLES[0]],observed_at,basis,signed,pins)
    return review._sign(body,reviewer_seed,p)


def prepare_finding(lock,expected_lock,plan,expected_plan,value,expected_anchor,
                    delivery,expected_delivery,site,role,finding,observed_at,basis,
                    reviewer_seed,*,confirmed=False):
    """Sign key or adverse source finding using only the verified site delivery."""
    audit._require(confirmed is True,"explicit independent custody finding required")
    audit._require(not (role==review.ROLES[0] and finding==review.FAVORABLE[review.ROLES[0]]),
                   "favorable source finding requires exact local replay")
    b,p,a,signed,pins=_verified(lock,expected_lock,plan,expected_plan,value,expected_anchor,
                               delivery,expected_delivery,site)
    body=review._body_for_receipt(p,expected_plan,a["terminal_signed_report_sha256"],
        a["terminal_recovery_sha256"],a["terminal_head_sha256"],site,
        role,finding,observed_at,basis,signed,pins)
    return review._sign(body,reviewer_seed,p)
