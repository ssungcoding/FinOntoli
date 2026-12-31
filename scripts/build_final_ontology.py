"""Build a private, additive FinOntoli ontology from the frozen source snapshot.

Input files live in data/ontology/inputs. No network access, secrets or cloud API.
Usage: python scripts/build_final_ontology.py [--inputs PATH] [--out PATH]
Run verify_protege.py separately for the official distribution's OWL 2 DL/HermiT checks.
"""
import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from pyshacl import validate
from rdflib import Graph, Namespace, Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS, XSD

FIN = Namespace("https://finontoli.org/ontology/")
FULL = "02_finontoli_ontology_full.ttl"
SCHEMA = "01_finontoli_ontology_schema.ttl"
BRIDGE = "semantic_dataset_topic_bridge.csv"
CONTRACT = "model_contract.csv"
INVENTORY = "01_dataset_inventory.csv"
QUERIES = "03_sample_sparql_queries.rq"
CHECKSUMS = {
    FULL: "3b9238df9de94897cbfff0b86ffb7d653e1f6eb9b500d9817465f9e6c41576e8",
    SCHEMA: "6d077bf39ae78b4d9401e830abd69cef95ca804eba04400ff0387a0d6d1c5ca0",
    BRIDGE: "032b7d9e7f98894b88768c37618ae003c51e06e32b223935db074a1a1d113da5",
    CONTRACT: "a473511663c1095f2bbae81adc65d1febaf859efe2bc5fafccee916957d4ceb8",
    INVENTORY: "b8696e03255431489de84a39c9df8397c1ff23ecdce7dce9e7b691e173d7348b",
    QUERIES: "ec61ec45e178c360ca219642b585466ad5b38f66531d33b2a9d866f7491fda1f",
}
ROOT = Path(__file__).resolve().parents[1]
SHAPES = """
@prefix f: <https://finontoli.org/ontology/> .
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
f:RouteCheck a sh:NodeShape; sh:targetClass f:PlanningEvidenceLink;
  sh:property [sh:path f:sourceIdentifier; sh:minCount 1; sh:maxCount 1];
  sh:property [sh:path f:routeType; sh:hasValue "DESIGN_ROUTING_ONLY"^^xsd:string; sh:maxCount 1];
  sh:property [sh:path f:routeTopic; sh:class f:PlanningTopic; sh:minCount 1; sh:maxCount 1];
  sh:property [sh:path f:routeDataset; sh:class f:Dataset; sh:minCount 1; sh:maxCount 1];
  sh:property [sh:path f:sourceLocator; sh:minCount 1; sh:maxCount 1].
f:TableCheck a sh:NodeShape; sh:targetClass f:EvidenceTable;
  sh:property [sh:path f:sourceIdentifier; sh:minCount 1; sh:maxCount 1];
  sh:property [sh:path f:tableGrain; sh:minCount 1; sh:maxCount 1; sh:minLength 1];
  sh:property [sh:path f:tablePrimaryKey; sh:minCount 1; sh:maxCount 1; sh:minLength 1];
  sh:property [sh:path f:tableRowCount; sh:minCount 1; sh:maxCount 1; sh:datatype xsd:integer; sh:minInclusive 0];
  sh:property [sh:path f:sourceLocator; sh:minCount 1; sh:maxCount 1].
f:TableRoutingCheck a sh:NodeShape; sh:targetSubjectsOf f:datasetBackedByTable; sh:class f:Dataset;
  sh:property [sh:path f:datasetBackedByTable; sh:class f:EvidenceTable; sh:minCount 1].
"""


def require(ok, why):
    if not ok:
        raise ValueError(why)


def digest(path):
    with path.open("rb") as f:
        h = hashlib.sha256()
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def node(cl, key):
    require(re.fullmatch(r"[A-Za-z0-9_-]+", key), "Unsafe or missing stable identifier")
    return FIN[f"id/{cl}/{key}"]


def st(s):
    return Literal(s, datatype=XSD.string)


def named_class_count(g):
    return sum(isinstance(c, URIRef) and str(c).startswith(str(FIN)) for c in g.subjects(RDF.type, OWL.Class))


