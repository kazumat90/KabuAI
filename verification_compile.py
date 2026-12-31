import os
import ast
import tokenize

from pathlib import Path


ROOT = Path(__file__).resolve().parent

EXCLUDED = {
    ".git",
    ".venv",
    "__pycache__",
    "data",
    "logs",
    "verification",
    "backups"
}


def main():

    count = 0
    errors = 0

    for folder, dirs, files in os.walk(ROOT):

        dirs[:] = sorted(
            d for d in dirs
            if d not in EXCLUDED
        )

        for name in sorted(files):

            if not name.endswith(".py"):
                continue

            path = Path(folder) / name
            relative = path.relative_to(ROOT)

            try:

                with tokenize.open(path) as source:

                    ast.parse(
                        source.read(),
                        filename=str(relative)
                    )

                print(f"PASS: {relative}")

            except Exception as exc:

                errors += 1

                print(
                    f"FAIL: {relative}: {exc}"
                )

            count += 1

    print()
    print(f"FILES_CHECKED: {count}")
    print(f"ERRORS: {errors}")

    return 1 if errors or count == 0 else 0


if __name__ == "__main__":

    raise SystemExit(main())
