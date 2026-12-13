"""Release check for copy: spelling, UK spellings, terms and legacy buttons in templates.

Run from the repo root:   python scripts/copy_check.py
Exit code 1 if it finds anything, so it can run in CI. Add words to ALLOW when a flagged word is fine.
It reads the Django templates and Python source only; it does not need a database or a running server.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "Klase" / "Klase"
ALLOW = {"klase", "analytics", "lms", "url", "faq", "ui", "sql", "er", "html", "css", "pdf", "login", "logout", "username", "email",
         "flashcards", "flashcard", "gradebook", "navbar", "sidebar", "froala", "csrf", "csit", "nav", "mailto", "admin", "django", "intro", "unpublish", "unsubmitted"}
UK = {"organis": "organiz", "enrol ": "enroll ", "enrolment": "enrollment", "colour": "color", "centre": "center",
      "programme": "program", "behaviour": "behavior", "cancelled": "canceled"}
TERMS = {r"\bLogin\b(?! activity)": "use 'Log in' for the action (the noun 'login' is fine in lowercase)",
         r"\bSign In\b|\bLog In\b": "sentence case: 'Sign in' / 'Log in'",
         r"\be-mail\b": "write 'email'",
         r"class=\"btn[ \"]": "legacy Bootstrap button: use k-btn"}


def visible_text(src):
    src = re.sub(r"<(script|style)\b.*?</\1>", " ", src, flags=re.S | re.I)
    src = re.sub(r"\{%.*?%\}|\{\{.*?\}\}|\{#.*?#\}", " ", src, flags=re.S)
    src = re.sub(r"&#?\w+;", " ", src)  # entities such as &middot;
    return re.sub(r"<[^>]+>", " ", src)


def main():
    try:
        from spellchecker import SpellChecker  # pip install pyspellchecker
        sp = SpellChecker()
        sp.word_frequency.load_words(ALLOW)
    except ImportError:
        sp = None
        print("note: pyspellchecker not installed, skipping the dictionary check")
    problems = []
    for f in sorted(ROOT.rglob("*.html")):
        if ".venv" in f.parts:
            continue
        if "tests" in f.parts or "errors" in f.parts and f.name == "_icon.html":
            continue
        raw = f.read_text(encoding="utf8", errors="replace")
        rel = f.relative_to(ROOT)
        for bad, good in UK.items():
            if bad in visible_text(raw).lower():
                problems.append(f"{rel}: UK spelling '{bad.strip()}' (use '{good.strip()}')")
        standalone = "errors" in f.parts or f.name == "login.html"  # own self-contained styles, not the k-btn component
        for pat, why in TERMS.items():
            if standalone and "btn" in pat:
                continue
            for m in re.finditer(pat, raw if "btn" in pat else visible_text(raw)):
                problems.append(f"{rel}: '{m.group(0)}' - {why}")
        if sp:
            words = {w.lower() for w in re.findall(r"[A-Za-z][a-z]{3,}", visible_text(raw))}
            for w in sorted(sp.unknown(words - ALLOW)):
                problems.append(f"{rel}: unknown word '{w}'")
    print("\n".join(problems) if problems else "copy check: no problems found")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
