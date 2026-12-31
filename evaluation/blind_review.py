"""Build two *empty* independent reviewer forms for authorized/local evaluation only."""
import csv,json,random,secrets
from pathlib import Path
from .run import E,RES,objects,paths
from .scoring import ARMS,SEED,read,write

RUBRIC="1 무관/실현 어려움 · 2 근거·목표·구현 부족 · 3 기본 연결이 있고 구현 가능 · 4 근거·제약·기능과 실험 연결 · 5 한계와 대안·반례·측정계획까지 확인"
def export():
    tasks,_=objects();td={t["id"]:t for t in tasks if t["split"]=="heldout"};packets=[];keys={}
    for case,t in td.items():
        for arm in ARMS:
            path=paths(t,arm)[0]
            if not path.exists():continue
            result=read(path)["answer"];token=secrets.token_hex(6)
            keys[token]=[case,arm]
            fields=("decision","summary","atomic_claims","alternatives","selected","selection_reason","experiment","limitations","abstention_reason")
            cited={e for a in result["atomic_claims"] for e in a.get("evidence_ids",[])}
            evidence=[{k:c.get(k) for k in ("id","source_url","locator","scope","title","measured_subject","observed_at","unit","denominator")} for c in result["evidence_cards"] if c["id"] in cited]
            packets.append({"blind_id":token,"case_id":case,"input":t["input"],"answer":{k:result.get(k) for k in fields},"cited_evidence":sorted(evidence,key=lambda c:c["id"])})
    if len(packets)!=120:raise ValueError("export only the complete held-out set")
    dest=RES/"human_review"
    if dest.exists():raise ValueError("existing blind review packet not replaced")
    write(dest/"coordinator_only_mapping.json",keys)
    for i in (1,2):
        p=list(packets);random.Random(SEED+i).shuffle(p);fp=dest/("reviewer_"+str(i));write(fp/"blinded_answers.json",p)
        with (fp/"unscored.csv").open("w",newline="",encoding="utf-8-sig") as f:
            w=csv.writer(f);w.writerow(["blind_id","persona_fit_1_5","feasibility_1_5","differentiation_1_5","experiment_1_5","source_support_after_check","reason","review_and_edit_seconds"]);w.writerows([[r["blind_id"]]+[""]*7 for r in p])
        (fp/"instructions.txt").write_text("각 항목을 독립 채점하세요. "+RUBRIC+"\n원문을 검토한 뒤 근거 불일치를 기록하고, 검수·최종 수정에 직접 걸린 시간만 적으세요. 모델 처리시간은 대입하지 않습니다. 또 다른 평가자와 합의하기 전에 이 파일의 원점수를 보존합니다.\n",encoding="utf-8")
    print("Two empty forms generated. Human ratings are NOT measured.")
if __name__=="__main__":export()
