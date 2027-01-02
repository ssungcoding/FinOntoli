"""Frozen, common Korean lexical+dense corpus; actual RDF edges for the graph arm."""
from collections import OrderedDict, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import fcntl
from functools import lru_cache
import json
import os
import re
import sqlite3
from threading import RLock
import time
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit

import numpy as np

from . import corpus as co

EMBED = "text-embedding-3-small"
DIM = 256
K = 10
NS = "https://finontoli.org/ontology/"

FORBIDDEN_HOSTS = frozenset({
    "localhost",
    "drive.google.com",
    "docs.google.com",
    "app.notion.com",
})
SENSITIVE_QUERY_PARAM = re.compile(
    r"token|key|auth|secret|password|signature|session",
    re.IGNORECASE,
)

# Semantic view to the base evidence-grain table; edges are exposed only when actually asserted.
TABLES = {
    "product_versions": "dim_product_version",
    "product_rate_comparison": "fact_rate_option",
    "product_channel": "bridge_product_channel",
    "service_notices": "fact_service_notice",
    "service_improvements": "fact_service_improvement",
    "customer_feedback": "fact_customer_feedback",
    "survey_scopes": "dim_survey_scope",
    "survey_answer_distribution": "fact_survey_answer",
    "survey_choice_distribution": "bridge_survey_choice",
    "published_indicators": "fact_published_indicator",
    "complaint_observations": "fact_complaint_observation",
    "product_archive_listings": "fact_archive_listing",
    "regulatory_designations": "fact_regulatory_designation",
    "regulatory_design_review": "rule_design_review",
    "legal_provisions": "rule_legal_clause",
    "faq": "fact_faq",
    "document_passages": "fact_document_passage",
    "service_lifecycle_events": "fact_lifecycle_event",
    "regulatory_interpretations": "fact_legal_interpretation",
    "postal_product": "fact_postal_product",
    "ibk_product_sheet_cell": "fact_ibk_product_sheet_cell",
    "law_revision": "fact_law_revision",
    "insured_company_observation": "fact_insured_company_observation",
    "bank_reporting_coverage": "fact_bank_stat_row",
}

ALLOWED_RDF_PREDICATES = frozenset({
    "issuedBy",
    "versionOfProduct",
    "hasProductVersion",
    "rateForVersion",
    "hasRateOption",
    "surveyScope",
    "surveyQuestion",
    "questionInScope",
    "provisionOf",
    "reviewsProvision",
    "designationConcernsService",
    "salesClosureOf",
    "partOfDocument",
    "hasDataset",
    "hasSourceFile",
    "topicRoutesDataset",
    "personaHasTopic",
    "routeDataset",
    "routeTopic",
    "datasetBackedByTable",
})


def terms(text):
    words = re.findall(r"[가-힣]{1,}|[a-z0-9]+", text.lower())
    tokens = []
    for word in words:
        tokens.append(word)
        if re.search(r"[가-힣]", word):
            tokens.extend(word[i:i + 2] for i in range(len(word) - 1))
    return list(dict.fromkeys(tokens))


def safe_url(raw_url):
    match = re.search(r"https://[^\s\]<>\)]+", raw_url or "")
    if not match:
        return ""
    parsed = urlsplit(match[0])
    host = parsed.hostname
    if (
        not host
        or parsed.username
        or parsed.password
        or host in FORBIDDEN_HOSTS
        or ":" in host
        or re.fullmatch(r"[\d.]+", host)
    ):
        return ""
    query = urlencode([
        (key, val)
        for key, val in parse_qsl(parsed.query)
        if not SENSITIVE_QUERY_PARAM.search(key)
    ])
    return urlunsplit(("https", parsed.netloc, parsed.path, query, ""))


def get_client():
    from dotenv import load_dotenv
    from openai import OpenAI

    load_dotenv(co.ROOT / ".env", override=False)
    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        raise RuntimeError("OpenAI API 키가 설정되지 않았습니다.")
    return OpenAI(api_key=api_key, base_url="https://api.openai.com/v1", max_retries=2, timeout=100)


def embedding_text(card):
    parts = [card["title"], card["scope"], card["measured_subject"], card["text"]]
    return co.public_text(" | ".join(parts), 310)


