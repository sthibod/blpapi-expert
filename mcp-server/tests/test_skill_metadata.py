"""Guards on the skill bundle that claude.ai enforces at upload time."""

import re
from pathlib import Path

SKILL_MD = Path(__file__).resolve().parents[2] / "blpapi-expert" / "SKILL.md"


def test_description_within_claude_ai_limit():
    text = SKILL_MD.read_text(encoding="utf-8")
    match = re.search(r"^description:\s*'(.*)'\s*$", text, re.M)
    assert match, "SKILL.md frontmatter needs a single-quoted description line"
    description = match.group(1).replace("''", "'")
    assert len(description) <= 1024, f"description is {len(description)} chars; limit is 1024"
