# 정보처리기사 CBT 연습 앱

정보처리기사 필기 기출문제를 회차별 JSON으로 관리하고, 브라우저에서 랜덤 풀이, 복습, 실전 모의고사를 진행하는 Vite/React 앱이다.

## 주요 기능

- 회차별 문제 자동 로드
  - `data/exams/roundN.json` 파일을 추가하면 UI에 자동으로 `N회차`가 표시된다.
  - `roundN.draft.json` 파일은 자동 로드 대상에서 제외된다.
- 공식 5과목 기준 필터
  - 소프트웨어 설계
  - 소프트웨어 개발
  - 데이터베이스 구축
  - 프로그래밍 언어 활용
  - 정보시스템 구축관리
- 세부 주제 표시
  - JSON의 `subject`는 공식 과목, `topic`은 C언어, SQL, UML 같은 세부 주제로 사용한다.
- 학습 모드
  - 전체 랜덤
  - 복습 필요
  - 많이 틀린 문제
  - 최근 틀린 문제
  - 미풀이 문제
- 실전 모의고사
  - 회차 순서: 특정 회차의 1~100번을 순서대로 풀이
  - 균형 랜덤 100: 선택한 회차 범위에서 과목별 20문항씩 랜덤 구성
- 누적 학습 이력
  - 문제별 풀이 횟수, 정답 수, 오답 수, 연속 정답 수, 마지막 선택 답 저장
  - 과목별 정답률, 오답 수, 과락 위험 표시
- 세션 복원
  - 선택 회차/과목/학습 모드, 현재 문제, 세션 점수, 모의고사 진행 위치를 `localStorage`에 저장한다.
- 이미지 문제 지원
  - 문제 이미지와 선지 이미지를 `assets/exam`에서 로드한다.
  - `images`가 4장이면 선지 이미지 4개, 5장이면 문제 이미지 1개 + 선지 이미지 4개로 처리한다.

## 실행

```bash
pnpm install
pnpm dev
```

개발 서버 기본 주소:

```text
http://localhost:5173
```

빌드 확인:

```bash
pnpm build
```

## 파일 구조

```text
assets/
  exam/
    round1-q17.svg
    round4-q43-image2.png
data/
  exams/
    round1.json
    round2.json
    round3.json
  text/
    round3.txt  # 로컬 변환 원본, Git 제외
scripts/
  build_exam_from_text.py
src/
  App.tsx
  styles.css
```

## JSON 데이터 규칙

각 회차는 `data/exams/roundN.json` 형식으로 저장한다.

```json
{
  "round": 1,
  "title": "정보처리기사 필기 1회차",
  "questions": [
    {
      "number": 1,
      "subject": "소프트웨어 설계",
      "topic": "요구사항 분석",
      "question": "문제 본문",
      "choices": ["1번", "2번", "3번", "4번"],
      "answer": 2,
      "answerText": "2번",
      "answerExplanation": "정답 설명",
      "choiceExplanations": ["1번 설명", "2번 설명", "3번 설명", "4번 설명"]
    }
  ]
}
```

공식 과목은 문제 번호 기준으로 자동 보정된다.

| 번호 | subject |
| --- | --- |
| 1~20 | 소프트웨어 설계 |
| 21~40 | 소프트웨어 개발 |
| 41~60 | 데이터베이스 구축 |
| 61~80 | 프로그래밍 언어 활용 |
| 81~100 | 정보시스템 구축관리 |

## 텍스트에서 JSON 생성

수작업으로 정리한 텍스트는 로컬의 `data/text/roundN.txt`에 둔다. 이 파일은 JSON 생성을 위한 중간 원본이므로 Git 커밋 대상에서 제외한다.

아래 명령의 `N`은 그대로 입력하는 문자가 아니라 생성할 회차 번호로 바꿔 입력한다. 예를 들어 6회차를 만들 때는 `--round 6`을 사용하고, 스크립트는 `data/text/round6.txt`를 읽어 `data/exams/round6.json` 또는 `data/exams/round6.draft.json`을 만든다.

먼저 파싱만 확인한다.

```bash
python3 scripts/build_exam_from_text.py --round N
```

Gemini를 사용해 draft JSON을 생성한다.

```bash
python3 scripts/build_exam_from_text.py --round N --generate --attach-images
```

