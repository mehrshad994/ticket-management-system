
import argparse
import json
import sys

from pathlib import Path

from ai.client import LLMClient

from ai.evaluation import load_cases, run_evaluation

from utils.exceptions import LLMError


PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_DATASET = (
    PROJECT_ROOT / "evals" / "triage_dataset.jsonl"
)


def main():

    parser = argparse.ArgumentParser(
        description="Evaluate triage against a labelled dataset."
    )

    parser.add_argument(
        "--dataset",
        default=str(DEFAULT_DATASET),
        help="Path to a JSONL dataset."
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Evaluate only the first N cases."
    )

    parser.add_argument(
        "--show-mismatches",
        action="store_true",
        help="Print every mismatch with model reasoning."
    )

    parser.add_argument(
        "--only",
        default=None,
        help="Comma-separated ticket_ids to evaluate."
    )

    parser.add_argument(
        "--rate-limit-retries",
        type=int,
        default=2,
        help="Extra attempts per case after HTTP 429."
    )

    parser.add_argument(
        "--rate-limit-delay",
        type=float,
        default=20.0,
        help="Seconds to wait before a 429 retry."
    )

    arguments = parser.parse_args()

    try:
        cases = load_cases(arguments.dataset)

    except (OSError, ValueError) as error:
        print(f"Dataset error: {error}")
        return 1

    if arguments.only:

        wanted = {
            int(value)
            for value in arguments.only.split(",")
            if value.strip()
        }

        cases = [
            case for case in cases
            if case.ticket_id in wanted
        ]

        if not cases:
            print(f"No cases match ids: {arguments.only}")
            return 1

    if arguments.limit is not None:
        cases = cases[:arguments.limit]

    try:
        client = LLMClient.from_environment()

    except LLMError as error:
        print(f"Configuration error: {error}")
        return 1

    print(f"Model:    {client.model}")
    print(f"Provider: {client.provider}")
    print(f"Cases:    {len(cases)}")
    print("")

    try:
        report = run_evaluation(
            client,
            cases,
            rate_limit_retries=arguments.rate_limit_retries,
            rate_limit_delay=arguments.rate_limit_delay
        )

    except LLMError as error:
        print(f"Evaluation failed: {error}")
        return 1

    finally:
        client.close()

    print(json.dumps(
        report.as_dict(),
        indent=2,
        ensure_ascii=False
    ))

    if arguments.show_mismatches:
        print("")
        print("MISMATCHES")

        for entry in report.mismatches:
            print(f"  - {entry}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