def supplement_schema():
    g = Graph()
    g.bind("fin", FIN)

    def declare(name, kind, label_en, label_ko, desc, domain, range_):
        u = FIN[name]
        for p, o in [(RDF.type, kind), (RDFS.label, Literal(label_en, lang="en")),
                     (RDFS.label, Literal(label_ko, lang="ko")), (RDFS.comment, Literal(desc, lang="en"))]:
            g.add((u, p, o))
        if kind == OWL.Class:
            g.add((u, RDFS.subClassOf, domain))
        else:
            g.add((u, RDFS.domain, domain))
            g.add((u, RDFS.range, range_))

    declare("PlanningEvidenceLink", OWL.Class, "Evidence discovery route", "기획 근거 탐색 경로",
            "A row routing a topic to a dataset for discovery only, never a finding.", FIN.PlanningConcept, None)
    declare("EvidenceTable", OWL.Class, "Modeled evidence table", "관계형 근거 테이블",
            "Catalog entry for a modeled table. Counts are modeled rows, not unique people or outcomes.", OWL.Thing, None)
    for name, en, ko, dom, ran, desc in [
        ("routeDataset","routed dataset","탐색 대상 데이터셋",FIN.PlanningEvidenceLink,FIN.Dataset,"Exact target of an explicit routing row."),
        ("routeTopic","route topic","탐색 주제",FIN.PlanningEvidenceLink,FIN.PlanningTopic,"Topic specified on this routing row."),
        ("datasetBackedByTable","represented in table","관련 행이 있는 테이블",FIN.Dataset,FIN.EvidenceTable,"The dataset inventory explicitly reports rows in this table; not every row belongs to the dataset."),
    ]:
        declare(name, OWL.ObjectProperty, en, ko, desc, dom, ran)
    for name, en, ko, ran in [
        ("tableGrain","table grain","테이블 행의 의미",XSD.string),
        ("tablePrimaryKey","table primary key","테이블 기본키",XSD.string),
        ("tableRowCount","modeled row count","모델링된 행 수",XSD.integer),
    ]:
        declare(name, OWL.DatatypeProperty, en, ko, "Snapshot metadata from the modeled table contract.", FIN.EvidenceTable, ran)
    return g