def embed_batch(client, texts):
    response = client.embeddings.create(model=EMBED, input=texts, dimensions=DIM)
    vectors = np.asarray(
        [item.embedding for item in sorted(response.data, key=lambda x: x.index)],
        dtype=np.float32,
    )
    if vectors.shape != (len(texts), DIM) or not np.isfinite(vectors).all():
        raise RuntimeError("임베딩 응답 형식이 일치하지 않습니다.")
    vectors /= np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-8)
    return vectors, int(response.usage.total_tokens)


def filenames():
    return (co.CACHE / "cards.sqlite", co.CACHE / "embeddings.npy", co.CACHE / "index.json")


def connect_ro(db_path=None):
    path = db_path or filenames()[0]
    return closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True))


def read_cards_by_ids(ids):
    if not ids:
        return {}
    placeholders = ",".join("?" for _ in ids)
    with connect_ro() as db:
        rows = db.execute(f"SELECT id, payload FROM card WHERE id IN ({placeholders})", tuple(ids))
        return {card_id: json.loads(payload) for card_id, payload in rows}


def _public_card_copy(card):
    return {k: v for k, v in card.items() if k not in ("snapshot_url", "rdf_class", "key")}


def search_evidence(query="", *, view="", as_of="", limit=20):
    """Zero-API-cost local FTS5 search for inspecting the materialized evidence corpus."""
    db_path, _, manifest_path = filenames()
    if not db_path.is_file():
        return {"ready": False, "cards": [], "total_cards": 0, "views": [], "matched": 0, "datasets": 0}

    manifest = {}
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            manifest = {}

    cap = max(1, min(int(limit), 50))
    clean_query = co.public_text(query, 300)
    clean_view = view if view.startswith("sem_") and view[4:] in co.SPECS else ""

    with connect_ro(db_path) as db:
        view_counts = [
            (view_name, count)
            for view_name, count in db.execute(
                "SELECT json_extract(payload, '$.view') AS v, COUNT(*) FROM card GROUP BY v ORDER BY COUNT(*) DESC"
            )
            if view_name
        ]
        total_cards = sum(count for _, count in view_counts)

        where_clauses = []
        params = []
        if clean_view:
            where_clauses.append("json_extract(c.payload, '$.view') = ?")
            params.append(clean_view)
        if as_of:
            where_clauses.append(
                "json_extract(c.payload, '$.known_by') IS NOT NULL "
                "AND json_extract(c.payload, '$.known_by') != '' "
                "AND json_extract(c.payload, '$.known_by') <= ?"
            )
            params.append(as_of)

        if clean_query:
            words = terms(clean_query)[:40]
            fts_expr = " OR ".join(f'"{word}"' for word in words) or '""'
            extra_sql = (" AND " + " AND ".join(where_clauses)) if where_clauses else ""
            raw_rows = db.execute(
                "SELECT c.payload FROM lex JOIN card c ON c.idx = lex.rowid - 1 "
                f"WHERE lex MATCH ?{extra_sql} ORDER BY bm25(lex) LIMIT 400",
                (fts_expr, *params),
            ).fetchall()
        elif where_clauses:
            where_sql = " AND ".join(where_clauses)
            raw_rows = db.execute(
                f"SELECT c.payload FROM card c WHERE {where_sql} ORDER BY c.idx LIMIT 400",
                tuple(params),
            ).fetchall()
        else:
            # Show representative cards across diverse views when no filter is entered.
            raw_rows = db.execute(
                "SELECT payload FROM card WHERE idx % MAX(1, ? / 60) = 0 ORDER BY idx LIMIT 120",
                (max(total_cards, 1),),
            ).fetchall()

    matched_cards = []
    for (payload,) in raw_rows:
        card = json.loads(payload)
        if clean_view and card.get("view") != clean_view:
            continue
        if as_of and not eligible(card, as_of):
            continue
        matched_cards.append(_public_card_copy(card))

    return {
        "ready": True,
        "cards": matched_cards[:cap],
        "matched": len(matched_cards),
        "total_cards": total_cards,
        "datasets": manifest.get("datasets", 0),
        "views": view_counts,
    }


