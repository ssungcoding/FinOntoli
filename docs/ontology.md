# 온톨로지의 제작·검증·사용

FinOntoli는 금융 서비스 **기획용 근거 탐색기**다. EN Protégé 모델의 기존 식별자와 공시 시점·조사 모집단·원문 위치를 유지한다. 독립 한글 모델 전체를 병합하지 않고, 탐색 근거와 관계형 자료 위치를 명시하는 두 개념만 선별했다. 이 확장은 새로운 금융 관측값이나 법 적용 결론을 만들지 않는다.

## 재현하기

원본 자료와 결과물은 저장소 밖으로 배포하지 않는다. 권한이 있는 사용자는 다음 **6개** 파일을 개인 작업 복사본의 `data/ontology/inputs/`에 둔다. 원본 파일명·SHA-256은 빌더가 확인한다. 수집 시점이 다른 파일을 섞으면 빌드하지 않는다.

| 원천 레이어 | 필요한 파일 |
|---|---|
| ontology_Protege_EN | 02_finontoli_ontology_full.ttl, 01_finontoli_ontology_schema.ttl, 03_sample_sparql_queries.rq |
| semantic_model_EN / 00_semantic_spec | semantic_dataset_topic_bridge.csv |
| data_modeling / 00_docs | model_contract.csv, 01_dataset_inventory.csv |

1. 프로젝트 Python 환경에서 `python scripts/build_final_ontology.py` 실행(RDFLib, pySHACL 필요). 기존 영어 TTL 바이트 전체 뒤에 중복되지 않는 RDF 문장만 추가한다. 합본 TTL·RDF/XML, 스키마 TTL, SHACL, 검증 JSON을 `data/ontology/`에 쓴다.
2. 공식 [Protégé Desktop 5.6.9](https://github.com/protegeproject/protege-distribution/releases/tag/protege-5.6.9)의 platform-independent ZIP을 `data/ontology/tooling/protege-5.6.9.zip`으로 놓는다. 검증 단계에만 JDK가 필요하다.
3. `python scripts/verify_protege.py` 실행. 배포본의 공개 SHA-256을 확인하고 패키지에 들어 있는 OWL API·HermiT로 스키마 분류와 전체 모델의 일관성을 검사한다. GUI 설치·조작은 하지 않는다. 원하면 Protégé Desktop에서 `finontoli_final.owl`을 열 수 있다.

## 무엇이 연결되는가

- `PersonaArchetype → personaHasTopic → PlanningTopic → topicRoutesDataset → Dataset`은 **탐색 순서**다. 이 경로만으로 특정 집단의 실제 선호, 서비스 효과 또는 법 적합성을 말할 수 없다.
- 신규 `PlanningEvidenceLink`는 주제와 데이터셋 코드가 원본 라우팅 표에서 일치하는 경우에만 연결한다. `routeType=DESIGN_ROUTING_ONLY`와 행을 다시 찾을 수 있는 `sourceLocator`를 보존한다.
- 신규 `EvidenceTable`은 모델 계약서의 테이블 한 행을 나타낸다. 행이 무엇을 뜻하는지(grain), 기본키, 표 전체의 행 수를 제공한다. `Dataset → datasetBackedByTable → EvidenceTable`은 원천별 인벤토리에 해당 조합의 양수 행 수가 있을 때만 만든다.
- 본문 근거는 실제 `hasDataset`, `hasSourceFile`, `sourceLocator` 등을 따라가서 확인한다. 테이블 행 수는 사람 수가 아니다. 이름을 근거로 다른 원천의 동일 상품·기관이라고 결합하지 않는다.
- 금융상품 금리는 공시 스냅샷이다. 서비스 지정 사실은 출시나 영업 중임을, 판매중단은 기존 계약 종료를 뜻하지 않는다. 조사 응답은 해당 문항·모집단 단위다. 법령은 시점과 인용 단위가 확인된 근거이지 자동 준법 판정이 아니다.

## 검증의 경계

원본 9개 질의와 신규 2개 질의를 최종 그래프에서 실행한다. SHACL은 보강한 라우팅·테이블과 연결 끝점을 검사한다. OWL 2 DL 프로파일 검사는 두 직렬화 전체에, HermiT 일관성 검사는 전체 RDF/XML에, 분류·불만족 클래스 검사는 스키마에 각각 적용한다. 일관성 통과는 금융 사실의 정확성 또는 서비스 효과에 대한 외부 실증이 아니다. 두 직렬화는 바이트 비교가 아니라 OWL 의미로 다룬다.