def build(inputs, out):
    require(__debug__, "Run without -O")
    for name, sha in CHECKSUMS.items():
        require(digest(inputs / name) == sha, f"Wrong source checksum: {name}. Deliberately revise snapshot contract if needed.")
    schema_ext = supplement_schema()
    delta = Graph()
    delta += schema_ext
    base = Graph().parse(inputs / FULL, format="turtle")
    require(len(base) == 315187 and named_class_count(base) == 42, "Unexpected EN base")
    actual_routes = set()
    for r in rows(inputs / BRIDGE):
        d, t = r["dataset_id"], r["topic_id"]
        ds, topic = node("Dataset", d), node("PlanningTopic", t)
        require((topic, FIN.topicRoutesDataset, ds) in base, "Route not present in EN")
        require(r["route_type"] == "DESIGN_ROUTING_ONLY" and (topic, ds) not in actual_routes, "Duplicate or wrongly scoped route")
        actual_routes.add((topic, ds))
        key = f"{d}-{t}"
        subj = node("PlanningEvidenceLink", key)
        for p, o in [(RDF.type, OWL.NamedIndividual), (RDF.type, FIN.PlanningEvidenceLink),
                     (FIN.sourceIdentifier, st(key)), (FIN.routeType, st(r["route_type"])),
                     (FIN.routeTopic, topic), (FIN.routeDataset, ds),
                     (FIN.sourceLocator, st(f"{BRIDGE}#dataset_id={d}&topic_id={t}"))]:
            delta.add((subj, p, o))
    require(actual_routes == set(base.subject_objects(FIN.topicRoutesDataset)) and len(actual_routes) == 170, "Coverage mismatch")

    tables = set()
    for r in rows(inputs / CONTRACT):
        name = r["table"]
        require(name not in tables and r["grain"] and r["primary_key"] and int(r["rows"]) >= 0, "Invalid table contract")
        tables.add(name)
        subj = node("EvidenceTable", name)
        for p, o in [(RDF.type, OWL.NamedIndividual), (RDF.type, FIN.EvidenceTable),
                     (FIN.sourceIdentifier, st(name)), (RDFS.label, Literal(name)),
                     (FIN.tableGrain, st(r["grain"])), (FIN.tablePrimaryKey, st(r["primary_key"])),
                     (FIN.tableRowCount, Literal(int(r["rows"]), datatype=XSD.integer)),
                     (FIN.sourceLocator, st(f"{CONTRACT}#table={name}"))]:
            delta.add((subj, p, o))
    ds_source, mapping = set(), set()
    for r in rows(inputs / INVENTORY):
        d = r["dataset_id"]
        ds = node("Dataset", d)
        require((ds, RDF.type, FIN.Dataset) in base and ds not in ds_source, "Unexpected or duplicate dataset")
        ds_source.add(ds)
        for item in r["relation_rows_by_dataset"].split("|"):
            name, count = item.strip().split("=")
            require(name in tables and int(count)>0 and (d,name) not in mapping, "Invalid source/table relation")
            mapping.add((d,name))
            delta.add((ds, FIN.datasetBackedByTable, node("EvidenceTable", name)))
    require(len(tables)==45 and len(ds_source)==65 and len(mapping)==179 and len({t for _,t in mapping})==42, "Unreconciled routing metadata")
    require(not any(triple in base for triple in delta), "Non-additive extension")
    target_n = len(base) + len(delta)
    # Keep the original bytes, lexical forms, declared equivalences and blank nodes.
    # The extension contains no blank nodes, imports, inferred links, or identity assertions.
    schema_raw = (inputs / SCHEMA).read_bytes() + b"\n" + schema_ext.serialize(format="nt", encoding="utf-8")
    suffix = "".join(line + "\n" for line in sorted(delta.serialize(format="nt").splitlines()) if line).encode("utf-8")
    output = inputs / FULL
    stage_ttl = out / "finontoli_final.ttl"
    stage_ttl.write_bytes(output.read_bytes() + b"\n" + suffix)
    (out / "finontoli_final_schema.ttl").write_bytes(schema_raw)
    del base
    final = Graph().parse(stage_ttl, format="turtle")
    require(len(final)==target_n, "RDF serialization lost or duplicated triples")
    num_ind = len(set(final.subjects(RDF.type, OWL.NamedIndividual)))
    require(named_class_count(final)==44 and num_ind==18620, "Final ontology totals mismatch")
    conforms, _, report = validate(final, shacl_graph=Graph().parse(data=SHAPES,format="turtle"), inference="none", inplace=True)
    require(conforms, str(report))
    (out / "finontoli_extension_shapes.ttl").write_text(SHAPES, encoding="utf-8")
    # Run the shipped EN questions on the finished graph, then two new multi-hop questions.
    expected = [20,5,10,9,109,20,20,20,8]
    suite = re.split(r"(?m)(?=^# Q\d+ )", (inputs/QUERIES).read_text(encoding="utf-8"))
    queries = [q for q in suite if q.strip()]
    require(len(queries)==len(expected), "Invalid source competency suite")
    query_counts = {}
    for i, (query, target) in enumerate(zip(queries,expected), 1):
        n = sum(1 for _ in final.query(query))
        query_counts[f"Q{i}"] = n
        require(n==target, f"Source competency query Q{i} returned {n}, expected {target}")
    for name, q, target in [
        ("reified_route_with_original_edge", "SELECT DISTINCT ?r WHERE { ?r a fin:PlanningEvidenceLink; fin:routeTopic ?topic; fin:routeDataset ?d. ?topic fin:topicRoutesDataset ?d }",170),
        ("dataset_to_documented_table", "SELECT DISTINCT ?d ?t WHERE { ?d a fin:Dataset; fin:datasetBackedByTable ?t. ?t a fin:EvidenceTable; fin:tableGrain ?g; fin:sourceLocator ?l }",179),
    ]:
        n = sum(1 for _ in final.query("PREFIX fin: <"+str(FIN)+"> "+q))
        query_counts[name] = n
        require(n==target,f"New competency query failed: {name}={n}")
    final.serialize(out / "finontoli_final.owl", format="xml")
    summary = dict(namespace=str(FIN), base_triples=315187, additive_triples=len(delta),
                   final_triples=len(final), declared_project_classes=named_class_count(final),
                   named_individuals=num_ind, object_properties=len(set(final.subjects(RDF.type, OWL.ObjectProperty))),
                   datatype_properties=len(set(final.subjects(RDF.type, OWL.DatatypeProperty))),
                   supplement={"routes":170,"tables":45,"source_table_edges":179,"datasets":65,"directly_routed_tables":42},
                   original_turtle_preserved_as_byte_prefix=True, shacl_extension_conforms=bool(conforms),
                   scope="SHACL targets extension nodes and table endpoints, not proof of financial or legal validity.",
                   sparql_query_result_rows=query_counts, input_sha256=CHECKSUMS,
                   output_sha256={p.name:digest(p) for p in out.iterdir() if p.is_file()})
    (out / "final_validation.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs",type=Path,default=ROOT/"data/ontology/inputs")
    parser.add_argument("--out",type=Path,default=ROOT/"data/ontology")
    args = parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix=".build-",dir=args.out) as temp:
        stage = Path(temp)
        summary = build(args.inputs,stage)
        for p in sorted(stage.iterdir(),key=lambda p:p.name=="final_validation.json"):
            p.replace(args.out / p.name)
    print(f"{summary['final_triples']} triples, {summary['named_individuals']} individuals; SHACL + 11 competency queries PASS")


if __name__ == "__main__":
    main()

