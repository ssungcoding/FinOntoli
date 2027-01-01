"""Evaluation-only, deterministic replay of one genuinely retrieved consult seed.

Driver must verify frozen code/conditions before seed generation and arm replay.
Freeze the returned manifest SHA independently in the study protocol before arms.
No ground truth is accepted by the seed functions; arguments are case inputs only.
"""
import copy
import hashlib
import json
import math
import re
import time
from contextlib import contextmanager
from unittest.mock import patch
from pathlib import Path

SCHEMA = 1
K = 10
EXTRA = 3


def _hash(x):
    return hashlib.sha256(json.dumps(x, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _case(t):
    from finontoli import service
    cid = t["id"]
    if not isinstance(cid, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", cid):
        raise RuntimeError("invalid case ID")
    raw = t["input"]
    if raw.get("mode", "new") not in {"new", "redesign"}:
        raise RuntimeError("consult-only replay does not support discovery")
    req = service.normalize(raw)
    if service.normalize(req) != req:
        raise RuntimeError("normalization is not idempotent")
    return cid, req


def _source(protocol):
    from finontoli import corpus, retrieval, service
    from evaluation import scoring as sc
    info = service.status()
    if not info["ready"] or retrieval.K != K:
        raise RuntimeError("source unavailable or seed size incompatible")
    got = {"index_sha": {p.name: sc.digest(p) for p in retrieval.filenames()},
           "ontology_sha256": sc.digest(corpus.ONTOLOGY),
           "corpus": info["index"]["fingerprint"]}
    if any(got[k] != protocol[k] for k in got):
        raise RuntimeError("seed source differs from frozen protocol")
    return {**got, "embedding_model": retrieval.EMBED}


def _binding(protocol):
    # Hash the immutable preregistration only; seal digest should be frozen
    # in a separate receipt or explicitly omitted from this hash.
    return _hash({k: v for k, v in protocol.items() if k != "seed_manifest_sha"})


def _path(folder, cid):
    return Path(folder) / (cid + ".json")


def _validate_payload(record, req, *, canonical=True):
    from finontoli import retrieval, workflow
    cards, paths, meta = record["cards"], record["paths"], record["meta"]
    ext = meta["static_extension_cards"]
    ids = [c["id"] for c in [*cards, *ext]]
    if len(cards) > K or len(ext) > EXTRA or len(ids) != len(set(ids)):
        raise RuntimeError("seed cardinality or identity mismatch")
    if len(cards) < K and ext:
        raise RuntimeError("extension exists before complete seed")
    if any(not retrieval.eligible(c, req["as_of"]) for c in [*cards, *ext]):
        raise RuntimeError("ineligible source in seed")
    if any(p["card_id"] not in {c["id"] for c in cards} for p in paths):
        raise RuntimeError("unbound seed graph path")
    if len(paths) > 45:
        raise RuntimeError("seed graph paths exceed normal retrieval limit")
    if canonical:
        official = workflow.read_cards(ids)
        if set(official) != set(ids) or any(official[c["id"]] != c for c in [*cards, *ext]):
            raise RuntimeError("seed payload differs from canonical source")
    usage = record["usage"]
    if (len(usage) != 1 or usage[0]["kind"] != "embeddings"
            or usage[0]["status"] != "completed"
            or usage[0]["model"] != retrieval.EMBED
            or type(meta["embedding_input_tokens"]) is not int
            or meta["embedding_input_tokens"] <= 0
            or usage[0]["input_tokens"] != meta["embedding_input_tokens"]
            or not math.isfinite(meta["retrieval_seconds"]) or meta["retrieval_seconds"] < 0):
        raise RuntimeError("seed did not use one authentic metered embedding")
    if meta["query_embedding_model"] != retrieval.EMBED:
        raise RuntimeError("seed embedding model drift")


def generate_seed(t, folder, protocol, cap):
    """One case with live operator, exactly one metered actual retrieval.

    Existing valid generation is reused. A started but incomplete case aborts:
    no silent retry or unmetered fallback. Generate all before starting arms.
    """
    from evaluation import dynamic_compare as dc, fresh_compare as fc, scoring as sc
    from finontoli import retrieval
    dc.operator_present()
    if not math.isfinite(cap) or cap <= 0 or cap != protocol["credit_ceiling"]:
        raise RuntimeError("seed cap differs from frozen protocol")
    cid, req = _case(t)
    source = _source(protocol)
    folder = Path(folder)
    path = _path(folder, cid)
    if (folder / "manifest.json").exists():
        raise RuntimeError("seed set already sealed; load only")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Never rerun a paid retrieval, including a prior failed/partial attempt.
    started = folder / (cid + ".started")
    if path.exists():
        record = sc.read(path)
        if (not started.is_file() or record["schema"] != SCHEMA
                or record["case"] != cid or record["protocol_sha"] != _binding(protocol)
                or record["raw_sha"] != _hash(t["input"]) or record["request"] != req
                or record["source"] != source
                or started.read_text() != _hash(record)
                or sc.read(folder / (cid + ".usage.json")) != record["usage"]):
            raise RuntimeError("unsealed seed was changed or is incomplete")
        _validate_payload(record, req)
        return record
    with started.open("x") as f:
        f.write("attempt")
    started.chmod(0o600)
    usage = []
    with retrieval._query_lock:
        retrieval._queries.clear()
        proxy = fc.metered_guard(retrieval.get_client, usage, ["common_seed"], folder / (cid + ".usage.json"), cumulative_cap=cap)
        with patch.object(retrieval, "get_client", proxy):
            cards, paths, meta = retrieval.retrieve(req, True, k=K, static_extension=EXTRA)
    record = dict(schema=SCHEMA, case=cid, protocol_sha=_binding(protocol),
                  raw_sha=_hash(t["input"]), request=req, source=source,
                  cards=cards, paths=paths, meta=meta, usage=usage)
    _validate_payload(record, req)
    if _source(protocol) != source:
        raise RuntimeError("seed source changed during retrieval")
    dc.operator_present()
    sc.write(path, record)
    # Exclusive started marker becomes a local pre-seal integrity receipt.
    # Crash between record write and this write intentionally fails closed.
    started.write_text(_hash(record))
    return record


def seal_seeds(folder, protocol, task_ids):
    """Return independently pinnable SHA, after verifying exact full coverage."""
    from evaluation import scoring as sc
    folder = Path(folder)
    ids = list(task_ids)
    if len(ids) != len(set(ids)) or not ids:
        raise RuntimeError("seed cohort IDs are invalid")
    expected = {cid + suffix for cid in ids for suffix in (".json", ".started", ".usage.json")}
    actual = {p.name for p in folder.iterdir()} - {"manifest.json"}
    if expected != actual:
        raise RuntimeError("partial or unexpected seed artifacts")
    source = _source(protocol)
    digests = {}
    for cid in ids:
        path = _path(folder, cid)
        rec = sc.read(path)
        if (rec["case"] != cid or rec["schema"] != SCHEMA
                or rec["protocol_sha"] != _binding(protocol) or rec["source"] != source
                or (folder / (cid + ".started")).read_text() != _hash(rec)
                or sc.read(folder / (cid + ".usage.json")) != rec["usage"]):
            raise RuntimeError("seed integrity receipt mismatch")
        _validate_payload(rec, rec["request"])
        for suffix in (".json", ".started", ".usage.json"):
            p = folder / (cid + suffix)
            digests[p.name] = sc.digest(p)
    obj = dict(schema=SCHEMA, protocol_sha=_binding(protocol), source=source,
               cases=ids, files=digests)
    p = folder / "manifest.json"
    if p.exists():
        if sc.read(p) != obj:
            raise RuntimeError("seed seal changed")
    else:
        sc.write(p, obj)
    return sc.digest(p)


def load_seed(t, folder, protocol, expected_manifest_sha):
    """Validate frozen manifest, all expected files, source and this case."""
    from evaluation import scoring as sc
    folder = Path(folder)
    p = folder / "manifest.json"
    if not expected_manifest_sha or sc.digest(p) != expected_manifest_sha:
        raise RuntimeError("seed manifest is not the frozen artifact")
    manifest = sc.read(p)
    source = _source(protocol)
    cid, req = _case(t)
    if (manifest["schema"] != SCHEMA or manifest["protocol_sha"] != _binding(protocol)
            or manifest["source"] != source or cid not in manifest["cases"]):
        raise RuntimeError("seed manifest binding mismatch")
    expected = {cid + suffix for cid in manifest["cases"]
                for suffix in (".json", ".started", ".usage.json")}
    if expected != set(manifest["files"]) or {p.name for p in folder.iterdir()} != expected | {"manifest.json"}:
        raise RuntimeError("incomplete or unexpected frozen seed artifact")
    for name, digest in manifest["files"].items():
        if sc.digest(folder / name) != digest:
            raise RuntimeError("frozen seed artifact changed")
    record = sc.read(_path(folder, cid))
    if (record["schema"] != SCHEMA or record["case"] != cid
            or record["protocol_sha"] != _binding(protocol) or record["source"] != source
            or record["raw_sha"] != _hash(t["input"]) or record["request"] != req):
        raise RuntimeError("seed does not match actual question")
    _validate_payload(record, req)
    return record


@contextmanager
def replay(seed, *, mode):
    """Patch only initial retrieve, requiring exact actual app request.
    Call inside workflow.run_workflow, not around cached run_one returns.
    Shared seed usage/cost/latency excluded from every arm and recorded separately.
    """
    from finontoli import retrieval
    original = retrieval.retrieve
    used = False
    def retrieve(req, graph=False, k=K, *, static_extension=0):
        nonlocal used
        if used:
            # Legacy revision may not accept static_extension at all.
            if static_extension:
                return original(req, graph, k, static_extension=static_extension)
            return original(req, graph, k)
        if (req != seed["request"] or graph is not True or k != K
                or static_extension != (EXTRA if mode == "dynamic_v2_no_search" else 0)):
            raise RuntimeError("actual initial retrieval differs from frozen replay")
        used = True
        meta = copy.deepcopy(seed["meta"])
        if mode != "dynamic_v2_no_search":
            meta.pop("static_extension_cards", None)
        meta["retrieval_seconds"] = 0.0
        meta["embedding_input_tokens"] = 0
        return copy.deepcopy(seed["cards"]), copy.deepcopy(seed["paths"]), meta
    with patch.object(retrieval, "retrieve", retrieve):
        yield
    if not used:
        raise RuntimeError("common seed was not consumed by the real workflow")


def seed_ids(seed):
    return [c["id"] for c in seed["cards"]]


def verify_answer(seed, answer):
    trace = answer["trace"]
    actual = trace.get("working_graph", {}).get("seed_ids", trace["initial_retrieved_ids"])
    if actual != seed_ids(seed):
        raise RuntimeError("actual initial ordered seed differs from sealed common seed")


def shared_usage(seed):
    return {"retrieval_seconds": seed["meta"]["retrieval_seconds"],
            "embedding_tokens": seed["meta"]["embedding_input_tokens"],
            "cost_usd": seed["usage"][0]["estimate_usd"]}
