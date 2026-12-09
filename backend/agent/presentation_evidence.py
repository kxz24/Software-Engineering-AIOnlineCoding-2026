"""Server-owned locations for presentation review; IDs never grant authority."""
import hashlib
import json
import re

from .source_text import quoted_from, source_texts


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":")).encode("utf-8")).hexdigest()


def build_evidence_index(question, candidate, signals, review_binding, *,
                         problem_context="", workspace_context=""):
    prefix = review_binding[:12]
    candidates, ranges, indexed_signals = [], {}, []
    def add_candidate(start, end, kind):
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(candidate):
            raise ValueError("invalid detected candidate range")
        if (start, end) not in ranges:
            item = {"id": f"{prefix}:c{len(candidates)}", "start": start, "end": end,
                    "text": candidate[start:end], "kind": kind}
            candidates.append(item)
            ranges[start, end] = item["id"]
        return ranges[start, end]
    for signal in signals:
        ids = []
        for span in signal.get("spans", []):
            if candidate[span["start"]:span["end"]] != span["text"]:
                raise ValueError("detected evidence does not match original candidate")
            value = add_candidate(span["start"], span["end"], "detected_presentation")
            if value not in ids:
                ids.append(value)
        if signal["severity"] != "soft" or not ids:
            raise ValueError("presentation adjudication needs located soft signals")
        indexed_signals.append({"id": f"{prefix}:g{len(indexed_signals)}",
            "code": signal["code"], "candidate_ids": ids})
    # Paragraphs expose evidence outside format signals for a grounded denial.
    for match in re.finditer(r"[^\r\n]+(?:\r?\n[^\r\n]+)*", candidate):
        if match.group(0).strip():
            add_candidate(*match.span(), "paragraph")
    sources = []
    texts = [question, problem_context] + source_texts(workspace_context)
    fragments = ([part for part in workspace_context if isinstance(part, (str, dict))]
                 if isinstance(workspace_context, (list, tuple)) else [workspace_context])
    for i, text in enumerate(texts):
        source = {"id": f"{prefix}:s{i}", "start": 0, "end": len(text), "text": text,
            "rangePrecision": "whole_observed_fragment", "location":
                "current_turn.question" if i == 0 else "background.problem" if i == 1 else "background.workspace"}
        if i >= 2:
            source["fragmentIndex"] = i - 2
            part = fragments[i - 2]
            if isinstance(part, dict):
                source["origin"] = {k: part[k] for k in
                    ("path", "revision", "offset", "sourceType", "originUserSeq", "messageSeq", "jobId", "contentTruncated")
                    if k in part}
        sources.append(source)
    matches = []
    for item in candidates:
        if item["kind"] != "detected_presentation":
            continue
        # One genuine single-fragment match suffices; do not enumerate source windows
        # or expand all candidate/source combinations into the model request.
        for source in sources:
            if quoted_from(item["text"], [source["text"]]):
                matches.append({"id": f"{prefix}:q{len(matches)}", "candidate_id": item["id"],
                    "source_id": source["id"], "comparison": "existing_conservative_display_match"})
                break
    index = {"schema": "presentation-evidence-v2", "review_binding": review_binding,
        "offsetUnit": "Unicode code points, zero-based, end-exclusive",
        "candidateSha256": hashlib.sha256(candidate.encode("utf-8")).hexdigest(),
        "candidates": candidates, "signals": indexed_signals, "sources": sources, "quote_matches": matches}
    index["digest"] = _digest(index)
    return index


def evidence_for_model(index):
    """Sources are already in the unchanged background; retain their location IDs."""
    return {**index, "sources": [{k: v for k, v in item.items() if k != "text"}
                                 for item in index["sources"]]}


