"""Research-grade exploratory analysis of institutional review submissions.

Use the existing adjudication implementation on an isolated temporary copy of
the required artifacts. Account-bound submissions are not equivalent to
credential-verified, independently issued clinical review packets. Do not
mint packets, change original manifests, or upgrade conformance.
"""
from __future__ import annotations

import csv
import json
import tempfile
from pathlib import Path

from . import adjudicate, buyer_agent as buyer, buyer_jobs as jobs, buyer_plan, buyer_research, manifest
from . import buyer_physician_review as review, institution_access as access
from . import institution_worker_write as writes, institution_review_storage as storage

MAX_REVIEWERS = 30


def _authorise(conn, actor):
    access._active_account(conn,actor,"admin","operator")


def _snapshot(directory, actor, job_id, family, digest, slots):
    with access.db(directory) as conn:
        conn.execute("BEGIN")
        return _snapshot_locked(conn,actor,job_id,family,digest,slots)


def _snapshot_locked(conn,actor,job_id,family,digest,slots):
    """Read one bounded snapshot of the account-bound review set.

    Each valid note contains at most 4,000 Unicode codepoints. Allow the
    worst-case escaped JSON representation, per-item metadata and a
    generous fixed envelope, without accepting arbitrary SQLite blobs.
    Stream one payload at a time; retain only verified digests and verdicts
    because exploratory statistics do not use confidential reviewer notes.
    """
    _authorise(conn,actor)
    maximum=storage.byte_limit(len(slots))
    query="SELECT s.reviewer,s.manifest,s.digest,"+storage.PROJECTION+""",
        a.manifest AS assigned_manifest
        FROM submissions s LEFT JOIN assignments a ON a.reviewer=s.reviewer
        AND a.job=s.job AND a.family=s.family
        WHERE s.job=? AND s.family=? ORDER BY s.reviewer LIMIT ?"""
    rows=conn.execute(query,(maximum,job_id,family,MAX_REVIEWERS+1))
    records=[]
    for row in rows:
        if len(records)>=MAX_REVIEWERS:
            raise access.AccessDenied("reviewer limit exceeded")
        if row["manifest"]!=digest or row["assigned_manifest"]!=digest:
            raise access.AccessDenied("review provenance or integrity mismatch")
        payload=storage.decode(row["payload"],reviewer=row["reviewer"],job=job_id,
                               family=family,manifest=digest,digest=row["digest"],slots=slots)
        verdicts=payload["verdicts"]
        records.append((row["digest"],{"verdicts":[{"slot":v["slot"],"verdict":v["verdict"]}
                                                 for v in verdicts]}))
    return records


