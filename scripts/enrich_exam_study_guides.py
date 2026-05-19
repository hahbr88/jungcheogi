from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path
from typing import Any

import build_exam_from_text as base


STUDY_GUIDE_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "importance": {"type": "string", "enum": ["상", "중", "하"]},
        "importanceReason": {"type": "string"},
        "conceptSummary": {"type": "string"},
        "memorizationPoints": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 3,
            "maxItems": 5,
        },
        "examPatterns": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 2,
            "maxItems": 4,
        },
        "memoryTip": {"type": "string"},
    },
    "required": [
        "title",
        "importance",
        "importanceReason",
        "conceptSummary",
        "memorizationPoints",
        "examPatterns",
        "memoryTip",
    ],
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Add 정보처리기사 study guide metadata to existing exam JSON."
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--round", type=int, help="Exam round number, e.g. 6.")
    target.add_argument("--all-rounds", action="store_true", help="Process every data/exams/roundN.json file.")
    parser.add_argument("--exam", type=Path, help="Input exam JSON. Only valid with --round.")
    parser.add_argument(
        "--output",
        type=Path,
        help="Output path. Default: data/exams/round{round}.study.draft.json, or --exam when --apply is set.",
    )
    parser.add_argument("--from-number", type=int, help="First question number to process.")
    parser.add_argument("--to-number", type=int, help="Last question number to process.")
    parser.add_argument("--apply", action="store_true", help="Write enriched data back to each exam JSON.")
    parser.add_argument("--overwrite", action="store_true", help="Regenerate existing studyGuide fields.")
    parser.add_argument(
        "--cache",
        type=Path,
        help="Gemini result cache. Default: generated/round{round}_study_guide_cache.json",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("GEMINI_MODEL", base.DEFAULT_MODEL),
        help=f"Gemini model. Default: {base.DEFAULT_MODEL}",
    )
    parser.add_argument(
        "--key-pool",
        choices=("free", "tier1", "all"),
        default=os.getenv("GEMINI_KEY_POOL", "free"),
        help="Gemini API key pool to use. Default: free.",
    )
    parser.add_argument(
        "--requests-per-minute",
        type=float,
        default=float(os.getenv("GEMINI_REQUESTS_PER_MINUTE", "0")),
        help="Throttle Gemini calls. Use 5 for conservative free-tier behavior.",
    )
    parser.add_argument(
        "--quota-wait-seconds",
        type=float,
        default=float(os.getenv("GEMINI_QUOTA_WAIT_SECONDS", "65")),
        help="Seconds to wait before retrying when every configured key hits quota.",
    )
    parser.add_argument(
        "--max-quota-waits",
        type=int,
        default=int(os.getenv("GEMINI_MAX_QUOTA_WAITS", "20")),
        help="Maximum number of all-keys quota waits before failing.",
    )
    return parser.parse_args()


def exam_paths(args: argparse.Namespace) -> list[Path]:
    if args.all_rounds:
        if args.exam or args.output:
            raise SystemExit("--exam and --output are only valid with --round")
        paths = sorted((base.ROOT / "data" / "exams").glob("round*.json"))
        return [path for path in paths if ".draft" not in path.name and ".study." not in path.name]

    if args.exam:
        return [args.exam]
    return [base.ROOT / "data" / "exams" / f"round{args.round}.json"]


def output_path_for(args: argparse.Namespace, exam_path: Path, round_number: int) -> Path:
    if args.apply:
        return exam_path
    if args.output:
        return args.output
    return base.ROOT / "data" / "exams" / f"round{round_number}.study.draft.json"


def cache_path_for(args: argparse.Namespace, round_number: int) -> Path:
    return args.cache or base.DEFAULT_CACHE_DIR / f"round{round_number}_study_guide_cache.json"


def guide_cache_key(round_number: int, question: dict[str, Any]) -> str:
    payload = {
        "round": round_number,
        "number": question.get("number"),
        "subject": question.get("subject"),
        "topic": question.get("topic"),
        "question": question.get("question"),
        "choices": question.get("choices"),
        "answer": question.get("answer"),
        "answerExplanation": question.get("answerExplanation"),
    }
    digest = base.hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    return f"round{round_number}-q{question.get('number')}-{digest}"