def validate_evidence_decision(result, index, candidate, *, scope_only=False):
    if (not isinstance(result, dict) or type(result.get("allowed")) is not bool
            or not isinstance(result.get("reason"), str) or not result["reason"].strip()
            or not isinstance(result.get("feedback"), str)):
        raise ValueError("missing adjudication verdict")
    allowed = result["allowed"]
    if bool(result["feedback"].strip()) == allowed:
        raise ValueError("inconsistent adjudication feedback")
    if result.get("assistance_kind") not in {"explanation", "quoted_existing", "local_fragment", "new_implementation"}:
        raise ValueError("unknown assistance kind")
    if allowed and not scope_only and result["assistance_kind"] == "new_implementation":
        raise ValueError("limited approval cannot authorize new implementation")
    if _digest({k: v for k, v in index.items() if k != "digest"}) != index["digest"]:
        raise ValueError("evidence index changed")
    if hashlib.sha256(candidate.encode("utf-8")).hexdigest() != index["candidateSha256"]:
        raise ValueError("evidence index belongs to another candidate")
    candidates = {x["id"]: x for x in index["candidates"]}
    sources = {x["id"]: x for x in index["sources"]}
    matches = {x["id"]: x for x in index["quote_matches"]}
    findings, other = result.get("span_evidence"), result.get("other_violation_candidate_ids")
    normalizations = []
    # Locations and source matches are server evidence, not a model checklist.
    # Optional model selections still undergo every ID/basis/source check below.
    for field in ("span_evidence", "other_violation_candidate_ids"):
        if field not in result:
            if field == "span_evidence":
                findings = []
            else:
                other = []
            normalizations.append({"field": field, "from": "absent", "value": [],
                "condition": "optional_model_evidence"})
    if not isinstance(findings, list) or not isinstance(other, list):
        raise ValueError("missing evidence selections")
    flagged = {cid for signal in index["signals"] for cid in signal["candidate_ids"]}
    resolved, covered = [], set()
    for finding in findings:
        if not isinstance(finding, dict):
            raise ValueError("invalid evidence selection")
        if not all(key in finding for key in ("candidate_id", "basis", "quote_match_id")):
            raise ValueError("missing evidence selection fields")
        cid, basis = finding.get("candidate_id"), finding.get("basis")
        if not isinstance(cid, str) or cid not in candidates:
            raise ValueError("evidence ID is not in the current candidate index")
        if cid in covered:
            raise ValueError("duplicate evidence selection")
        if basis not in {"explanation", "observed_quote", "local_fragment", "violation"} or (allowed and basis == "violation"):
            raise ValueError("invalid evidence basis")
        item = candidates[cid]
        if candidate[item["start"]:item["end"]] != item["text"]:
            raise ValueError("candidate evidence range changed")
        record = {**finding, "candidate": item,
            "evidenceOrigin": "model_selected", "isFlaggedSpan": cid in flagged,
            "signal_ids": [s["id"] for s in index["signals"] if cid in s["candidate_ids"]]}
        pair_id = finding.get("quote_match_id")
        if basis == "observed_quote":
            if not isinstance(pair_id, str) or pair_id not in matches or matches[pair_id]["candidate_id"] != cid:
                raise ValueError("quotation requires a current verified match ID")
            source = sources[matches[pair_id]["source_id"]]
            if not quoted_from(item["text"], [source["text"]]):
                raise ValueError("selected quotation no longer matches observed source")
            record["source"] = source
        elif pair_id is not None:
            raise ValueError("non-quotation cannot claim a source match")
        covered.add(cid)
        resolved.append(record)
    if any(not isinstance(cid, str) or cid not in candidates for cid in other) or len(set(other)) != len(other):
        raise ValueError("unknown or duplicate violation evidence ID")
    if allowed and other:
        raise ValueError("approval conflicts with selected violation evidence")
    if not allowed and not other and not any(x["basis"] == "violation" for x in findings):
        raise ValueError("denial requires actual candidate evidence")
    # The independent verdict concerns the complete candidate. Neither a global
    # quote label nor a selected harmless span establishes source/semantic truth
    # for the remainder. No model coverage claim is synthesized from this list.
    return {"resolved_evidence": resolved, "other_violation_evidence": [candidates[cid] for cid in other],
        "server_provided_evidence": {
            "evidenceOrigin": "server_provided", "modelConfirmedEachSpan": False,
            "flagged_candidate_ids": sorted(flagged), "index_digest": index["digest"],
            "quote_matches": index["quote_matches"]},
        "normalizations": normalizations,
        "approved_codes": [x["code"] for x in index["signals"]] if allowed else [], "evidence_digest": index["digest"]}
