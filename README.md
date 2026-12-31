# FinOntoli · 핀온토리

**기존 [온토리(Ontory)](https://github.com/ssungcoding/2026-farmthon)를 금융 서비스 기획 분야로 확장한 프로젝트입니다.**

공공 금융 데이터를 온톨로지로 연결하여 고객의 니즈에 맞는 신규 서비스와 개선안을 기획하는 AI 에이전트입니다.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1.3.6-1C3C3C)
![OWL](https://img.shields.io/badge/Ontology-OWL%202%20DL-674EA7)

## 주요 기능

| 기능 | 설명 |
|---|---|
| **신규 서비스 기획** | 페르소나의 니즈에 맞는 근거 기반 서비스 및 검증 가설 제안 |
| **기존 서비스 개선** | 기존 서비스의 유지 조건과 변경 가설을 바탕으로 개선안 제안 |
| **기획 기회 자동 탐색** | 공개 데이터의 관측 신호를 활용한 서비스 선정 및 기획서 PDF·Markdown 생성 |

## 작동 원리

```text
공공데이터 → Semantic Model → Ontology
                                  ↓
페르소나/관심 주제 → 근거 검색 → GPT Luna 기획 → 기획서
```

65개 데이터셋 · 17,076개 근거 카드 · 44개 온톨로지 클래스

근거 검증은 별도 서비스가 아니라 기획서를 작성하는 과정의 내부 로직입니다.

**Tech Stack** · Python, LangGraph, GPT Luna, RDFLib, Protégé, SQLite FTS5, ReportLab

## 평가

기존 검색·검토 조건의 2×2 비교 평가(30개 과제 × 4조건)는 **120/120개** 실행·자동 평가를 완료했습니다. 원문 지지율은 온톨로지+검토 74.75%, 하이브리드+검토 75.22%로 우위가 확인되지 않았습니다. 후속 내부 검증 로직과 자동 탐색 기능, 실제 서비스 성과는 이 비교 평가에 포함되지 않았습니다.

## 실행 및 문서

[실행·평가 가이드](docs/setup.md) · [온톨로지 구축](docs/ontology.md) · [내부 검증 로직](docs/verifier.md)

```bash
# 로컬 데이터, API 키 및 환경 설정 후
python -m finontoli.index
python app.py --port 8501
```

[기획 작업실](http://127.0.0.1:8501/) · [자동 탐색](http://127.0.0.1:8501/discover)

## 데이터 문의

코드만 공개하며 원자료·온톨로지 파일·모델 산출물·API 키는 저장소에 포함하지 않습니다.

데이터 활용 요청: **[shkim.work01@gmail.com](mailto:shkim.work01@gmail.com)** (제공·이용 범위 별도 협의)
