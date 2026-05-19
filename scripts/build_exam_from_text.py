from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    from google import genai
    from google.genai import types as genai_types
except ImportError:  # pragma: no cover - optional dependency
    genai = None
    genai_types = None

try:
    from google.genai import errors as genai_errors
except ImportError:  # pragma: no cover - optional dependency
    genai_errors = None


ROOT = Path(__file__).resolve().parents[1]
DOTENV_PATH = ROOT / ".env"
DEFAULT_MODEL = "gemini-2.5-flash"
DEFAULT_CACHE_DIR = ROOT / "generated"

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

QUESTION_SCHEMA = {
    "type": "object",
    "properties": {
        "number": {"type": "integer"},
        "subject": {"type": "string"},
        "topic": {"type": "string"},
        "question": {"type": "string"},
        "choices": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 4,
            "maxItems": 4,
        },
        "answer": {"type": "integer"},
        "answerText": {"type": "string"},
        "answerExplanation": {"type": "string"},
        "choiceExplanations": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 4,
            "maxItems": 4,
        },
        "studyGuide": STUDY_GUIDE_SCHEMA,
    },
    "required": [
        "number",
        "subject",
        "question",
        "choices",
        "answer",
        "answerText",
        "answerExplanation",
        "choiceExplanations",
    ],
}


@dataclass(frozen=True)
class ParsedQuestion:
    number: int
    raw_text: str
    prompt_text: str
    question_text: str
    image_urls: list[str]


@dataclass(frozen=True)
class GeminiApiKeyEntry:
    name: str
    value: str