def build_prompt(round_number: int, question: dict[str, Any]) -> str:
    source = {
        "round": round_number,
        "number": question.get("number"),
        "subject": question.get("subject"),
        "topic": question.get("topic"),
        "question": question.get("question"),
        "choices": question.get("choices"),
        "answer": question.get("answer"),
        "answerText": question.get("answerText"),
        "answerExplanation": question.get("answerExplanation"),
    }
    return "\n".join(
        [
            "정보처리기사 필기 학습용 문제 메타데이터를 작성하세요.",
            "반드시 JSON 스키마에 맞는 객체 하나만 반환하세요.",
            "목표는 수험자가 이 문제가 시험에서 얼마나 중요한지, 어떤 개념으로 외워야 하는지 빠르게 파악하게 하는 것입니다.",
            "문장은 존댓말이 아니라 '~이다.', '~한다.' 형식의 설명문으로 작성하세요.",
            "너무 장황하게 쓰지 말고 CBT 앱 화면에서 바로 읽기 좋은 길이로 작성하세요.",
            "",
            "필드 규칙:",
            "- title: 핵심 개념명. 예: COCOMO 모델, 트랜잭션 ACID, 스택",
            "- importance: 정처기 필기 출제 관점 중요도. 상/중/하 중 하나",
            "- importanceReason: 왜 그 중요도인지 1~2문장",
            "- conceptSummary: 이 문제에서 알아야 할 개념 요약 2~3문장",
            "- memorizationPoints: 암기 포인트 3~5개",
            "- examPatterns: 정처기에서 자주 나오는 출제 패턴 2~4개",
            "- memoryTip: 짧고 기억하기 쉬운 암기팁 1문장",
            "",
            "중요도 기준:",
            "- 상: 거의 매 회차 또는 여러 과목에서 반복되는 핵심 개념",
            "- 중: 자주 나오지만 깊이는 얕거나 특정 유형으로 반복되는 개념",
            "- 하: 가끔 나오거나 지엽적인 세부 개념",
            "",
            "문항 JSON:",
            json.dumps(source, ensure_ascii=False, indent=2),
        ]
    )


def request_study_guide(
    pool: base.GeminiClientPool,
    *,
    model: str,
    prompt: str,
    quota_wait_seconds: float,
    max_quota_waits: int,
) -> dict[str, Any]:
    temporary_retry_count = 0
    max_temporary_retries_per_key = 6
    quota_wait_count = 0

    while True:
        try:
            response = pool.client.models.generate_content(
                model=model,
                contents=prompt,
                config={
                    "response_mime_type": "application/json",
                    "response_json_schema": STUDY_GUIDE_SCHEMA,
                    "temperature": 0.2,
                },
            )
            return json.loads(response.text)
        except Exception as error:
            summary = base.gemini_error_summary(error)
            if base.is_quota_error(error):
                previous = pool.current_key_name
                if not pool.rotate():
                    quota_wait_count += 1
                    if quota_wait_count > max_quota_waits:
                        raise
                    print(
                        "Gemini quota reached on every configured key; "
                        f"waiting {quota_wait_seconds:g}s before retry "
                        f"({quota_wait_count}/{max_quota_waits}); {summary}"
                    )
                    time.sleep(quota_wait_seconds)
                    temporary_retry_count = 0
                    continue
                temporary_retry_count = 0
                print(f"Gemini quota reached: {previous} -> {pool.current_key_name}; {summary}")
                continue

            if not base.is_temporary_error(error):
                raise

            temporary_retry_count += 1
            wait_seconds = min(5 * temporary_retry_count, 30)
            print(
                f"Gemini temporary error on {pool.current_key_name}; "
                f"retrying in {wait_seconds}s ({temporary_retry_count}/{max_temporary_retries_per_key}); "
                f"{summary}"
            )
            time.sleep(wait_seconds)

            if temporary_retry_count >= 2:
                previous = pool.current_key_name
                if pool.rotate():
                    temporary_retry_count = 0
                    print(f"Gemini temporary error persists: {previous} -> {pool.current_key_name}")
                    continue

            if temporary_retry_count >= max_temporary_retries_per_key:
                quota_wait_count += 1
                if quota_wait_count > max_quota_waits:
                    raise
                print(
                    "Gemini temporary error persists on every configured key; "
                    f"waiting {quota_wait_seconds:g}s before retry "
                    f"({quota_wait_count}/{max_quota_waits}); {summary}"
                )
                time.sleep(quota_wait_seconds)
                temporary_retry_count = 0
            continue