def ontology_summary():
    """Return non-sensitive aggregate validation stats if local ontology outputs exist."""
    summary = {"ready": co.ONTOLOGY.is_file()}
    val_path = co.ONTOLOGY.parent / "final_validation.json"
    if val_path.is_file():
        try:
            data = json.loads(val_path.read_text(encoding="utf-8"))
            summary.update({
                "triples": data.get("final_triples"),
                "classes": data.get("declared_project_classes"),
                "individuals": data.get("named_individuals"),
                "shacl_conforms": data.get("shacl_extension_conforms"),
                "datasets": (data.get("supplement") or {}).get("datasets"),
                "routes": (data.get("supplement") or {}).get("routes"),
                "tables": (data.get("supplement") or {}).get("tables"),
            })
        except (OSError, ValueError):
            pass

    prot_path = co.ONTOLOGY.parent / "protege_validation.json"
    if prot_path.is_file():
        try:
            pdata = json.loads(prot_path.read_text(encoding="utf-8"))
            owl_res = (pdata.get("results") or {}).get("finontoli_final.owl") or {}
            schema_res = (pdata.get("results") or {}).get("finontoli_final_schema.ttl") or {}
            summary.update({
                "owl_dl_violations": owl_res.get("violations"),
                "hermit_consistent": owl_res.get("consistent"),
                "unsatisfiable_classes": schema_res.get("unsatisfiable_named_classes"),
            })
        except (OSError, ValueError):
            pass
    return summary


def _build_sqlite_index(cards, target_path):
    with closing(sqlite3.connect(target_path)) as db:
        with db:
            db.executescript(
                "DROP TABLE IF EXISTS card;"
                "DROP TABLE IF EXISTS lex;"
                "CREATE TABLE card(idx INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, payload TEXT NOT NULL);"
                "CREATE VIRTUAL TABLE lex USING fts5(words);"
            )
            for idx, card in enumerate(cards):
                card["source_url"] = safe_url(card["source_url"])
                card.pop("snapshot_url", None)
                db.execute("INSERT INTO card VALUES (?, ?, ?)", (idx, card["id"], co.dump(card)))
                lex_text = " ".join(terms(f"{card['title']} {card['measured_subject']} {card['text']}"))
                db.execute("INSERT INTO lex(rowid, words) VALUES (?, ?)", (idx + 1, lex_text))


def _load_prior_embeddings(db_path, vec_path, manifest_path):
    if not (db_path.exists() and vec_path.exists() and manifest_path.exists()):
        return {}, None, {}
    old_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    old_vec = np.load(vec_path, mmap_mode="r", allow_pickle=False)
    old_rows = {}
    if old_manifest.get("embedding_model") == EMBED and old_vec.shape == (old_manifest.get("card_count"), DIM):
        with connect_ro(db_path) as prior:
            for idx, key, value in prior.execute("SELECT idx, id, payload FROM card"):
                old_rows[key] = (idx, embedding_text(json.loads(value)))
    return old_rows, old_vec, old_manifest


