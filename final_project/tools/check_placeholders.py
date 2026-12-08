"""Pre-submission check: no unfilled link placeholders and no broken relative links in the two READMEs.

    python final_project\\tools\\check_placeholders.py        (from the repo root, any Python 3.8+, no packages)

Exits 1 and lists every problem if any of these is found in README.md or final_project/README.md:
  - a TODO_..._URL placeholder that has not been replaced (TODO_YOUTUBE_VIDEO_URL, TODO_LIVE_APP_URL)
  - one of the older placeholder names (YOUTUBE_VIDEO_LINK, HUGGINGFACE_SPACE_LINK, COLAB_LINK)
  - a relative markdown link whose target file or folder does not exist
Exits 0 when both files are clean.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FILES = [REPO / "README.md", REPO / "final_project" / "README.md"]
PLACEHOLDER = re.compile(r"\bTODO_[A-Z0-9_]+\b|\b(?:YOUTUBE_VIDEO_LINK|HUGGINGFACE_SPACE_LINK|COLAB_LINK)\b")
LINK = re.compile(r"\]\(([^)\s]+)\)")


def main() -> int:
    problems = []
    for f in FILES:
        rel = f.relative_to(REPO).as_posix()
        if not f.exists():
            problems.append(f"{rel}: file missing")
            continue
        text = f.read_text(encoding="utf-8")
        for n, line in enumerate(text.splitlines(), 1):
            for m in PLACEHOLDER.finditer(line):
                problems.append(f"{rel}:{n}: unfilled placeholder {m.group(0)}")
            for target in LINK.findall(line):
                if re.match(r"^[a-z]+:", target) or target.startswith("#"):
                    continue   # web links and in-page anchors are not checked here
                path = (f.parent / target.split("#")[0]).resolve()
                if not path.exists():
                    problems.append(f"{rel}:{n}: broken relative link {target}")
    if problems:
        print(f"{len(problems)} problem(s) to fix before submitting:")
        print("\n".join(f"  {p}" for p in problems))
        return 1
    print("both READMEs are clean: every placeholder is filled and every relative link resolves")
    return 0


if __name__ == "__main__":
    sys.exit(main())
