from __future__ import annotations

import argparse
import html
import json
import os
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import build_exam_from_text as base


class QuestionHtmlParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.questions: list[dict[str, Any]] = []
        self._current: dict[str, Any] | None = None
        self._current_field: str | None = None
        self._current_choice: dict[str, Any] | None = None
        self._tag_stack: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = dict(attrs)
        self._tag_stack.append(tag)

        element_id = attrs_dict.get("id", "")
        page_match = re.fullmatch(r"page(\d+)", element_id)
        if tag == "div" and page_match:
            self._current = {
                "number": int(page_match.group(1)),
                "stem": "",
                "body": "",
                "choices": [],
                "image_urls": [],
            }
            self.questions.append(self._current)
            return

        if self._current is None:
            return

        class_names = set((attrs_dict.get("class") or "").split())
        if tag == "p" and "exm" in class_names:
            self._current_field = "stem"
            return

        if tag == "ul" and "in_num" in class_names:
            self._current_field = None
            return

        if tag == "li" and self._inside_choice_list():
            self._current_choice = {"text": "", "number": None, "image_urls": []}
            return

        if tag == "span" and "cir_num" in class_names and self._current_choice is not None:
            self._current_field = "choice_number"
            return

        if tag == "span" and "nu" in class_names and self._current_field == "stem":
            self._current_field = "question_number"
            return

        if tag == "p" and self._current_choice is None and self._inside_exam_part() and not self._inside_choice_list():
            if self._current_field != "stem":
                self._current_field = "body"
            return

        if tag == "img":
            src = attrs_dict.get("src")
            if src:
                url = html.unescape(src.strip())
                if self._current_choice is not None:
                    self._current_choice["image_urls"].append(url)
                    self._current_choice["text"] += f" 선택지 이미지 {len(self._current_choice['image_urls'])}"
                else:
                    self._current["image_urls"].append(url)
            return

        if tag == "br":
            self._append_text("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == "li" and self._current_choice is not None:
            text = normalize_html_text(self._current_choice["text"])
            self._current["choices"].append(text)
            self._current["image_urls"].extend(self._current_choice["image_urls"])
            self._current_choice = None

        if tag == "p" and self._current_field in {"stem", "body"}:
            self._append_text("\n")
            self._current_field = None

        if tag == "span" and self._current_field in {"choice_number", "question_number"}:
            self._current_field = "stem" if self._current_field == "question_number" else None

        for index in range(len(self._tag_stack) - 1, -1, -1):
            if self._tag_stack[index] == tag:
                del self._tag_stack[index:]
                break

    def handle_data(self, data: str) -> None:
        self._append_text(data)

    def handle_entityref(self, name: str) -> None:
        self._append_text(html.unescape(f"&{name};"))

    def handle_charref(self, name: str) -> None:
        self._append_text(html.unescape(f"&#{name};"))

    def _inside_choice_list(self) -> bool:
        return "ul" in self._tag_stack and self._current is not None

    def _inside_exam_part(self) -> bool:
        return self._current is not None

    def _append_text(self, text: str) -> None:
        if self._current is None:
            return
        if self._current_choice is not None:
            if self._current_field != "choice_number":
                self._current_choice["text"] += text
            return
        if self._current_field in {"stem", "body"}:
            self._current[self._current_field] += text


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build 정보처리기사 exam JSON from Sinagong CBT HTML."
    )
    parser.add_argument("--round", type=int, required=True, help="Exam round number, e.g. 8.")
    parser.add_argument(
        "--html",
        type=Path,
        help="Input HTML file. Default: data/html/round{round}",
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
    parser.add_argument("--from-number", type=int, help="First question number to process.")
    parser.add_argument("--to-number", type=int, help="Last question number to process.")
    parser.add_argument(
        "--all",
        action="store_true",
        help="Process every question in the HTML file instead of starting after the current JSON.",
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
        "--generate",
        action="store_true",
        help="Call Gemini and build JSON. Without this flag the script only parses and reports.",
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
        help="Gemini result cache. Default: generated/round{round}_html_gemini_cache.json",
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
        help="Throttle Gemini calls.",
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


def normalize_html_text(text: str) -> str:
    text = html.unescape(text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def parse_html_file(path: Path) -> list[base.ParsedQuestion]:
    parser = QuestionHtmlParser()
    parser.feed(path.read_text(encoding="utf-8"))

    parsed: list[base.ParsedQuestion] = []
    for item in parser.questions:
        stem = normalize_html_text(item["stem"])
        body = normalize_html_text(item["body"])
        choices = [normalize_html_text(choice) for choice in item["choices"] if normalize_html_text(choice)]
        image_urls = list(dict.fromkeys(item["image_urls"]))

        if not stem or len(choices) != 4:
            print(
                f"warning: question {item['number']} parse looks incomplete "
                f"(stem={bool(stem)}, choices={len(choices)})"
            )

        question_text = "\n\n".join(part for part in [stem, body] if part).strip()
        prompt_lines = [question_text, ""]
        for index, choice in enumerate(choices, start=1):
            prompt_lines.append(f"{index}\n{choice}")
        if image_urls:
            prompt_lines.append("")
            prompt_lines.extend(f"Image URL: {url}" for url in image_urls)

        prompt_text = "\n".join(prompt_lines).strip()
        parsed.append(
            base.ParsedQuestion(
                number=int(item["number"]),
                raw_text=prompt_text,
                prompt_text=prompt_text,
                question_text=question_text,
                image_urls=image_urls,
            )
        )

    return parsed


def main() -> int:
    args = parse_args()
    base.load_dotenv_if_present(base.DOTENV_PATH)

    html_path = args.html or base.ROOT / "data" / "html" / f"round{args.round}"
    if not html_path.exists():
        raise SystemExit(f"html file not found: {html_path}")

    exam_path = args.exam or base.ROOT / "data" / "exams" / f"round{args.round}.json"
    cache_path = args.cache or base.DEFAULT_CACHE_DIR / f"round{args.round}_html_gemini_cache.json"
    output_path = args.output or (
        exam_path if args.apply else base.ROOT / "data" / "exams" / f"round{args.round}.draft.json"
    )
    attach_images = bool(args.attach_images)
    download_images_enabled = bool(args.download_images or attach_images)

    parsed_questions = parse_html_file(html_path)
    exam = base.load_json(exam_path)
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
        f"round={args.round} html_questions={len(parsed_questions)} "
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

    pool = base.GeminiClientPool(base.collect_gemini_api_keys(args.key_pool))
    cache = base.load_cache(cache_path)
    generated: list[dict[str, Any]] = []
    last_request_at: float | None = None

    for parsed in selected:
        key = base.cache_key(args.round, parsed, with_study_guide=args.with_study_guide)
        local_images: list[str] = []
        if parsed.image_urls:
            if not download_images_enabled:
                raise ValueError(
                    f"question {parsed.number}: source has image URLs; "
                    "rerun with --download-images or --attach-images"
                )
            local_images = base.download_images(parsed, args.round)

        if key in cache:
            question = dict(cache[key])
            base.apply_subject_fields(question)
            base.preserve_source_question_text(question, parsed)
            base.apply_local_images(question, local_images)
            base.validate_question(question, parsed.number)
            base.validate_generated_against_source(question, parsed)
            base.validate_image_mapping(question, parsed, local_images=local_images)
            cache[key] = question
            base.save_cache(cache_path, cache)
            generated.append(question)
            print(f"cache hit: {parsed.number}")
            continue

        prompt = base.build_prompt(
            parsed,
            round_number=args.round,
            local_images=local_images,
            with_study_guide=args.with_study_guide,
        )
        last_request_at = base.throttle(last_request_at, args.requests_per_minute)
        print(f"Gemini: question {parsed.number} using {pool.current_key_name}")
        question = base.request_question(
            pool,
            model=args.model,
            prompt=prompt,
            local_images=local_images,
            attach_images=attach_images,
            quota_wait_seconds=args.quota_wait_seconds,
            max_quota_waits=args.max_quota_waits,
        )
        base.apply_subject_fields(question)
        base.preserve_source_question_text(question, parsed)
        base.apply_local_images(question, local_images)
        base.validate_question(question, parsed.number)
        base.validate_generated_against_source(question, parsed)
        base.validate_image_mapping(question, parsed, local_images=local_images)
        cache[key] = question
        base.save_cache(cache_path, cache)
        generated.append(question)

    merged = base.merge_questions(exam, generated, overwrite=args.overwrite)
    for question in merged.get("questions", []):
        base.apply_subject_fields(question)
    base.validate_exam(merged)
    base.write_json(output_path, merged)
    print(f"wrote: {output_path.relative_to(base.ROOT) if output_path.is_relative_to(base.ROOT) else output_path}")
    print(f"question count: {len(merged['questions'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