class GeminiClientPool:
    def __init__(self, api_keys: list[GeminiApiKeyEntry]) -> None:
        if genai is None:
            raise SystemExit("google-genai is required. Install it with: pip install google-genai")
        if not api_keys:
            raise SystemExit(
                "Gemini API key is missing. Set GEMINI_API_KEY, GOOGLE_API_KEY, "
                "GEMINI_API_KEY1..N, GEMINI_API_KEYS, GEMINI_API_KEY_TIER1, "
                "or GEMINI_API_KEYS_TIER1 in .env."
            )
        self.api_keys = api_keys
        self.index = 0
        self.client = self._build_client(api_keys[0].value)

    def _build_client(self, api_key: str) -> Any:
        return genai.Client(api_key=api_key)

    @property
    def current_key_name(self) -> str:
        return self.api_keys[self.index].name

    def rotate(self) -> bool:
        if self.index + 1 >= len(self.api_keys):
            return False
        self.index += 1
        self.client = self._build_client(self.api_keys[self.index].value)
        return True


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build 정보처리기사 exam JSON from manually prepared text files."
    )
    parser.add_argument("--round", type=int, required=True, help="Exam round number, e.g. 3.")
    parser.add_argument(
        "--text",
        type=Path,
        help="Input text file. Default: data/text/round{round}.txt",
    )
    parser.add_argument(
        "--exam",
        type=Path,
        help="Existing exam JSON. Default: data/exams/round{round}.json",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Output path. Default: data/exams/round{round}.draft.json, or --exam when --apply is set.",
    )
    parser.add_argument(
        "--from-number",
        type=int,
        help="First question number to process. Default: one after the current exam's last number.",
    )
    parser.add_argument("--to-number", type=int, help="Last question number to process.")
    parser.add_argument(
        "--all",
        action="store_true",
        help="Process every question in the text file instead of starting after the current JSON.",
    )
    parser.add_argument(
        "--generate",
        action="store_true",
        help="Call Gemini and build JSON. Without this flag the script only parses and reports.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write the merged result back to the exam JSON path instead of a draft file.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace existing questions with the same number. By default existing questions are preserved.",
    )
    parser.add_argument(
        "--with-study-guide",
        action="store_true",
        help="Ask Gemini to include a studyGuide field in each generated question.",
    )
    parser.add_argument(
        "--download-images",
        action="store_true",
        help="Download detected image URLs to assets/exam and store local image paths in JSON.",
    )
    parser.add_argument(
        "--attach-images",
        action="store_true",
        help="Attach downloaded image bytes to Gemini requests. Implies --download-images.",
    )
    parser.add_argument(
        "--cache",
        type=Path,
        help="Gemini result cache. Default: generated/round{round}_text_gemini_cache.json",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("GEMINI_MODEL", DEFAULT_MODEL),
        help=f"Gemini model. Default: {DEFAULT_MODEL}",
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


def load_dotenv_if_present(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key and key not in os.environ:
            os.environ[key] = value.strip().strip("\"'")


def collect_gemini_api_keys(key_pool: str = "free") -> list[GeminiApiKeyEntry]:
    keys: list[GeminiApiKeyEntry] = []
    seen: set[str] = set()

    def add(name: str, value: str | None) -> None:
        if value is None:
            return
        cleaned = value.strip()
        if not cleaned or cleaned in seen:
            return
        seen.add(cleaned)
        keys.append(GeminiApiKeyEntry(name=name, value=cleaned))

    def add_list(env_name: str, display_name: str) -> None:
        raw_key_list = os.getenv(env_name, "")
        for index, value in enumerate(raw_key_list.split(","), start=1):
            add(f"{display_name}[{index}]", value)

    def add_free_keys() -> None:
        add("GEMINI_API_KEY", os.getenv("GEMINI_API_KEY"))
        add("GOOGLE_API_KEY", os.getenv("GOOGLE_API_KEY"))

        indexed: list[tuple[int, str, str]] = []
        for name, value in os.environ.items():
            match = re.fullmatch(r"GEMINI_API_KEY(\d+)", name)
            if match and value.strip():
                indexed.append((int(match.group(1)), name, value))
        for _index, name, value in sorted(indexed):
            add(name, value)

        add_list("GEMINI_API_KEYS", "GEMINI_API_KEYS")

    def add_tier1_keys() -> None:
        add("GEMINI_API_KEY_TIER1", os.getenv("GEMINI_API_KEY_TIER1"))
        add_list("GEMINI_API_KEYS_TIER1", "GEMINI_API_KEYS_TIER1")

    if key_pool == "free":
        add_free_keys()
    elif key_pool == "tier1":
        add_tier1_keys()
    elif key_pool == "all":
        add_tier1_keys()
        add_free_keys()
    else:
        raise ValueError(f"unknown Gemini key pool: {key_pool}")

    return keys


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("“", "\"").replace("”", "\"")
    text = text.replace("‘", "'").replace("’", "'")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_question_blocks(text: str) -> list[tuple[int, str]]:
    normalized = normalize_text(text)
    candidates = list(re.finditer(r"(?m)^([1-9]\d{0,2})\.{1,2}\s*", normalized))
    starts: list[re.Match[str]] = []
    expected_next: int | None = None
    for match in candidates:
        number = int(match.group(1))
        if number > 100:
            continue
        if expected_next is not None and number != expected_next:
            continue
        starts.append(match)
        expected_next = number + 1
    blocks: list[tuple[int, str]] = []
    for index, match in enumerate(starts):
        number = int(match.group(1))
        end = starts[index + 1].start() if index + 1 < len(starts) else len(normalized)
        blocks.append((number, normalized[match.start() : end].strip()))
    return blocks


def has_four_choices(block: str) -> bool:
    markers = re.findall(r"(?m)^[ \t]*([1-4])[ \t]*$", block)
    return markers.count("1") >= 1 and markers.count("2") >= 1 and markers.count("3") >= 1 and markers.count("4") >= 1


def extract_image_urls(text: str) -> list[str]:
    return re.findall(r"https?://\S+\.(?:png|jpg|jpeg|gif|webp)(?:\?\S+)?", text, flags=re.I)


def extract_question_text(number: int, block: str) -> str:
    without_number = re.sub(rf"^\s*{number}\.+\s*", "", block, count=1)
    first_choice = re.search(r"(?m)^[ \t]*1[ \t]*$", without_number)
    stem = without_number[: first_choice.start()] if first_choice else without_number
    stem = re.sub(r"https?://\S+\.(?:png|jpg|jpeg|gif|webp)(?:\?\S+)?", "", stem, flags=re.I)
    stem = re.sub(r"(?m)^[ \t]*Question Image[ \t]*$", "", stem)
    return normalize_text(stem)


def parse_text_file(path: Path) -> list[ParsedQuestion]:
    blocks = split_question_blocks(path.read_text(encoding="utf-8"))
    parsed: list[ParsedQuestion] = []
    for number, block in blocks:
        if not has_four_choices(block):
            print(f"warning: question {number} does not look like it has four line-numbered choices")
        parsed.append(
            ParsedQuestion(
                number=number,
                raw_text=block,
                prompt_text=normalize_text(block),
                question_text=extract_question_text(number, block),
                image_urls=extract_image_urls(block),
            )
        )
    return parsed


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {
            "round": None,
            "title": "",
            "questions": [],
        }
    return json.loads(path.read_text(encoding="utf-8"))


def official_subject_for_number(number: int) -> str:
    if 1 <= number <= 20:
        return "소프트웨어 설계"
    if 21 <= number <= 40:
        return "소프트웨어 개발"
    if 41 <= number <= 60:
        return "데이터베이스 구축"
    if 61 <= number <= 80:
        return "프로그래밍 언어 활용"
    if 81 <= number <= 100:
        return "정보시스템 구축관리"
    return "기타"


def apply_subject_fields(question: dict[str, Any]) -> None:
    number = int(question["number"])
    current_subject = str(question.get("subject", "")).strip()
    current_topic = str(question.get("topic", "")).strip()
    official_subject = official_subject_for_number(number)

    if not current_topic:
        current_topic = current_subject if current_subject and current_subject != official_subject else official_subject

    question["subject"] = official_subject
    question["topic"] = current_topic


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def cache_key(round_number: int, parsed: ParsedQuestion, *, with_study_guide: bool = False) -> str:
    payload = {
        "round": round_number,
        "number": parsed.number,
        "rawText": parsed.raw_text,
        "withStudyGuide": with_study_guide,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def load_cache(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_cache(path: Path, cache: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def local_image_path(round_number: int, question_number: int, index: int, url: str) -> Path:
    suffix = Path(url.split("?", 1)[0]).suffix.lower() or ".png"
    if index == 0:
        name = f"round{round_number}-q{question_number}{suffix}"
    else:
        name = f"round{round_number}-q{question_number}-image{index + 1}{suffix}"
    return ROOT / "assets" / "exam" / name


def download_url_bytes(url: str) -> bytes:
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            return response.read()
    except urllib.error.URLError as error:
        reason = getattr(error, "reason", None)
        if not isinstance(reason, ssl.SSLCertVerificationError):
            raise
        print(f"warning: SSL verification failed for image URL; retrying without verification: {url}")
        context = ssl._create_unverified_context()
        with urllib.request.urlopen(url, timeout=30, context=context) as response:
            return response.read()


def download_images(parsed: ParsedQuestion, round_number: int) -> list[str]:
    local_paths: list[str] = []
    for index, url in enumerate(parsed.image_urls):
        target = local_image_path(round_number, parsed.number, index, url)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_bytes(download_url_bytes(url))
        local_paths.append(target.relative_to(ROOT).as_posix())
    return local_paths


def get_question_image_paths(question: dict[str, Any]) -> list[str]:
    paths: list[str] = []
    image = question.get("image")
    if isinstance(image, str) and image:
        paths.append(image)

    images = question.get("images")
    if isinstance(images, list):
        paths.extend(str(path) for path in images if str(path))

    return paths


def apply_local_images(question: dict[str, Any], local_images: list[str]) -> None:
    question.pop("image", None)
    question.pop("images", None)
    if not local_images:
        return
    if len(local_images) == 1:
        question["image"] = local_images[0]
    else:
        question["images"] = local_images


def validate_image_mapping(
    question: dict[str, Any],
    parsed: ParsedQuestion,
    *,
    local_images: list[str],
) -> None:
    if not parsed.image_urls:
        return

    paths = get_question_image_paths(question)
    if len(paths) != len(parsed.image_urls):
        raise ValueError(
            f"question {parsed.number}: image count mismatch "
            f"(source URLs={len(parsed.image_urls)}, json paths={len(paths)})"
        )

    if local_images and paths != local_images:
        raise ValueError(
            f"question {parsed.number}: image paths do not match downloaded local images"
        )

    missing = [path for path in paths if not (ROOT / path).exists()]
    if missing:
        raise ValueError(f"question {parsed.number}: missing local image files {missing}")


def build_prompt(
    parsed: ParsedQuestion,
    *,
    round_number: int,
    local_images: list[str],
    with_study_guide: bool,
) -> str:
    image_note = ""
    if local_images:
        image_note = "\n로컬 이미지 경로:\n" + "\n".join(f"- {path}" for path in local_images)

    study_guide_rules: list[str] = []
    if with_study_guide:
        study_guide_rules = [
            "- studyGuide: 정처기 필기 학습 중요도와 암기 포인트",
            "",
            "studyGuide 규칙:",
            "- title: 핵심 개념명",
            "- importance: 정처기 필기 출제 관점 중요도. 상/중/하 중 하나",
            "- importanceReason: 왜 그 중요도인지 1~2문장",
            "- conceptSummary: 이 문제에서 알아야 할 개념 요약 2~3문장",
            "- memorizationPoints: 암기 포인트 3~5개",
            "- examPatterns: 정처기에서 자주 나오는 출제 패턴 2~4개",
            "- memoryTip: 짧고 기억하기 쉬운 암기팁 1문장",
        ]

    return "\n".join(
        [
            "정보처리기사 객관식 문제 텍스트를 JSON 문제 객체로 변환하세요.",
            "반드시 JSON 스키마에 맞는 객체 하나만 반환하세요.",
            "정답이 명확하지 않으면 가장 타당한 답을 선택하되, answerExplanation에 불확실한 근거를 짧게 밝히세요.",
            "선택지 원문은 가능한 유지하되 명백한 OCR 오류, 띄어쓰기 오류, 괄호 누락은 자연스럽게 교정하세요.",
            "문제 본문에 소스코드, SQL, 표, 조건, 보기, 그림 설명이 있으면 question 필드에 절대 생략하지 말고 포함하세요.",
            "특히 프로그래밍 문제의 코드는 실행 결과 판단에 필요한 원문이므로 줄바꿈을 보존해 question 필드에 포함하세요.",
            "문장은 존댓말이 아니라 '~이다.', '~한다.' 형식의 설명문으로 작성하세요.",
            "",
            "필드 규칙:",
            "- number: 입력 문항 번호와 동일해야 함",
            "- subject: 공식 과목명. 문제 번호 기준으로 1~20 소프트웨어 설계, 21~40 소프트웨어 개발, 41~60 데이터베이스 구축, 61~80 프로그래밍 언어 활용, 81~100 정보시스템 구축관리 중 하나",
            "- topic: 문제 내용에 맞는 짧은 세부 주제 분류",
            "- choices: 4개",
            "- answer: 정답 선택지 번호 1~4",
            "- answerText: choices[answer - 1]와 정확히 동일",
            "- answerExplanation: 정답 설명 2~4문장",
            "- choiceExplanations: 선택지 순서대로 4개",
            *study_guide_rules,
            "",
            f"회차: {round_number}",
            f"문항 번호: {parsed.number}",
            image_note,
            "",
            "원문:",
            parsed.prompt_text,
        ]
    ).strip()


def image_parts(local_images: list[str]) -> list[Any]:
    if genai_types is None:
        return []
    parts: list[Any] = []
    for relative_path in local_images:
        path = ROOT / relative_path
        if not path.exists():
            continue
        mime_type = mimetypes.guess_type(path.name)[0] or "image/png"
        parts.append(genai_types.Part.from_bytes(data=path.read_bytes(), mime_type=mime_type))
    return parts


def is_quota_error(error: Exception) -> bool:
    if genai_errors is not None and isinstance(error, genai_errors.ClientError):
        code = getattr(error, "code", None)
        status = str(getattr(error, "status", ""))
        message = str(getattr(error, "message", ""))
        return code == 429 or "RESOURCE_EXHAUSTED" in status or "quota" in message.lower()
    text = str(error)
    return "429" in text or "RESOURCE_EXHAUSTED" in text or "quota" in text.lower()


def is_temporary_error(error: Exception) -> bool:
    if genai_errors is not None and isinstance(error, genai_errors.ServerError):
        code = getattr(error, "code", None)
        status = str(getattr(error, "status", ""))
        message = str(getattr(error, "message", ""))
        return (
            code in {500, 502, 503, 504}
            or "UNAVAILABLE" in status
            or "high demand" in message.lower()
        )
    text = str(error)
    lowered = text.lower()
    return (
        "500" in text
        or "502" in text
        or "503" in text
        or "504" in text
        or "UNAVAILABLE" in text
        or "high demand" in lowered
    )


def gemini_error_summary(error: Exception, *, max_length: int = 260) -> str:
    parts: list[str] = []
    for name in ("code", "status", "message"):
        value = getattr(error, name, None)
        if value not in (None, ""):
            parts.append(f"{name}={value}")

    if not parts:
        parts.append(str(error))

    summary = "; ".join(parts).replace("\n", " ")
    if len(summary) > max_length:
        return summary[: max_length - 3] + "..."
    return summary


def request_question(
    pool: GeminiClientPool,
    *,
    model: str,
    prompt: str,
    local_images: list[str],
    attach_images: bool,
    quota_wait_seconds: float,
    max_quota_waits: int,
) -> dict[str, Any]:
    contents: Any
    if attach_images and local_images:
        contents = [prompt, *image_parts(local_images)]
    else:
        contents = prompt

    temporary_retry_count = 0
    max_temporary_retries_per_key = 6
    quota_wait_count = 0

    while True:
        try:
            response = pool.client.models.generate_content(
                model=model,
                contents=contents,
                config={
                    "response_mime_type": "application/json",
                    "response_json_schema": QUESTION_SCHEMA,
                    "temperature": 0.1,
                },
            )
            return json.loads(response.text)
        except Exception as error:
            summary = gemini_error_summary(error)
            if is_quota_error(error):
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

            if not is_temporary_error(error):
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


def validate_question(question: dict[str, Any], expected_number: int) -> None:
    required = [
        "number",
        "subject",
        "topic",
        "question",
        "choices",
        "answer",
        "answerText",
        "answerExplanation",
        "choiceExplanations",
    ]
    missing = [key for key in required if key not in question]
    if missing:
        raise ValueError(f"question {expected_number}: missing fields {missing}")
    if int(question["number"]) != expected_number:
        raise ValueError(f"question {expected_number}: Gemini returned number {question['number']}")
    if not isinstance(question["choices"], list) or len(question["choices"]) != 4:
        raise ValueError(f"question {expected_number}: choices must have 4 items")
    answer = int(question["answer"])
    if answer < 1 or answer > 4:
        raise ValueError(f"question {expected_number}: invalid answer {answer}")
    question["answer"] = answer
    question["answerText"] = str(question["choices"][answer - 1])
    if not isinstance(question["choiceExplanations"], list) or len(question["choiceExplanations"]) != 4:
        raise ValueError(f"question {expected_number}: choiceExplanations must have 4 items")
    if "studyGuide" in question:
        validate_study_guide(question["studyGuide"], expected_number)


def validate_study_guide(guide: Any, question_number: int) -> None:
    if not isinstance(guide, dict):
        raise ValueError(f"question {question_number}: studyGuide must be an object")
    required = STUDY_GUIDE_SCHEMA["required"]
    missing = [key for key in required if key not in guide]
    if missing:
        raise ValueError(f"question {question_number}: missing studyGuide fields {missing}")
    if guide["importance"] not in {"상", "중", "하"}:
        raise ValueError(f"question {question_number}: invalid studyGuide importance {guide['importance']}")
    for key in ("memorizationPoints", "examPatterns"):
        if not isinstance(guide[key], list) or not guide[key]:
            raise ValueError(f"question {question_number}: studyGuide.{key} must be a non-empty list")


def normalize_for_comparison(text: str) -> str:
    normalized = normalize_text(text)
    normalized = re.sub(r"\s+", "", normalized)
    return normalized


def preserve_source_question_text(question: dict[str, Any], parsed: ParsedQuestion) -> None:
    if parsed.question_text:
        question["question"] = parsed.question_text


def source_has_code(text: str) -> bool:
    markers = [
        "#include",
        "int main",
        "public class",
        "static void main",
        "printf",
        "scanf",
        "System.out",
        "print(",
        "list_data",
        "dict_data",
        " = [",
        " = {",
        "SELECT ",
    ]
    normalized = text.replace("“", '"').replace("”", '"')
    return any(marker in normalized for marker in markers)


def validate_generated_against_source(question: dict[str, Any], parsed: ParsedQuestion) -> None:
    expected = normalize_for_comparison(parsed.question_text)
    actual = normalize_for_comparison(str(question.get("question", "")))
    if expected and expected not in actual:
        raise ValueError(
            f"question {parsed.number}: generated question does not preserve the source question stem"
        )

    if not source_has_code(parsed.question_text):
        return

    generated_text = str(question.get("question", ""))
    if source_has_code(generated_text):
        return

    raise ValueError(
        f"question {parsed.number}: generated question is missing source code from the input text"
    )


def validate_exam(exam: dict[str, Any]) -> None:
    questions = exam.get("questions")
    if not isinstance(questions, list):
        raise ValueError("exam.questions must be a list")
    seen: set[int] = set()
    for question in questions:
        number = int(question["number"])
        if number in seen:
            raise ValueError(f"duplicate question number: {number}")
        seen.add(number)
        validate_question(question, number)


def merge_questions(
    exam: dict[str, Any],
    generated: list[dict[str, Any]],
    *,
    overwrite: bool,
) -> dict[str, Any]:
    merged = dict(exam)
    existing_questions = list(exam.get("questions", []))
    by_number = {int(question["number"]): dict(question) for question in existing_questions}

    for question in generated:
        number = int(question["number"])
        if number in by_number and not overwrite:
            print(f"skip existing question {number}; use --overwrite to replace")
            continue
        by_number[number] = question

    merged["questions"] = [by_number[number] for number in sorted(by_number)]
    return merged


def throttle(last_request_at: float | None, requests_per_minute: float) -> float:
    if not last_request_at or requests_per_minute <= 0:
        return time.monotonic()
    min_interval = 60.0 / requests_per_minute
    elapsed = time.monotonic() - last_request_at
    if elapsed < min_interval:
        time.sleep(min_interval - elapsed)
    return time.monotonic()


def main() -> int:
    args = parse_args()
    load_dotenv_if_present(DOTENV_PATH)

    text_path = args.text or ROOT / "data" / "text" / f"round{args.round}.txt"
    exam_path = args.exam or ROOT / "data" / "exams" / f"round{args.round}.json"
    cache_path = args.cache or DEFAULT_CACHE_DIR / f"round{args.round}_text_gemini_cache.json"
    output_path = args.output or (
        exam_path if args.apply else ROOT / "data" / "exams" / f"round{args.round}.draft.json"
    )
    attach_images = bool(args.attach_images)
    download_images_enabled = bool(args.download_images or attach_images)

    if not text_path.exists():
        raise SystemExit(f"text file not found: {text_path}")

    parsed_questions = parse_text_file(text_path)
    exam = load_json(exam_path)
    if exam.get("round") in (None, ""):
        exam["round"] = args.round
    if not exam.get("title"):
        exam["title"] = f"정보처리기사 필기 {args.round}회차"
    if "questions" not in exam:
        exam["questions"] = []

    existing_numbers = {int(question["number"]) for question in exam.get("questions", [])}
    existing_last = max(existing_numbers) if existing_numbers else 0
    from_number = args.from_number if args.from_number is not None else (1 if args.all else existing_last + 1)
    to_number = args.to_number

    selected = [
        item
        for item in parsed_questions
        if item.number >= from_number and (to_number is None or item.number <= to_number)
    ]
    if not args.overwrite:
        selected = [item for item in selected if item.number not in existing_numbers]

    print(
        f"round={args.round} text_questions={len(parsed_questions)} "
        f"existing_questions={len(existing_numbers)} selected={len(selected)}"
    )
    if selected:
        print(f"selected range: {selected[0].number}..{selected[-1].number}")
        with_images = [item.number for item in selected if item.image_urls]
        if with_images:
            print(f"questions with image URLs: {with_images}")

    if not args.generate:
        print("parse-only mode; pass --generate to call Gemini")
        return 0

    pool = GeminiClientPool(collect_gemini_api_keys(args.key_pool))
    cache = load_cache(cache_path)
    generated: list[dict[str, Any]] = []
    last_request_at: float | None = None

    for parsed in selected:
        key = cache_key(args.round, parsed, with_study_guide=args.with_study_guide)
        local_images: list[str] = []
        if parsed.image_urls:
            if not download_images_enabled:
                raise ValueError(
                    f"question {parsed.number}: source has image URLs; "
                    "rerun with --download-images or --attach-images"
                )
            local_images = download_images(parsed, args.round)

        if key in cache:
            question = dict(cache[key])
            apply_subject_fields(question)
            preserve_source_question_text(question, parsed)
            apply_local_images(question, local_images)
            validate_question(question, parsed.number)
            validate_generated_against_source(question, parsed)
            validate_image_mapping(question, parsed, local_images=local_images)
            cache[key] = question
            save_cache(cache_path, cache)
            generated.append(question)
            print(f"cache hit: {parsed.number}")
            continue

        prompt = build_prompt(
            parsed,
            round_number=args.round,
            local_images=local_images,
            with_study_guide=args.with_study_guide,
        )
        last_request_at = throttle(last_request_at, args.requests_per_minute)
        print(f"Gemini: question {parsed.number} using {pool.current_key_name}")
        question = request_question(
            pool,
            model=args.model,
            prompt=prompt,
            local_images=local_images,
            attach_images=attach_images,
            quota_wait_seconds=args.quota_wait_seconds,
            max_quota_waits=args.max_quota_waits,
        )
        apply_subject_fields(question)
        preserve_source_question_text(question, parsed)
        apply_local_images(question, local_images)
        validate_question(question, parsed.number)
        validate_generated_against_source(question, parsed)
        validate_image_mapping(question, parsed, local_images=local_images)
        cache[key] = question
        save_cache(cache_path, cache)
        generated.append(question)

    merged = merge_questions(exam, generated, overwrite=args.overwrite)
    for question in merged.get("questions", []):
        apply_subject_fields(question)
    validate_exam(merged)
    write_json(output_path, merged)
    print(f"wrote: {output_path.relative_to(ROOT) if output_path.is_relative_to(ROOT) else output_path}")
    print(f"question count: {len(merged['questions'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
