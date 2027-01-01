# 평가 해석과 재현

평가용 정답과 모델 출력은 공개 저장소에 포함하지 않습니다. 현재 배포 경로는 정적 온톨로지 검색·생성·검증 하나입니다. 과거 조건 비교를 재현할 때는 아래 고정 버전의 코드와 해당 시점의 로컬 데이터가 모두 필요합니다.

| 평가 | 무엇을 비교했나요? | 기록 |
|---|---|---|
| 검증기 회귀 | 같은 사례에서 원문 오류 탐지, 정상 사실 보존, 응답 실패·근거 부족 시 보류 등의 처리 | [결과와 한계](../docs/verifier.md) · [당시 검사 절차](https://github.com/ssungcoding/FinOntoli/blob/1efc2bb2269d6336eac7252cd66f02e86cced9bf/evaluation/VERIFIER_CHALLENGE.md) |
| 18문항 정적 경로 | 최초 검색 카드를 고정한 비교에서 근거 회수, 답변 내용과 근거의 일치, 정확한 행과 필드 인용을 별도 채점 | [당시 비교 기록](https://github.com/ssungcoding/FinOntoli/blob/1efc2bb2269d6336eac7252cd66f02e86cced9bf/docs/dynamic_graph_resume_20270101.md) |
| 기존 30문항 4조건 비교 | 문서 검색과 온톨로지 재정렬을 각각 검토 유무로 나눠 비교. 사전 지정 주 지표는 답변의 원문 지지율 | [당시 실험·채점 절차](https://github.com/ssungcoding/FinOntoli/blob/1efc2bb2269d6336eac7252cd66f02e86cced9bf/evaluation/README.md) |

질문에 맞는 자료를 찾더라도 최종 답변이 그 자료를 인용한다고 보장할 수 없습니다. 자동 평가 수치를 사람 평가나 고객 성과로 해석하지 않습니다. 현재 코드의 회귀검사는 저장소 루트에서 `python -m pytest -q`로 실행합니다.
