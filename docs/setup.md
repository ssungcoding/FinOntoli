# FinOntoli 실행 및 재현

## 1. 로컬 환경

Python 3.12에서 실행합니다. 저장소 루트에서 다음을 수행합니다.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
test -f .env || cp .env.example .env
```

로컬 `.env` 파일의 `OPENAI_API_KEY`에 본인 키를 설정합니다. 모델은 `gpt-6-luna`, 임베딩은 `text-embedding-3-small`로 구현되어 있으며 해당 API 접근 권한이 필요합니다. 다른 모델이나 예시 결과로 자동 대체하지 않습니다. 구축·검색·생성·평가 호출에는 API 사용료가 발생할 수 있습니다.

## 2. 권한이 있는 데이터 준비

이 공개 저장소에는 데이터가 포함되어 있지 않습니다. 사용 권한이 있는 기존 FinOntoli 작업 데이터에서 다음 구조로 자료를 놓습니다. 다른 수집 시점의 파일을 섞어서는 안 됩니다.

```text
FinOntoli/
├── .env                         # 개인 API 키 (Git 제외)
├── data/                        # 전부 Git 제외
│   ├── semantic_model_EN/
│   │   ├── 00_semantic_spec/     # 필드 정의 및 검증 manifest
│   │   ├── 01_semantic_views/    # 원본 이름을 유지한 sem_*.csv
│   │   ├── 02_sql_views/
│   │   └── 03_scripts/
│   ├── ontology/
│   │   ├── inputs/              # 권한이 있는 EN 모델 및 계약 파일
│   │   ├── finontoli_final.ttl  # 아래 구축 단계에서 생성
│   │   └── finontoli_final.owl
│   └── runtime/                 # 아래 인덱스 구축 단계에서 생성
│       ├── cards.sqlite
│       ├── embeddings.npy
│       └── index.json
└── outputs/                    # 평가용 입력·결과 등 로컬 산출물
    └── evaluation/
        ├── cases.json
        └── gold.json
```

표준화 명세·원본 뷰·관계형/시맨틱 모델 구조를 보존합니다. 검색 시스템은 공개 사실로 인용 가능한 뷰를 근거 카드로 선별하며, 원본 응답자별 레코드는 검색 인덱스에 넣지 않습니다. 전체 모델의 뷰 수/행 수와 인덱스의 카드 수는 같은 지표가 아닙니다. 한 검증 스냅샷에선 시맨틱 뷰 49개(166,859행, 여러 뷰 간 중복 포함), 카드 17,076개(24개 뷰에서 선별, 65개 데이터셋·115개 출처 파일)를 사용했습니다. 보호상품 판매중단 자료는 전체 행이 아닌 온톨로지의 검증된 100개 생애주기 표본을 사용합니다.

현재 코드가 사용하는 뷰는 다음과 같이 확인할 수 있습니다.

```bash
python -c 'from finontoli.corpus import SPECS; print("\n".join("sem_"+k+".csv" for k in SPECS))'
```

## 3. 최종 온톨로지 구축

[온톨로지 문서](ontology.md)에 명시된 입력 파일을 `data/ontology/inputs/`에 준비합니다. 빌더는 고정된 원본 파일 식별 및 SHA-256을 검사하고 EN Protégé 모델에 검증 가능한 라우팅·테이블 연결만 보강합니다.

```bash
python scripts/build_final_ontology.py
```

OWL 2 DL 검증 및 HermiT 검증은 별도 JDK와 공식 Protégé 플랫폼 독립 배포 ZIP이 필요합니다. 정확한 ZIP 버전, 위치 및 검증 단계는 온톨로지 문서에 있습니다.

```bash
python scripts/verify_protege.py
```

온톨로지의 일관성 검사 결과는 법적·금융적 판단의 정확성이나 경제적 효과를 입증하지 않습니다.

## 4. 검색 인덱스 구축 및 로컬 실행

```bash
python -m finontoli.index
python app.py --port 8501
```

인덱스 빌더는 동일한 원천 뷰의 SHA-256 기반 지문을 사용하여 로컬 인덱스를 재사용합니다. 처음 구축하거나 원천/카드 규칙을 변경한 경우 실제 임베딩 API를 호출합니다. 검색은 SQLite FTS5 BM25, dense 벡터 검색 및 RRF로 구성됩니다. 온톨로지 조건은 동일 후보군에서 실제 RDF 경로를 이용해 재정렬합니다. 기준일까지 확인 가능한 근거만 사용하고 인용하는 값에는 원문 식별자와 범위를 연결합니다.

- 기획 작업실: `http://127.0.0.1:8501/`
- 기획 기회 자동 탐색: `http://127.0.0.1:8501/discover`
- 로컬 근거 탐색기 (무비용 FTS5): `http://127.0.0.1:8501/evidence`
- 이용 안내: `http://127.0.0.1:8501/method`
- 연결 확인: `http://127.0.0.1:8501/health`