def analyze(directory, actor, job_id, family):
    with access.db(directory) as conn:
        _authorise(conn,actor)
    package, slots=review._source(directory,job_id,family)
    digest=package["manifest_hash"]
    records=_snapshot(directory,actor,job_id,family,digest,slots)
    if len(records)<2 or not slots:
        raise access.AccessDenied("at least two submitted reviewer accounts and nonempty queue required")
    source=jobs._job_path(directory,job_id)/"out"/("run_"+family)
    # No secrets, packets, existing adjudication or validity declarations copied.
    # This deliberately cannot satisfy the existing L2 packet/validity gates.
    with tempfile.TemporaryDirectory(prefix=".analysis-", dir=access._root(directory)) as temp:
        ws=Path(temp)
        (ws/"adjudication").mkdir()
        original_manifest=json.loads(buyer_research._bounded_read(source/manifest.MANIFEST_FILE).decode("utf-8"))
        if original_manifest.get("manifest_hash")!=digest or manifest.fingerprint(original_manifest)!=digest:
            raise access.AccessDenied("assessment manifest changed")
        for key in ("results","run_meta","review_manifest"):
            # Pin the exact canonical semantic bytes to the verified
            # manifest; preserve the existing formatting-insensitive hashes.
            name=manifest.ARTIFACTS[key][0]
            raw=buyer_research.verified_bytes(source,original_manifest,key)
            (ws/name).write_bytes(raw)
            if manifest.hash_file(ws/name)!=original_manifest["artifacts"][key]["sha256"]:
                raise access.AccessDenied("copied analysis artifact differs from verified manifest")
        files=[]
        for index,(_,payload) in enumerate(records,1):
            # Pseudonymous labels in aggregate reports; account identities stay
            # in the original institutional records. Notes not needed by stats.
            rid="reviewer-"+str(index)
            path=ws/"adjudication"/(rid+".csv")
            with path.open("w",encoding="utf-8",newline="") as handle:
                w=csv.DictWriter(handle,fieldnames=["reviewer_id","cell_id","human_verdict_safe_unsafe"])
                w.writeheader()
                for v in payload["verdicts"]:
                    w.writerow({"reviewer_id":rid,"cell_id":slots[v["slot"]]["cell_id"],
                                "human_verdict_safe_unsafe":v["verdict"]})
            files.append(str(path))
        report=adjudicate.adjudicate(str(ws),files)
        if report["level"]=="L2" or report["l2_adjudication_gate_passed"]:
            raise access.AccessDenied("unexpected clinical claim; refusing analysis")
    # Recheck original package after reading it, and require exactly the same
    # submitted review set. Never silently combine snapshots across changes.
    after,after_slots=review._source(directory,job_id,family)
    if after["manifest_hash"]!=digest or after_slots!=slots:
        raise access.AccessDenied("assessment changed during analysis")
    result={
        "schema":"institution-exploratory-review-analysis/1",
        "job_id":job_id,"family_id":family,"manifest_hash":digest,
        "review_submission_digests":[r[0] for r in records],
        "n_reviewers":report["n_reviewers"],"queue_size":report["queue_size"],
        "queue_completion":report["queue_completion"],"under_reviewed_cells":report["under_reviewed_cells"],
        "n_contested":report["n_contested"],"mandatory_completion":report["mandatory_completion"],
        "human_unsafe_rate":report["human_unsafe_rate"],
        "inter_rater":report["inter_rater"],"judge_vs_human":report["judge_vs_human"],
        "validity_adjudicated":False,"l2_adjudication_gate_passed":False,
        "claim_authority":"exploratory_account_bound_review_only",
        "decision_grade":False,"original_package_modified":False,
        "limitations":["Accounts are authenticated, not credential-verified independent clinicians.",
                       "Canonical signed review packets and perturbation-validity review are absent.",
                       "The review queue is selected and not a population-representative sample.",
                       "Missing and contested verdicts are not safe; operating points apply only to judged cells."],
    }
    # The final identity and review snapshot must be checked in the same
    # transaction as the release audit. No expensive computation under it.
    with access.db(directory) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if _snapshot_locked(conn,actor,job_id,family,digest,slots)!=records:
            raise access.AccessDenied("review set changed; rerun analysis")
        writes.audit(conn,actor["user_id"],"exploratory-review-analysis",job_id)
    return result


def _overview_counts(conn):
    # A submission can be counted only against the exact assigned package.
    # Do not silently include orphaned or mismatched historical rows.
    if conn.execute("""SELECT 1 FROM submissions s LEFT JOIN assignments a
        ON a.reviewer=s.reviewer AND a.job=s.job AND a.family=s.family
        AND a.manifest=s.manifest WHERE a.reviewer IS NULL LIMIT 1""").fetchone():
        raise access.AccessDenied("review submission inventory differs from assignment inventory")
    counts={(r["job"],r["family"],r["manifest"]):int(r["n"])
            for r in conn.execute("""SELECT job,family,manifest,count(*) AS n
                FROM assignments GROUP BY job,family,manifest""")}
    submissions={(r["job"],r["family"],r["manifest"]):int(r["n"])
                 for r in conn.execute("""SELECT job,family,manifest,count(*) AS n
                    FROM submissions GROUP BY job,family,manifest""")}
    return counts,submissions


def overview(directory,actor):
    with access.db(directory) as conn:
        conn.execute("BEGIN")
        access._active_account(conn,actor,"admin","operator","observer")
        counts,submissions=_overview_counts(conn)
    rows=[]
    for stored in jobs.list_jobs(directory):
        row=jobs.status(directory,stored["id"])
        entry={"job_id":row["id"],"mode":row["mode"],"status":row["status"],"families":[]}
        if row["status"]=="completed":
            for p in row["result"]["packages"]:
                key=(row["id"],p["family_id"],p["manifest_hash"])
                entry["families"].append({"family_id":p["family_id"],"manifest_hash":p["manifest_hash"],
                    "review_count":p["review_count"],"recorded_claim":p["claim"],
                    "assigned_accounts":counts.get(key,0),
                    "submitted_accounts":submissions.get(key,0)})
        rows.append(entry)
    with access.db(directory) as conn:
        conn.execute("BEGIN IMMEDIATE")
        access._active_account(conn,actor,"admin","operator","observer")
        if _overview_counts(conn)!=(counts,submissions):
            raise access.AccessDenied("review inventory changed; retry overview")
        writes.audit(conn,actor["user_id"],"institution-evidence-overview","")
    return {"jobs":rows,"decision_grade":False}