def prepare():
    """Explicit setup: build once, lock across processes, cache only under ignored data/."""
    directory = co.view_dir()
    missing = [name for name in co.SPECS if not (directory / f"sem_{name}.csv").is_file()]
    if missing:
        raise RuntimeError("근거 뷰 준비 중: " + ", ".join(missing))

    sha = co.fingerprint(directory)
    co.CACHE.mkdir(parents=True, exist_ok=True)
    db_path, vec_path, manifest_path = filenames()

    with (co.CACHE / "build.lock").open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if db_path.is_file() and vec_path.is_file() and manifest_path.is_file():
            existing = json.loads(manifest_path.read_text(encoding="utf-8"))
            if existing.get("fingerprint") == sha:
                return existing

        start = time.monotonic()
        cards = sorted(co.build_cards(directory), key=lambda c: c["id"])
        if not cards or len(cards) != len({c["id"] for c in cards}):
            raise RuntimeError("근거 식별자가 비어 있거나 중복됐습니다.")

        tmp_db = co.CACHE / f"{sha}.sqlite.tmp"
        _build_sqlite_index(cards, tmp_db)

        client = get_client()
        old_rows, old_vec, old_manifest = _load_prior_embeddings(db_path, vec_path, manifest_path)
        reused = sum(
            1
            for card in cards
            if card["id"] in old_rows and old_rows[card["id"]][1] == embedding_text(card)
        )

        # Batches are resumable; cached arrays contain derived features, never API keys.
        stage = co.CACHE / f"vec-{sha[:16]}"
        stage.mkdir(exist_ok=True)
        batch_size = 96

        def run_batch(offset_start):
            vec_file = stage / f"{offset_start}.npy"
            tok_file = stage / f"{offset_start}.tokens"
            if vec_file.is_file() and tok_file.is_file():
                return np.load(vec_file, allow_pickle=False), int(tok_file.read_text(encoding="utf-8"))

            batch_cards = cards[offset_start:offset_start + batch_size]
            matrix = np.empty((len(batch_cards), DIM), dtype=np.float32)
            todo = []
            for offset, card in enumerate(batch_cards):
                cached = old_rows.get(card["id"])
                text = embedding_text(card)
                if cached and cached[1] == text:
                    matrix[offset] = old_vec[cached[0]]
                else:
                    todo.append((offset, text))

            tokens_used = 0
            if todo:
                fresh, tokens_used = embed_batch(client, [text for _, text in todo])
                matrix[[idx for idx, _ in todo]] = fresh

            np.save(vec_file, matrix, allow_pickle=False)
            tok_file.write_text(str(tokens_used), encoding="utf-8")
            return matrix, tokens_used

        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(run_batch, range(0, len(cards), batch_size)))

        tmp_vec = co.CACHE / "embeddings.tmp.npy"
        np.save(tmp_vec, np.vstack([mat for mat, _ in results]), allow_pickle=False)
        incremental_tokens = sum(tok for _, tok in results)
        manifest = {
            "fingerprint": sha,
            "card_count": len(cards),
            "views": sorted({c["view"] for c in cards}),
            "method": "SQLite FTS5 BM25 + OpenAI dense RRF",
            "embedding_model": EMBED,
            "dimensions": DIM,
            "index_input_tokens": incremental_tokens + (old_manifest.get("index_input_tokens", 0) if reused else 0),
            "incremental_input_tokens": incremental_tokens,
            "reused_vectors": reused,
            "datasets": len({c["dataset_id"] for c in cards}),
            "source_files": len({c["source_file_id"] for c in cards}),
            "build_seconds": round(time.monotonic() - start, 3),
        }
        tmp_manifest = co.CACHE / "index.tmp"
        tmp_manifest.write_text(co.dump(manifest), encoding="utf-8")
        os.replace(tmp_db, db_path)
        os.replace(tmp_vec, vec_path)
        os.replace(tmp_manifest, manifest_path)
        return manifest


@lru_cache(maxsize=2)
def load_vectors(path, stamp):
    return np.load(path, mmap_mode="r", allow_pickle=False)


_queries = OrderedDict()
_query_lock = RLock()


def query_vector(text):
    with _query_lock:
        if text in _queries:
            _queries.move_to_end(text)
            return _queries[text], 0
        vector, tokens = embed_batch(get_client(), [text])
        _queries[text] = vector
        if len(_queries) > 256:
            _queries.popitem(last=False)
        return vector, tokens