UI와 API 어댑터는 Python으로 구현했습니다. 로컬 서버는 루프백에만 바인딩합니다. 브라우저에서 폼을 제출하면 LangGraph 노드별 진행 상태를 실시간으로 표시하고 완료 시 결과 화면으로 이동합니다(JS 비활성 환경에서는 기존 동기 303 리다이렉트로 동작). 기획 결과는 서버 메모리에 제한된 시간만 보관하며, 신규·개선·자동탐색 모든 모드에서 Markdown과 PDF 기획서를 내려받을 수 있습니다. 운영 환경에 외부 공개하기 위한 인증·확장성·접근 통제는 별도로 설계해야 합니다.

### 상호작용 기획·자동 탐색 오케스트레이션

브라우저 기획 요청은 실제 LangGraph `StateGraph`로 실행합니다. 입력 검증 → 공개 신호/근거 탐색 → GPT Luna 기획 → 독립 검증의 노드가 있으며, 검증 결과에 따라 최종 정리 또는 근거가 부족한 문구 제거·보류 경로로 분기합니다. 독립 검증은 검색 카드의 실제 로컬 행을 읽어 원문·기관·값·단위·분모·기간을 대조하고, 적격한 생성 결과에 대해 별도 의미 검토 API 요청을 수행합니다. 근거가 전혀 없으면 모델 호출 없이 보류합니다. 별도 의미 검토에도 API 사용료가 발생할 수 있습니다. [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/use-graph-api)를 따릅니다.

기획 기회 자동 탐색은 관심 주제/은행명 입력을 생략할 수 있습니다. 기준일 내 확인된 공개 조사, 서비스 공지, 개선·의견 사례 신호를 RDF로 등록된 주제에 연결합니다. 출처별 건수 편향을 줄이기 위해 데이터셋별 하나의 후보를 선택하고 최근성과 출처 범위로 우선 검토 주제를 정합니다. 선택된 주제의 가상 페르소나와 제안 기능을 기획서에 담되 실제 수요 증가·시간 변화·시장 순위로 해석하지 않습니다. 동일 범위의 비교 가능한 시계열이 없으면 실시간 추세나 효과를 추론하지 않습니다. 특정 은행을 추천하려면 그 은행의 상품/채널 공시와 독립 직접 서비스 관측이 모두 필요하며 없으면 업권 공통 적용 가설로 보류합니다. 결과 화면에서 Markdown 기획서를 내려받을 수 있습니다(생성 결과를 저장소에 추가하지 마세요).

## 5. 비교 기록

현재 서비스는 정적 온톨로지 방식만 제공합니다. 과거 벤치마크 선택 화면과 실행기는 제공하지 않습니다. 이전 실험의 평가 기준, 버전별 재현 절차와 비공개 데이터 요건은 [평가 안내](../evaluation/README.md)를 참고하세요.

## 6. 테스트와 개인정보

```bash
python -m pytest -q
python -m unittest evaluation.test_scoring
```

독립 출처·RDF 테스트는 로컬 자료가 없으면 관련 항목을 건너뜁니다. 단위 테스트는 외부 API 호출 없이 실행되는 합성 입력 및 로컬 검증 중심입니다.

- `.env`, `data/`, 인덱스, 평가 산출물과 결과 PDF는 Git 제외 대상입니다. `.env.example`에는 빈 키 자리만 존재합니다.
- API에 요청할 때 가상 페르소나와 선별한 공개 근거 카드가 전송됩니다. 실제 고객의 개인정보, 내부 금융거래 기록, 비공개 자료를 입력하지 마세요. OpenAI 생성 요청은 `store=False`로 설정합니다.
- LangSmith는 기본 비활성화입니다. `LANGSMITH_API_KEY` 및 `FINONTOLI_TRACE_METRICS=true` 설정을 함께 사용하면 조건·결정 상태·모델·토큰 수·소요 시간 등 제한된 집계 지표만 전송합니다. 프롬프트, 원문 근거, 생성 응답은 이 추적 기능에서 보내지 않습니다. LangGraph 실행은 `tracing_context(enabled=False)`로 전체 상태의 자동 추적을 비활성화합니다. 외부 체크포인트 저장을 사용하지 않습니다.
