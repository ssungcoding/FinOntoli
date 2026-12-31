# FinOntoli | 핀온토리

**기존 [온토리(Ontory)](https://github.com/ssungcoding/2026-farmthon)의 온톨로지 기반 에이전트를 금융 서비스 기획으로 확장한 프로젝트입니다.**

> **Ontology-driven Financial Service Planning Agent**
>
> 공개 금융 데이터로 고객 문제를 발견하고, 근거가 있는 서비스 기획안을 만들고, 독립 검증으로 확인합니다.

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![LangGraph 1.3.6](https://img.shields.io/badge/LangGraph-1.3.6-1C3C3C)
![OWL 2 DL](https://img.shields.io/badge/Ontology-OWL%202%20DL-674EA7)
![GPT Luna](https://img.shields.io/badge/LLM-GPT%20Luna-16835B)

## 01 · 무엇을 할 수 있나요?

| 기획 모드 | 사용자의 입력 | 결과 |
|---|---|---|
| **신규 서비스 기획** | 가상 고객 페르소나와 금융 니즈 | 근거 기반 서비스 대안, 선정안, 검증 계획 |
| **기존 서비스 개선** | 현행 서비스와 변경 가설 | 유지해야 할 조건, 변경 기능, 대안 비교 |
| **기획 기회 자동 탐색** | 관심 분야·기관(선택) | 공개 신호에 기반한 가상 페르소나, 서비스 기획서(.md), 검증안 |

특정 은행은 해당 은행의 상품 공시와 독립적인 직접 서비스 근거가 함께 확인될 때만 **실험 적용 후보**로 제시합니다. 자동 탐색은 공개 관측의 최근성·출처 범위를 이용한 우선 검토 기능이며, 실시간 시장 동향이나 수요 증가의 예측이 아닙니다.

## 02 · 어떻게 작동하나요?

```mermaid
flowchart TD
    A["공개 금융 데이터"] --> B["MD / CSV 표준화"]
    B --> C["Data Modeling · Semantic Model"]
    C --> D["Protégé EN · RDF/OWL 온톨로지"]
    C --> E["BM25 · Dense · RRF 인덱스"]
    U["페르소나 / 개선 가설 / 관심 주제"] --> V["입력·기준일 확인"]
    V --> R["근거 신호 탐색 · 검색"]
    D --> R
    E --> R
    R --> P["GPT Luna 서비스 기획"]
    P --> Q{"LangGraph 독립 검증"}
    Q -->|통과| F["검증된 기획안 · 출처 · 실험 계획"]
    Q -->|오류 또는 부족| H["확인 불가 문구 제거 · 보류"]
    H --> F
```

- **Ontology retrieval** — 실제 RDF 관계로 근거를 재정렬하고 탐색 경로를 표시합니다. 경로 자체를 금융 사실로 간주하지 않습니다.
- **Independent verifier** — 원문 식별자, 값, 기관, 기간, 단위, 분모를 독립적으로 대조하고 별도 의미 검토 후 LangGraph 조건 분기로 통과·수정·보류를 결정합니다.
- **Evidence-first output** — 확인된 사실과 가설을 구분하고 근거 출처, 적용 범위, 해석 한계, 실험 KPI를 표시합니다.

## 03 · 데이터와 온톨로지

| 로컬 검증 스냅샷 | 규모 |
|---|---:|
| 원천 데이터셋 | 65개 |
| 시맨틱 모델 | 49개 뷰 / 166,859행(뷰 합계, 중복 포함) |
| 실제 검색 인덱스 | 17,076개 근거 카드 / 24개 뷰 |
| 최종 온톨로지 | 44개 명명 클래스 / 18,620개 명명 개체 |
| RDF 그래프 | 316,962개 트리플 |

모든 근거 카드의 원문 행, 출처 SHA-256, 위치, 노출 값을 대조했습니다. 판매중단 생애주기 자료는 전체 행이 아닌 온톨로지에서 검증된 100개 표본을 사용합니다. 원자료가 없는 사실은 임의로 채우지 않습니다.

## 04 · 검증 결과

**동결된 2×2 비교 평가:** 별도 과제 30개 × 4개 조건, GPT Luna 동일 모델, **120/120개 실측 출력 및 자동 평가 완료**, 실행 실패 0개.

| 조건 | 원평가 원문 지지율 | 단위 민감도 지지율¹ | 필수 사실 회수율² | 처리시간 P50 |
|---|---:|---:|---:|---:|
| B1-R0 · 하이브리드 | 77.72% | 91.78% | 43.33% | 11.06초 |
| B1-R1 · 하이브리드 + 검토 | 75.22% | 94.89% | 50.00% | 12.45초 |
| O-R0 · 온톨로지 | 72.06% | 88.83% | 46.67% | 10.76초 |
| O-R1 · 온톨로지 + 검토 | 74.75% | 93.55% | 45.00% | 12.21초 |

사전에 정한 **O-R1 − B1-R1** 원문 지지율 차이는 **−0.47%p** (95% 짝지은 부트스트랩 CI −13.44~+13.89%p)로 온톨로지 조건의 우위를 확인하지 못했습니다.

¹ 필드별 단위 판정 불일치를 발견하여 원래 결과를 보존한 별도 사후 민감도 분석을 수행했습니다. 재호출 없이 90개 참조 판정이 바뀌었고 같은 비교 결과는 −1.34%p (95% CI −9.81~+7.86%p)였습니다.
² 필수 사실 회수율과 처리시간은 원평가 값입니다.

이 평가는 독립 원문 대조와 조건 블라인드 **자동** 의미 평가이며 사람 전문가 평가 및 실사용 성과는 미측정입니다. 새 LangGraph 독립 검증·자동 탐색 기능은 평가 이후에 추가했으며, 위 수치가 새 기능의 효과를 입증하지 않습니다. 로컬 통합·회귀 검증은 63개 테스트와 5개 서브테스트를 통과했습니다.

## 05 · 실행 및 재현

Python 표준 HTTP 서버 · HTML/CSS · SQLite FTS5 · NumPy · RDFLib · OWL/SHACL · Protégé/HermiT · LangGraph · GPT Luna (`gpt-6-luna`) · `text-embedding-3-small` · 선택적 LangSmith 집계 지표.

권한이 있는 로컬 데이터와 API 키가 필요합니다. 상세 경로와 평가 절차는 [실행 가이드](docs/setup.md), 온톨로지 구축·검증은 [온톨로지 문서](docs/ontology.md)를 참고하세요.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
test -f .env || cp .env.example .env
# .env에 API 키 입력, 안내에 따라 권한이 있는 원천 데이터 준비
python scripts/build_final_ontology.py
python -m finontoli.index
python app.py --port 8501
```

[기획 작업실](http://127.0.0.1:8501/) · [자동 탐색](http://127.0.0.1:8501/discover) · [비교 평가](http://127.0.0.1:8501/evaluation)

```bash
python -m pytest -q
python -m unittest evaluation.test_scoring
```

인덱스 구축과 모델 호출에는 API 사용료가 발생할 수 있습니다. LangSmith는 선택적인 집계 지표만 전송하며 LangGraph의 전체 상태 자동 추적은 비활성화합니다.

## 06 · 데이터 접근 및 이용

**코드만 공개합니다.** 원자료, 시맨틱 CSV, OWL/TTL 온톨로지, 검색 인덱스, 평가 정답·실측 파일, 생성 결과 및 API 키는 Git에서 제외합니다.

데이터 활용 요청은 [shkim.work01@gmail.com](mailto:shkim.work01@gmail.com)으로 문의해 주세요. 제공·이용 범위는 별도 협의합니다.

FinOntoli는 금융 서비스 전략의 근거 탐색·기획 도구이며 가입·투자 추천, 법적 적합성 판단 또는 실제 서비스 효과의 검증을 대신하지 않습니다.