@lru_cache(maxsize=2)
def graph_data(path, mtime):
    from rdflib import Graph, URIRef
    from rdflib.namespace import RDF, RDFS

    rdf_graph = Graph()
    rdf_graph.parse(path, format="turtle")

    id_base = NS + "id/"
    nodes = defaultdict(list)
    by_class = {}
    labels = {}
    edges = defaultdict(list)
    topic_theme = {}

    for subj, _, _ in rdf_graph.triples((None, RDF.type, None)):
        iri = str(subj)
        if not iri.startswith(id_base) or "/" not in iri[len(id_base):]:
            continue
        cls, key = iri[len(id_base):].split("/", 1)
        if iri in by_class:
            continue
        by_class[iri] = cls
        nodes[unquote(key)].append(iri)
        all_labels = list(rdf_graph.objects(subj, RDFS.label))
        preferred = next((val for val in all_labels if val.language == "ko"), all_labels[0] if all_labels else None)
        labels[iri] = str(preferred or unquote(key))[:130]

    for prop in ALLOWED_RDF_PREDICATES:
        for subj, _, obj in rdf_graph.triples((None, URIRef(NS + prop), None)):
            src, dst = str(subj), str(obj)
            if src in by_class and dst in by_class:
                edges[src].append((prop, dst))
            if prop == "topicRoutesDataset":
                topic_theme.setdefault(dst, []).append(src)

    # Survey aggregate IRIs are opaque generated hashes. Join the exact documented four-part source locator,
    # never a respondent or a fuzzy answer-label match; answer text can itself contain a pipe.
    for subj, _, val in rdf_graph.triples((None, URIRef(NS + "sourceLocator"), None)):
        iri = str(subj)
        if by_class.get(iri) != "SurveyObservation":
            continue
        parts = str(val).split(" | ", 3)
        if len(parts) == 4 and parts[0] in {"sem_survey_answer_distribution.csv", "sem_survey_choice_distribution.csv"}:
            nodes[f"{parts[0][:-4]}:{'|'.join(parts[1:])}"] = [iri]

    links = {}
    personas = defaultdict(list)
    for iri, cls in by_class.items():
        if cls == "PlanningEvidenceLink":
            edge_map = dict(edges[iri])
            topic_iri, dataset_iri = edge_map.get("routeTopic"), edge_map.get("routeDataset")
            if topic_iri and dataset_iri:
                links[topic_iri, dataset_iri] = iri
        elif cls == "PersonaArchetype":
            for pred, target in edges[iri]:
                if pred == "personaHasTopic":
                    personas[target].append(iri)

    return nodes, by_class, labels, edges, topic_theme, links, personas


def paths_for(card, graph, query_terms):
    nodes, classes, labels, edges, theme, links, personas = graph
    candidates = nodes.get(card["id"]) or nodes.get(card["key"], [])
    dataset = NS + "id/Dataset/" + quote(card["dataset_id"], safe="")
    intended = "ServiceImprovementCase" if card["view"] == "sem_service_improvements" else card["rdf_class"]
    roots = [
        node for node in candidates
        if classes.get(node) == intended and ("hasDataset", dataset) in edges.get(node, ())
    ]

    # A view row can be outside the ABox. Dataset routing is not direct evidence for it.
    chosen = []
    for node in roots:
        ordered = sorted(
            edges.get(node, ()),
            key=lambda item: (item[0] in {"hasDataset", "hasSourceFile"}, item[0], item[1]),
        )[:5]
        for pred, obj in ordered:
            chosen.append({
                "subject": labels[node],
                "predicate": pred,
                "object": labels[obj],
                "subject_iri": node,
                "object_iri": obj,
                "type": "provenance" if pred in {"hasSourceFile", "hasDataset"} else "asserted",
            })

    ranked_topics = sorted(
        theme.get(dataset, []),
        key=lambda iri: (-len(set(terms(labels[iri])) & query_terms), iri),
    )[:1]
    for topic in ranked_topics:
        for person in sorted(personas.get(topic, [])):
            if len(set(terms(labels[person])) & query_terms) >= 2:
                chosen.append({
                    "subject": labels[person],
                    "predicate": "personaHasTopic",
                    "object": labels[topic],
                    "subject_iri": person,
                    "object_iri": topic,
                    "type": "design_route_not_fact",
                })
                break
        link = links.get((topic, dataset))
        if link:
            chosen.append({
                "subject": labels[link],
                "predicate": "routeDataset",
                "object": labels.get(dataset, card["dataset_id"]),
                "subject_iri": link,
                "object_iri": dataset,
                "type": "design_route_not_fact",
            })
        chosen.append({
            "subject": labels[topic],
            "predicate": "topicRoutesDataset",
            "object": labels.get(dataset, card["dataset_id"]),
            "subject_iri": topic,
            "object_iri": dataset,
            "type": "design_route_not_fact",
        })

    table = NS + "id/EvidenceTable/" + TABLES.get(card["view"][4:], "")
    if ("datasetBackedByTable", table) in edges.get(dataset, ()):
        chosen.append({
            "subject": labels[dataset],
            "predicate": "datasetBackedByTable",
            "object": labels[table],
            "subject_iri": dataset,
            "object_iri": table,
            "type": "table_lineage_not_fact",
        })
    return chosen


def eligible(card, as_of):
    # Unknown or later-public information is not usable for an as-of question.
    return bool(card.get("known_by") and card["known_by"] <= as_of)