문제 생성과 학습 가이드를 한 번에 만들려면 `--with-study-guide`를 추가한다.

```bash
python3 scripts/build_exam_from_text.py --round N --generate --attach-images --with-study-guide --key-pool tier1
```

기본 출력:

```text
data/exams/roundN.draft.json
```

확인 후 실제 JSON에 반영한다.

```bash
python3 scripts/build_exam_from_text.py --round N --generate --attach-images --apply
```

이미 생성된 draft 파일을 실제 회차 JSON으로 승격할 때는 전용 스크립트를 사용한다.

```bash
python3 scripts/apply_exam_draft.py --round N
```

기존 `roundN.json`을 덮어쓰기 전에 백업하려면:

```bash
python3 scripts/apply_exam_draft.py --round N --backup
```

기존 문항을 교체해야 할 때만 `--overwrite`를 사용한다.

```bash
python3 scripts/build_exam_from_text.py --round N --generate --attach-images --apply --overwrite
```

## HTML에서 JSON 생성

시나공 CBT 시험보기 HTML을 저장한 경우 `build_exam_from_html.py`로 문제 본문, 선택지, 이미지 URL을 직접 파싱할 수 있다. 정답과 해설은 HTML에 없으므로 Gemini가 생성한다.

기본 입력 경로는 `data/html/roundN`이다.

먼저 파싱만 확인한다.

```bash
python3 scripts/build_exam_from_html.py --round N
```

문제와 학습 가이드를 한 번에 draft JSON으로 생성한다.

```bash
python3 scripts/build_exam_from_html.py --round N --generate --attach-images --with-study-guide --key-pool tier1
```

확인 후 실제 JSON에 반영한다.

```bash
python3 scripts/build_exam_from_html.py --round N --generate --attach-images --with-study-guide --key-pool tier1 --apply
```

다른 위치의 HTML을 사용할 때만 `--html /path/to/html`을 지정한다.

## Gemini API 키

프로젝트 루트의 `.env`에 설정한다.

무료 티어 키:

```env
GEMINI_API_KEYS=key1,key2,key3
```

단일 키만 사용할 경우:

```env
GEMINI_API_KEY=key1
```

Tier 1 유료 키는 무료 키와 분리해서 둔다.

```env
GEMINI_API_KEYS_TIER1=paid_key1
```

유료 키만 사용할 때는 `--key-pool tier1`을 명시한다.

```bash
python3 scripts/enrich_exam_study_guides.py --round N --key-pool tier1 --requests-per-minute 10
```

매번 옵션을 붙이고 싶지 않으면 `.env`에 기본 키 풀을 지정한다.

```env
GEMINI_KEY_POOL=tier1
```

키 풀 옵션:

- `--key-pool free`: 무료 키만 사용한다. 기본값이다.
- `--key-pool tier1`: `GEMINI_API_KEY_TIER1`, `GEMINI_API_KEYS_TIER1`만 사용한다.
- `--key-pool all`: Tier 1 키를 먼저 쓰고 무료 키도 함께 사용한다.

`.env`는 커밋하지 않는다.

Google Cloud 예산은 지출 알림 성격이 강하므로 API 키 유출 방지와 프로젝트 quota 설정을 함께 확인한다.

## 이미지 처리

원문 텍스트에 이미지 URL이 있으면 자동 감지된다.

```bash
python3 scripts/build_exam_from_text.py --round N --generate --attach-images
```

`--attach-images` 동작:

1. 이미지 URL 감지
2. 이미지를 `assets/exam`에 다운로드
3. Gemini 요청에 이미지 bytes 첨부
4. JSON에 로컬 이미지 경로 저장

`--download-images`는 이미지를 다운로드하고 JSON 경로에 반영하지만 Gemini에는 이미지 bytes를 보내지 않는다.

이미지 URL이 있는 문항을 이미지 옵션 없이 생성하면 스크립트가 에러를 낸다.

## 생성 검증

스크립트는 저장 전에 다음을 검증한다.

- 문제 번호 일치
- 선택지 4개
- 정답 번호 1~4
- `answerText`와 정답 선택지 일치
- `choiceExplanations` 4개
- 공식 과목 자동 보정
- 원문 문제 본문 보존
- 소스코드, SQL, 조건, 식 줄바꿈 보존
- 이미지 URL 개수와 JSON 이미지 경로 개수 일치
- 로컬 이미지 파일 존재 여부
- 문제 번호 중복 여부

