# 근거 중심 비교 실험

독립 과제는 비공개 로컬 경로 `outputs/evaluation/`에 보관합니다. `cases.json`에 사용자 입력, 별도 `gold.json`에 원천 행·검증 조건·금지 추론이 있습니다. 재배포 제한과 봉인 분리를 위해 이 데이터나 답변·결과·키는 Git에 없습니다. 개인 학습/개발용 실제 사람이 아닌 **가상** 고객 입력만 사용합니다.

1. `python -m unittest evaluation.test_scoring` : 과거/미래·범위·수치·인용 및 대응 검정의 오프라인 합성 테스트.
2. `python -m evaluation.run verify` : 고유 ID, 6개 개발/30개 본평가, 신규·개선·근거부족 각 집단과 실제 원천 CSV의 정확한 행/열/값 확인.
3. 완성된 로컬 서비스에서 `python -m evaluation.run freeze pilot`; `python -m evaluation.run run pilot --limit 24 --workers 4`; `python -m evaluation.run summarize pilot` 순서로 실행합니다. 개발 탐색 자료는 본 실험에 포함하지 않습니다.
4. 24개 파일럿 출력을 모두 확인한 후 `python -m evaluation.run freeze heldout`; `python -m evaluation.run run heldout --limit 120 --workers 4`; `python -m evaluation.run summarize heldout`. 한 번에 실행할 수를 `--limit`으로 줄여도 재개 시 완료된 출력은 재사용합니다. 비용이 발생합니다. 잠금 파일의 모델 설정·코드·근거 버전이 다르면 재사용을 거절합니다.
5. `python -m evaluation.blind_review`는 로컬에 평가자 둘의 비어 있는 양식과 서로 다른 무작위 답변 순서를 생성합니다. 코디네이터 전용 대응표를 평가자에게 공개하지 않습니다.

**통제:** 문서/온톨로지 × 근거검토 유무 네 조건, 동일 코퍼스·모델·출력 상한, 검토 없는 조건의 두 번째 호출은 형식 점검만 합니다. 기준일에 근거 자체가 없으면 모든 조건에 공통인 무호출 보류가 가능합니다. 실행 순서/과제 단위 층화 bootstrap 10,000회는 고정 seed. API의 결정론은 보장되지 않습니다. 생성비용과 별도 채점비용을 구분하며 캐시할인·세금·환율을 제외한 정가 기준 토큰 추정입니다.

**측정:** 주장-실제 카드의 값·단위·대상·시점·원문 인용을 결정론적으로 비교하고, 조건/그래프 경로를 숨긴 동일 모델이 의미 지지·본문 속 미인용 사실·필수 사실 회수·금지 비약을 별도로 검토합니다. 정당 보류에는 사유와 실행 가능한 추가검증이, 답변 가능 과제의 성공에는 모든 필수사실·두 대안·검증안이 필요합니다. 1차는 D−B 과제별 원문지지율 차이; 빈 분모는 NA이며 표본수를 별도 표시합니다. 이는 **자동** 평가이고 독립 사람 평가나 고객 성과가 아닙니다. 고객 반응, 준법 승인, 사람 검수 포함 시간은 이 벤치마크로 측정할 수 없습니다.

**검증 한계:** 과제·필수사실은 원천 스냅샷에 근거해 모델이 설계했고 별도 모델과 로컬 검사기가 원문 경로와 값을 대조했습니다. 사람 두 명이 만든 골드나 독립 고객·금융 전문가 검증을 의미하지 않습니다. 모델에게 제공하는 것은 일반적인 사용자 입력과 검색으로 얻은 근거 카드뿐입니다. 골드 정답·금지 추론·평가 루브릭은 기획 모델로 전달하지 않습니다.

실행 결산은 `python -m evaluation.diagnostics`, 블라인드 검수 폼 생성은 `python -m evaluation.blind_review`입니다. 선택적 LangSmith 전송은 본 평가의 시간 측정이 끝난 뒤 `FINONTOLI_TRACE_METRICS=1 python -m evaluation.trace_metrics heldout`로 별도 수행합니다. trace에는 생성안·질문·근거 원문·카드 ID를 포함하지 않습니다.