def retrieve(req, *, k=K):
    begin = time.monotonic()
    db_path, vec_path, manifest_path = filenames()
    if not all(p.is_file() for p in (db_path, vec_path, manifest_path)):
        raise RuntimeError("검색 인덱스가 준비되지 않았습니다. python -m finontoli.index 명령을 먼저 실행하세요.")
    if not co.ONTOLOGY.is_file():
        raise RuntimeError("최종 온톨로지가 아직 준비되지 않았습니다.")

    query_fields = (
        "target_institution",
        "target_product",
        "current_service",
        "change_hypothesis",
        "need",
        "persona",
    )
    query = " ".join(req.get(field, "") for field in query_fields).strip()[:2600]
    words = terms(query)[:100]
    pool_limit = 100

    vector, query_tokens = query_vector(query)
    matrix = load_vectors(str(vec_path), vec_path.stat().st_mtime_ns)
    dense = np.argsort(-(matrix @ vector[0]), kind="stable")[:pool_limit].tolist()

    fts_query = " OR ".join(f'"{word}"' for word in words) or '""'
    with connect_ro(db_path) as db:
        lexical = [
            row[0] - 1
            for row in db.execute(
                "SELECT rowid FROM lex WHERE lex MATCH ? ORDER BY bm25(lex) LIMIT ?",
                (fts_query, pool_limit),
            )
        ]
        rank = defaultdict(float)
        for found in (dense, lexical):
            for pos, idx in enumerate(found):
                rank[idx] += 1 / (60 + pos + 1)

        candidate_indices = sorted(rank)
        if candidate_indices:
            placeholders = ",".join("?" for _ in candidate_indices)
            loaded = {
                idx: json.loads(payload)
                for idx, payload in db.execute(
                    f"SELECT idx, payload FROM card WHERE idx IN ({placeholders})",
                    candidate_indices,
                )
            }
        else:
            loaded = {}

    choices = [idx for idx in candidate_indices if eligible(loaded[idx], req["as_of"])]
    query_terms = set(words)
    target_inst = req.get("target_institution", "")
    target_prod = req.get("target_product", "")

    for idx in choices:
        card = loaded[idx]
        if target_inst and target_inst in card["measured_subject"]:
            rank[idx] += 0.024
        if target_prod and target_prod == card["product_name"]:
            rank[idx] += 0.042
        if card["product_name"] and card["product_name"] in query:
            rank[idx] += 0.036

    gd = graph_data(str(co.ONTOLOGY), co.ONTOLOGY.stat().st_mtime_ns)
    path_map = {}
    for idx in choices:
        card = loaded[idx]
        paths = paths_for(card, gd, query_terms)
        path_map[idx] = paths
        # Scope alignment and explicit product bindings only. Never equate a survey respondent with a persona.
        for path in paths:
            if path["type"] == "asserted":
                if (path["subject"] and path["subject"] in query) or (
                    path["object"] and path["object"] in query
                ):
                    rank[idx] += 0.009
                if path["predicate"] == "surveyScope" and any(w in query for w in ("설문", "만족")):
                    rank[idx] += 0.005
            elif path["type"] == "design_route_not_fact":
                rank[idx] += min(len(query_terms & set(terms(path["subject"]))), 3) * 0.001

    chosen = []
    group_counts = defaultdict(int)
    per_group_cap = max(2, k // 3)
    for idx in sorted(choices, key=lambda item: (-rank[item], item)):
        card = loaded[idx]
        group = (card["view"], card["product_id"] or card["dataset_id"])
        if group_counts[group] >= per_group_cap:
            continue
        chosen.append(idx)
        group_counts[group] += 1
        if len(chosen) == k:
            break

    # Interleave evidence cards so a high-degree product cannot exhaust every trace slot.
    longest = max((len(path_map.get(idx, [])) for idx in chosen), default=0)
    interleaved_paths = [
        dict(path_map[idx][pos], card_id=loaded[idx]["id"])
        for pos in range(longest)
        for idx in chosen
        if pos < len(path_map.get(idx, []))
    ][:45]

    stats = {
        "candidate_count": len(candidate_indices),
        "asof_excluded": len(candidate_indices) - len(choices),
        "retrieval_seconds": round(time.monotonic() - begin, 4),
        "embedding_input_tokens": query_tokens,
        "query_embedding_model": EMBED,
    }
    return [loaded[idx] for idx in chosen], interleaved_paths, stats
