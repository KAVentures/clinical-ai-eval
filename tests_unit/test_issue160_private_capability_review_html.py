"""Operator-facing private report is a deterministic view of existing evidence."""
import copy
from html.parser import HTMLParser
import hashlib

import pytest

from tools import issue160_ci_pytest_matrix as tested
from tools import issue160_integration_gate as gate
from tools import issue160_native_capability_matrix as matrix
from tools import issue160_native_capability_worklist as worklist
from tools import issue160_private_capability_review_html as view
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_ci_pytest_matrix import fixture
from tests_unit.test_issue160_native_capability_matrix import inputs, ready


class Page(HTMLParser):
    def __init__(self, value):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.ids = []
        self.links = []
        self.data = []
        self.feed(value.decode("utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        attributes = dict(attrs)
        if "id" in attributes:
            self.ids.append(attributes["id"])
        if tag == "a":
            self.links.append(attributes.get("href"))

    def handle_data(self, data):
        self.data.append(data)

    @property
    def text(self):
        return " ".join(self.data)


def capture(args):
    return view.capture(*args, authorized=True)


def test_native_report_contains_every_frozen_requirement_and_provenance(ready):
    value = matrix.capture(*ready, authorized=True)
    tasks = worklist._project(value, value["sha256"])
    raw = capture(ready)
    p = Page(raw)
    native = value["payload"]
    assert native["requirement_count"] == len([x for x in p.ids if x.startswith("requirement-")])
    assert len(p.ids) == len(set(p.ids))
    for row in native["requirements"]:
        assert "requirement-" + row["id"] in p.ids
        assert row["text"] in p.text
        assert row["remaining_gap"] in p.text
        assert row["workflow_proposed"] in p.text
        for path in row["selected_paths"]:
            assert path in p.text
    for row in native["capabilities"]:
        assert row["capability"] in p.text
    for key in ("combined_observation_sha256", "package_sha256", "manifest_sha256",
                "candidate_complete_tree_sha256", "checklist_sha256"):
        assert native[key] in p.text
    assert value["sha256"] in p.text
    assert tasks["sha256"] in p.text
    assert native["identity"]["head_sha"] in p.text
    assert native["identity"]["checkout_sha"] in p.text
    assert "All requirements remain open." in p.text
    assert "No supplemental test archives were requested" in p.text
    assert "Not observed" in p.text
    assert "No combined integration blockers reported" in p.text
    assert view.verify(raw, hashlib.sha256(raw).hexdigest(), *ready, authorized=True) == raw
    assert git(ready[0], "status", "--porcelain") == ""


def test_report_is_self_contained_and_navigation_targets_are_valid(ready):
    p = Page(capture(ready))
    assert set(p.links) == {"#overview", "#identity", "#ci", "#waves", "#requirements",
                            "#capabilities", "#proposals", "#limitations"}
    assert all(link[1:] in p.ids for link in p.links)
    assert not any(tag in ("script", "iframe", "form", "object", "embed", "img", "link")
                   for tag, _ in p.tags)
    assert all(not any(key.startswith("on") or key in ("src", "srcdoc", "action") for key in attrs)
               for _, attrs in p.tags)
    policy = next(attrs for tag, attrs in p.tags
                  if tag == "meta" and attrs.get("http-equiv") == "Content-Security-Policy")
    assert "default-src 'none'" in policy["content"]
    assert "form-action 'none'" in policy["content"]
    assert "script-src" not in policy["content"]
    assert any(tag == "details" for tag, _ in p.tags)
    assert any(tag == "summary" for tag, _ in p.tags)
    assert all(attrs.get("scope") == "col" for tag, attrs in p.tags if tag == "th")


def test_report_is_deterministic_for_same_exact_inputs(ready):
    assert capture(ready) == capture(ready)


def test_unavailable_combined_evidence_stays_visible(prepared):
    changed = list(prepared)
    changed[13:] = [None, None, None]
    args = inputs(changed)
    native = matrix.capture(*args, authorized=True)["payload"]
    p = Page(capture(args))
    assert native["global_integration_blockers"]
    for blocker in native["global_integration_blockers"]:
        assert blocker in p.text
    assert "All requirements remain open." in p.text
    assert "No combined integration blockers reported" not in p.text


def test_optional_supplemental_reports_display_failures_and_missing_counts(prepared):
    value, pin, args, archives = fixture(prepared, versions=("3.9", "3.11"),
                                          failure="3.9", supplied=("3.9",))
    report = tested.capture(value, pin, args, archives, authorized=True)
    p = Page(capture((*args, archives)))
    assert report["sha256"] in p.text
    for state in ("receipt_reconciled", "archive_not_supplied", "not_observed"):
        assert state in p.text
    for blocker in report["payload"]["supplemental_observation_blockers"]:
        assert blocker in p.text
    assert "Versions have separate denominators" in p.text
    assert "missing receipt is not a zero-case observation" in p.text
    assert "No supplemental test archives were requested" not in p.text
    for private in ("private-test-name", "private captured output", "private synthetic traceback"):
        assert private not in p.text


def test_explicit_empty_archive_directory_is_not_omitted_layer(prepared):
    value, pin, args, archives = fixture(prepared, versions=())
    raw = capture((*args, archives))
    p = Page(raw)
    assert "pytest_receipt_unavailable:3.9" in p.text
    assert "pytest_receipt_unavailable:3.11" in p.text
    assert "pytest_receipt_unavailable:3.12" in p.text
    assert "No supplemental test archives were requested" not in p.text


def test_all_dynamic_content_escaped_even_in_adversarial_internal_fixture(ready):
    value = matrix.capture(*ready, authorized=True)
    tasks = worklist._project(value, value["sha256"])
    # The internal formatter is deliberately exercised with mutated
    # native-shaped values. The public capture never accepts these.
    m = copy.deepcopy(value)
    w = copy.deepcopy(tasks)
    needle = '<img src="https://invalid.example" onerror="alert(1)"> & </details><script>alert(2)</script>'
    row = m["payload"]["requirements"][0]
    row["text"] = needle
    row["remaining_gap"] = needle
    row["workflow_proposed"] = needle
    m["payload"]["mapping_scope_note"] = needle
    m["payload"]["global_integration_blockers"] = [needle]
    m["payload"]["capabilities"][0]["capability"] = needle
    w["payload"]["tasks"][0]["action"] = needle
    raw = view._render(m, w)
    p = Page(raw)
    assert needle in p.text
    assert not any(tag in ("img", "script") for tag, _ in p.tags)
    assert "&lt;img" in raw.decode("utf-8")
    assert "<img src=" not in raw.decode("utf-8")


@pytest.mark.parametrize("value,expected", [
    (None, "Not observed"), (True, "Yes"), (False, "No"), (0, "0"), ("<x>", "&lt;x&gt;"),
])
def test_display_primitives_preserve_zero_null_and_bool(value, expected):
    assert view._e(value) == expected


@pytest.mark.parametrize("value", [[], {}, 1.5])
def test_display_rejects_non_scalar_values(value):
    with pytest.raises(ValueError):
        view._text(value)


def test_table_rejects_wrong_denominator_width():
    with pytest.raises(ValueError, match="row width"):
        view._table(("One", "Two"), [(1,)])


def test_report_authorization_before_replay(ready, monkeypatch):
    monkeypatch.setattr(matrix, "capture", lambda *a, **k: pytest.fail("unapproved replay"))
    with pytest.raises(ValueError, match="authorization"):
        view.capture(*ready)


@pytest.mark.parametrize("index", [2, 3])
def test_report_requires_exact_package_pins(ready, index):
    args = list(ready)
    args[index] = "f"*64
    with pytest.raises(ValueError):
        capture(args)


def test_bad_html_pin_refused_before_replay(ready, monkeypatch):
    raw = capture(ready)
    monkeypatch.setattr(matrix, "capture", lambda *a, **k: pytest.fail("bad HTML pin replayed"))
    with pytest.raises(ValueError, match="byte digest differs"):
        view.verify(raw, "f"*64, *ready, authorized=True)


def test_resealed_but_different_html_does_not_replace_native_replay(ready):
    raw = capture(ready).replace(b"All requirements remain open.", b"All requirements are closed.")
    with pytest.raises(ValueError, match="does not reproduce"):
        view.verify(raw, hashlib.sha256(raw).hexdigest(), *ready, authorized=True)


def test_size_limit(ready, monkeypatch):
    monkeypatch.setattr(view, "MAX_HTML_BYTES", 1)
    with pytest.raises(ValueError, match="size limit"):
        capture(ready)


def test_cli_exclusive_private_output_and_verify(ready, tmp_path, capsys):
    root, raw, mp, pp = ready
    package = tmp_path / "package.zip"
    package.write_bytes(raw)
    flags = ["--repository", str(root), "--package", str(package),
             "--manifest-sha256", mp, "--package-sha256", pp, "--confirm-private-custody"]
    out = tmp_path / "review.html"
    assert view.main(["capture", *flags, "--output", str(out)]) == 0
    data = out.read_bytes()
    assert data == capture(ready)
    pin = hashlib.sha256(data).hexdigest()
    assert capsys.readouterr().out.strip() == pin
    checked = tmp_path / "review-verified.html"
    assert view.main(["verify", *flags, "--report", str(out), "--report-sha256", pin,
                      "--output", str(checked)]) == 0
    assert checked.read_bytes() == data
    for target in (out, root / "forbidden.html"):
        assert view.main(["capture", *flags, "--output", str(target)]) == 2
    assert str(root) not in capsys.readouterr().out


def test_cli_optional_archives_private_output_boundary(prepared, tmp_path):
    _, _, (root, raw, mp, pp), archives = fixture(prepared, versions=("3.12",))
    package = tmp_path / "package.zip"
    package.write_bytes(raw)
    archive_dir = tmp_path / "archive-dir"
    archive_dir.mkdir()
    for version, data in archives.items():
        (archive_dir / ("pytest-" + version + ".zip")).write_bytes(data)
    flags = ["--repository", str(root), "--package", str(package), "--manifest-sha256", mp,
             "--package-sha256", pp, "--archives", str(archive_dir), "--confirm-private-custody"]
    out = tmp_path / "review.html"
    assert view.main(["capture", *flags, "--output", str(out)]) == 0
    p = Page(out.read_bytes())
    assert "pytest_receipt_unavailable:3.9" in p.text
    assert view.main(["capture", *flags, "--output", str(archive_dir / "forbidden.html")]) == 2