def validate_study_guide(guide: dict[str, Any], question_number: int) -> None:
    required = STUDY_GUIDE_SCHEMA["required"]
    missing = [key for key in required if key not in guide]
    if missing:
        raise ValueError(f"question {question_number}: missing studyGuide fields {missing}")
    if guide["importance"] not in {"상", "중", "하"}:
        raise ValueError(f"question {question_number}: invalid importance {guide['importance']}")
    for key in ("memorizationPoints", "examPatterns"):
        if not isinstance(guide[key], list) or not guide[key]:
            raise ValueError(f"question {question_number}: {key} must be a non-empty list")


def selected_questions(exam: dict[str, Any], args: argparse.Namespace) -> list[dict[str, Any]]:
    questions = sorted(exam.get("questions", []), key=lambda item: int(item["number"]))
    selected = []
    for question in questions:
        number = int(question["number"])
        if args.from_number is not None and number < args.from_number:
            continue
        if args.to_number is not None and number > args.to_number:
            continue
        if not args.overwrite and question.get("studyGuide"):
            continue
        selected.append(question)
    return selected


def enrich_exam(
    exam_path: Path,
    args: argparse.Namespace,
    pool: base.GeminiClientPool,
) -> None:
    exam = base.load_json(exam_path)
    round_number = int(exam.get("round") or args.round or 0)
    if not round_number:
        raise ValueError(f"round is missing in {exam_path}")

    cache_path = cache_path_for(args, round_number)
    cache = base.load_cache(cache_path)
    selected = selected_questions(exam, args)
    print(
        f"round={round_number} questions={len(exam.get('questions', []))} "
        f"selected={len(selected)}"
    )
    if selected:
        print(f"selected range: {selected[0]['number']}..{selected[-1]['number']}")

    last_request_at: float | None = None
    for question in selected:
        number = int(question["number"])
        key = guide_cache_key(round_number, question)
        if key in cache:
            guide = dict(cache[key])
            validate_study_guide(guide, number)
            question["studyGuide"] = guide
            print(f"cache hit: {number}")
            continue

        prompt = build_prompt(round_number, question)
        last_request_at = base.throttle(last_request_at, args.requests_per_minute)
        print(f"Gemini: question {number} using {pool.current_key_name}")
        guide = request_study_guide(
            pool,
            model=args.model,
            prompt=prompt,
            quota_wait_seconds=args.quota_wait_seconds,
            max_quota_waits=args.max_quota_waits,
        )
        validate_study_guide(guide, number)
        question["studyGuide"] = guide
        cache[key] = guide
        base.save_cache(cache_path, cache)

    output_path = output_path_for(args, exam_path, round_number)
    base.write_json(output_path, exam)
    print(f"wrote: {output_path.relative_to(base.ROOT) if output_path.is_relative_to(base.ROOT) else output_path}")


def main() -> int:
    args = parse_args()
    base.load_dotenv_if_present(base.DOTENV_PATH)
    paths = exam_paths(args)
    if not paths:
        raise SystemExit("no exam files found")

    pool = base.GeminiClientPool(base.collect_gemini_api_keys(args.key_pool))
    for path in paths:
        if not path.exists():
            raise SystemExit(f"exam file not found: {path}")
        enrich_exam(path, args, pool)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
