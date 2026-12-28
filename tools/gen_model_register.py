"""Generate the engineering validation documentation from the registry metadata (eng/metadata.py).

    python tools/gen_model_register.py           write docs/validation/MODEL_REGISTER.md and the summary in docs/VALIDATION.md
    python tools/gen_model_register.py --check   exit 1 if either is out of date (used by the tests)
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from eng import registry  # noqa: E402

VALIDATION = os.path.join(ROOT, "docs", "VALIDATION.md")
REGISTER = os.path.join(ROOT, registry.REGISTER_PATH)


def validation_text(current: str) -> str:
    begin, end = registry.SUMMARY_BEGIN, registry.SUMMARY_END
    if begin not in current or end not in current:
        raise SystemExit(f"{VALIDATION} has no model-register markers")
    head, rest = current.split(begin, 1)
    _, tail = rest.split(end, 1)
    return f"{head}{begin}\n{registry.summary_markdown()}\n{end}{tail}"


def main(check: bool) -> int:
    with open(VALIDATION, encoding="utf-8") as f:
        val_now = f.read()
    reg_now = open(REGISTER, encoding="utf-8").read() if os.path.exists(REGISTER) else ""
    val_new, reg_new = validation_text(val_now), registry.register_markdown()
    stale = [p for p, a, b in ((VALIDATION, val_now, val_new), (REGISTER, reg_now, reg_new)) if a != b]
    if check:
        for p in stale:
            print(f"out of date: {os.path.relpath(p, ROOT)} (run python tools/gen_model_register.py)")
        return 1 if stale else 0
    os.makedirs(os.path.dirname(REGISTER), exist_ok=True)
    for p, text in ((VALIDATION, val_new), (REGISTER, reg_new)):
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    print(f"wrote {os.path.relpath(REGISTER, ROOT)} and the summary in {os.path.relpath(VALIDATION, ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv))
