# 이 저장소에서 일할 때

국어 가상 학생 180명으로 문항·숙제·해설을 시험하는 Claude Code 스킬이다. 플러그인으로 나가는 것은 `plugin/` 아래뿐이다.

## 브랜치와 커밋

- 작업과 push는 `dev`에서 한다. `main`에 합치는 것은 사용자가 말할 때만 한다. 플러그인 설치는 `main`에서 받는다.
- 커밋과 push는 사용자가 말할 때만 한다.
- push 전에 바뀐 코드(diff)를 직접 읽고 리뷰한다. 자체 점검 통과만으로 올리지 않는다. 무엇을 확인했고 무엇을 확인하지 못했는지 push 전에 알린다.
- 바뀐 내용은 `CHANGELOG.md`의 '아직 내지 않은 것 (dev)'에 적는다.
- 커밋 메시지와 PR에 `Co-Authored-By`나 "Generated with Claude Code" 줄을 넣지 않는다. 작성자는 저장소 주인뿐이다.

## 글

- 사용자에게 보이는 글은 한국어로 쓴다.
- 어색한 번역 용어는 영어로 둔다. '등화'라고 쓰지 않고 equating이라고 쓴다.

## 고친 뒤 확인

- `python3 plugin/skills/dummy-students/scripts/simulate.py --점검`이 통과해야 한다.
- 계산이 바뀌면 `README.md`의 예시 표를 다시 맞춘다. 표는 `plugin/skills/dummy-students`에서 `python3 scripts/simulate.py examples/sample_questions.json --레벨 1,2,5,8`을 돌린 출력이다.
- 요인을 더하거나 이름을 바꾸면 `references/factors.md`에도 적는다. `--점검`이 둘이 어긋나는지 본다.
- `data/students.jsonl`과 `data/students.csv`는 손으로 고치지 않는다. `config.json`을 고치고 `scripts/make_students.py`를 돌린다.

## 검증 숫자

- `references/settings.md`와 `CHANGELOG.md`의 검증 숫자는 실제 시험 자료(채점 서비스 정답률, 등급컷, 시험지)와 견준 값이다.
- 그 원자료와 실험 스크립트는 이 저장소에 없고, 넣지도 않는다.
- 그래서 검증을 다시 돌릴 수 없는 곳에서는 검증 숫자를 고치지 않는다. 계산을 바꿔서 숫자가 낡았으면 어느 숫자가 낡았는지 사용자에게 알린다.