Gemini 응답은 캐시에 저장된다.

```text
generated/roundN_text_gemini_cache.json
```

중간에 quota로 중단되어도 같은 명령을 다시 실행하면 캐시된 문항은 `cache hit`로 넘어간다.

## 요청 제한

무료 할당량을 안정적으로 쓰려면 요청 속도를 제한한다.

```bash
python3 scripts/build_exam_from_text.py --round N --generate --attach-images --requests-per-minute 5
```

모든 API 키가 quota에 걸리면 기본값으로 65초씩 기다렸다가 재시도한다. 더 길게 기다리게 하려면 `--quota-wait-seconds` 값을 지정한다.

```bash
python3 scripts/build_exam_from_text.py --round N --generate --attach-images --quota-wait-seconds 90
```

## 학습 가이드 보강

기존 `data/exams/roundN.json`의 각 문항에 Gemini로 학습 가이드를 추가할 수 있다. `N`은 회차 번호로 바꿔 입력한다.

새 회차를 처음 만들 때는 `build_exam_from_text.py --with-study-guide`를 쓰면 문제 생성과 학습 가이드를 한 번의 API 호출로 함께 생성할 수 있다. 이 스크립트는 이미 만들어진 문제 JSON에 학습 가이드를 나중에 보강할 때 사용한다.

```bash
python3 scripts/enrich_exam_study_guides.py --round N --requests-per-minute 5
```

기본 출력은 원본을 덮어쓰지 않는 draft 파일이다.

```text
data/exams/roundN.study.draft.json
```

확인 후 실제 회차 JSON에 반영한다.

```bash
python3 scripts/enrich_exam_study_guides.py --round N --requests-per-minute 5 --apply
```

이미 `studyGuide`가 있는 문항은 기본적으로 건너뛴다. 다시 생성해야 할 때만 `--overwrite`를 사용한다.

```bash
python3 scripts/enrich_exam_study_guides.py --round N --requests-per-minute 5 --apply --overwrite
```

모든 회차를 한 번에 처리할 수도 있다.

```bash
python3 scripts/enrich_exam_study_guides.py --all-rounds --requests-per-minute 5 --apply
```

추가되는 `studyGuide` 필드:

- `title`: 핵심 개념명
- `importance`: 정처기 필기 중요도 `상`, `중`, `하`
- `importanceReason`: 중요도 판단 근거
- `conceptSummary`: 개념 요약
- `memorizationPoints`: 암기 포인트
- `examPatterns`: 출제 패턴
- `memoryTip`: 한 줄 암기팁

앱에서는 정답 확인 후 해설 아래에 학습 가이드가 표시된다.

## 수동 검증 명령

JSON 문법 확인:

```bash
jq empty data/exams/round6.json
```

다른 회차를 확인할 때는 `round6.json`의 `6`을 해당 회차 번호로 바꾼다.

회차별 문항 수 확인:

```bash
jq -s 'map({round,title,count:(.questions|length)})' data/exams/round[0-9].json
```

공식 과목 분포 확인:

```bash
jq -r '.questions[].subject' data/exams/round[0-9].json | sort | uniq -c
```

로컬 이미지 파일 누락 확인:

```bash
python3 - <<'PY'
import json
from pathlib import Path

missing = []
for file in sorted(Path("data/exams").glob("round[0-9]*.json")):
    data = json.loads(file.read_text(encoding="utf-8"))
    for q in data["questions"]:
        paths = []
        if q.get("image"):
            paths.append(q["image"])
        paths.extend(q.get("images") or [])
        for path in paths:
            if not Path(path).exists():
                missing.append((file.name, q["number"], path))
print(missing)
PY
```

## Git 관리

커밋 대상:

- `src/`
- `scripts/`
- `data/exams/roundN.json`
- `assets/exam/`
- `README.md`
- `package.json`, `pnpm-lock.yaml`

커밋 제외:

- `.env`
- `node_modules/`
- `dist/`
- `generated/`
- `data/exams/*.draft.json`
- `data/text/*.txt`
- `data/html`
- `__pycache__/`

`data/text/*.txt`는 문제 변환을 위한 로컬 원문이다. JSON 재생성에는 필요하지만 앱 실행에는 필요하지 않으므로 저장소에는 올리지 않는다.
