# FinOntoli · 핀온토리

**기존 [온토리(Ontory)](https://github.com/ssungcoding/2026-farmthon)를 금융 서비스 기획 분야로 확장한 프로젝트입니다.**

공공 금융 데이터와 온톨로지를 활용하여 고객 페르소나에 맞는 신규 서비스를 기획하거나 기존 금융 서비스의 개선안을 제안하는 AI 에이전트입니다.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1.3.6-1C3C3C)
![OWL](https://img.shields.io/badge/Ontology-OWL%202%20DL-674EA7)

## 주요 기능

| 기능 | 설명 |
|---|---|
| 신규 서비스 기획 | 고객 페르소나와 금융 니즈에 맞는 서비스 제안 |
| 기존 서비스 개선 | 기존 서비스의 유지 조건과 변경 가설에 맞는 개선안 제안 |
| 기획 기회 자동 탐색 | 공개 금융 데이터의 관측 신호를 활용해 새로운 서비스 발굴 및 기획서 생성 |
| 질문별 근거 추가 탐색 | [동적 작업 그래프](docs/working-graph.md)를 활용해 부족한 근거를 단계적으로 찾는 선택 기능 |

## 활용 데이터

금융상품·금리 공시, 고객 만족도·이용 행태, 민원, 서비스 사례, 법령·정책 자료 등 공개 자료를 수집했습니다. 아래는 실제 수집에 사용한 기관 및 포털의 대표 링크입니다.

| 구분 | 데이터 출처 |
|---|---|
| 공공데이터 API | [공공데이터포털](https://www.data.go.kr/) (금융위원회·예금보험공사·서민금융진흥원 등) |
| 금융 공시·정책 | [금융위원회](https://www.fsc.go.kr/) · [금융감독원 금융상품 한눈에](https://finlife.fss.or.kr/) · [금융규제 샌드박스](https://sandbox.fintech.or.kr/) |
| 법령·규제 | [국가법령정보센터](https://www.law.go.kr/) · [국가법령정보 공동활용](https://open.law.go.kr/) |
| 금융·소비자 조사 | [한국은행](https://www.bok.or.kr/) · [한국소비자원](https://www.kca.go.kr/) · [한국주택금융공사](https://corp.hf.go.kr/) · [보험연구원](https://kiri.or.kr/) |
| 서민금융·우체국 | [서민금융진흥원](https://www.kinfa.or.kr/) · [우체국예금](https://epostbank.go.kr/) |
| 은행별 공개 자료 | [IBK기업은행](https://www.ibk.co.kr/) · [KB국민은행](https://www.kbstar.com/) · [우리은행](https://spot.wooribank.com/) · [하나은행](https://www.kebhana.com/) · [Sh수협은행](https://www.suhyup-bank.com/) · [카카오뱅크](https://www.kakaobank.com/) · [한국씨티은행](https://www.citibank.co.kr/) |
| 공식 보고서 배포·재게시 | [KDI 경제교육·정보센터](https://eiec.kdi.re.kr/) · [하나카드](https://www.hanacard.co.kr/) |

**65개 데이터셋** → **17,076개 검색 근거 카드** · **44개 온톨로지 클래스**

## 전체 아키텍처

```mermaid
flowchart TD
    A["공개 금융 자료"] --> B["MD/CSV 표준화 · Data Modeling"]
    B --> C["Semantic Model"]
    C --> D["Ontology · OWL/Protégé"]
    C --> E["검색 인덱스 · BM25/Dense"]
    subgraph LG["LangGraph"]
        R["근거 검색 · 기획 기회 탐색"] --> G["LLM 서비스 기획"]
        G --> F["근거 대조 · 기획안 정리"]
    end
    U["페르소나 · 기존 서비스 · 관심 주제"] --> R
    D --> R
    E --> R
    F --> P["서비스 기획서 · PDF / Markdown"]
```

**Tech Stack** · Python, LangGraph, LLM, RDFLib, Protégé, SQLite FTS5, NumPy, ReportLab

## 결과물

- **기획안:** 서비스명, 대상 고객, 기획 배경, 제안 기능, 선정 이유, 비교 대안
- **실행 계획:** 적용 범위, 실험·성과 지표, 준법 확인 사항
- **근거:** 관측 대상·시점·출처와 해석 한계 (근거가 부족한 사실·적용 범위는 보류 또는 한정)

기획 결과는 웹 화면으로 제공되며, 자동 탐색 기획서는 PDF와 Markdown으로 저장할 수 있습니다.

[실행 가이드](docs/setup.md) · [온톨로지 구축](docs/ontology.md) · [질문별 근거 탐색 평가](evaluation/DYNAMIC_COMPARE.md)

## 온톨로지 활용 문의

코드만 공개하며 원자료와 구축된 온톨로지 파일, 생성 결과 및 API 키는 저장소에 포함하지 않습니다.

구축된 온톨로지 활용 관련 문의: **[shkim.work01@gmail.com](mailto:shkim.work01@gmail.com)**
