from __future__ import annotations

import argparse
import shutil
from datetime import datetime
from pathlib import Path

import build_exam_from_text as base


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Promote data/exams/roundN.draft.json to roundN.json.")
    parser.add_argument("--round", type=int, required=True, help="Exam round number, e.g. 7.")
    parser.add_argument(
        "--draft",
        type=Path,
        help="Draft JSON path. Default: data/exams/round{round}.draft.json",
    )
    parser.add_argument(
        "--exam",
        type=Path,
        help="Target exam JSON path. Default: data/exams/round{round}.json",
    )
    parser.add_argument(
        "--backup",
        action="store_true",
        help="Backup an existing target JSON before overwriting it.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    draft_path = args.draft or base.ROOT / "data" / "exams" / f"round{args.round}.draft.json"
    exam_path = args.exam or base.ROOT / "data" / "exams" / f"round{args.round}.json"

    if not draft_path.exists():
        raise SystemExit(f"draft file not found: {draft_path}")

    draft = base.load_json(draft_path)
    if int(draft.get("round") or 0) != args.round:
        raise SystemExit(f"draft round mismatch: expected {args.round}, got {draft.get('round')}")

    base.validate_exam(draft)

    if args.backup and exam_path.exists():
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        backup_path = exam_path.with_name(f"{exam_path.stem}.{timestamp}.bak{exam_path.suffix}")
        shutil.copy2(exam_path, backup_path)
        print(f"backup: {backup_path.relative_to(base.ROOT) if backup_path.is_relative_to(base.ROOT) else backup_path}")

    base.write_json(exam_path, draft)
    print(f"applied: {draft_path.relative_to(base.ROOT) if draft_path.is_relative_to(base.ROOT) else draft_path}")
    print(f"wrote: {exam_path.relative_to(base.ROOT) if exam_path.is_relative_to(base.ROOT) else exam_path}")
    print(f"question count: {len(draft['questions'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
