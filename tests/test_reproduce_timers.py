"""reproduce.sh prints a wall-clock line; each timer must have its own start variable.

Regression: the planted-check timer once reused T0, so `total` printed smaller than `replay`.
"""

import re
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "reproduce.sh"


def test_each_timer_start_is_assigned_once():
    starts = re.findall(r"^\s*([A-Z_0-9]+)=\$\(date \+%s\)\s*$", SCRIPT.read_text(), flags=re.M)
    assert starts, "no timer starts found"
    dupes = sorted({s for s in starts if starts.count(s) > 1})
    assert not dupes, f"timer start reassigned: {dupes}"


def test_total_is_measured_from_the_script_start():
    text = SCRIPT.read_text()
    first = re.search(r"^([A-Z_0-9]+)=\$\(date \+%s\)", text, flags=re.M).group(1)
    assert re.search(rf"TOTAL_S=\$\(\( \$\(date \+%s\) - {first} \)\)", text)
