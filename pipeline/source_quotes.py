"""Whether a number an editor wrote is in the source sentence it quotes.

The Playbook (``evidence.quote``) and the recaps (``do_this_quote``) copy the
source's sentence next to a claim, and their validators refuse a number that
sentence does not hold. A number matches in any format of the same value.
Stdlib only: the routines run it without extra installs.
"""

from __future__ import annotations

import re
from typing import NamedTuple


_SCALE = {
    "k": 1e3, "K": 1e3, "thousand": 1e3, "M": 1e6, "mn": 1e6, "million": 1e6,
    "B": 1e9, "bn": 1e9, "billion": 1e9, "T": 1e12, "trillion": 1e12,
}
_SECONDS = {
    **dict.fromkeys(("ms", "msec", "millisecond", "milliseconds"), 1e-3),
    **dict.fromkeys(("s", "sec", "secs", "second", "seconds"), 1.0),
    **dict.fromkeys(("min", "mins", "minute", "minutes"), 60.0),
    **dict.fromkeys(("h", "hr", "hrs", "hour", "hours"), 3600.0),
    **dict.fromkeys(("day", "days"), 86400.0),
    **dict.fromkeys(("week", "weeks"), 7 * 86400.0),
    **dict.fromkeys(("month", "months"), 30 * 86400.0),
    **dict.fromkeys(("year", "years"), 365 * 86400.0),
}
_PERCENT = {"%", "percent", "pct"}
_TIMES = {"x", "X", "×", "times", "fold"}
_NOT_A_COUNT = {"st", "nd", "rd", "th", "D", "xx"}
_ONES = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_WORD_VALUES = {w: i for i, w in enumerate(_ONES, 1)} | {w: 10 * i for i, w in enumerate(_TENS, 2)}
_NUMBER_WORD_RE = re.compile(
    rf"\b(?:({'|'.join(_TENS)})[- ]({'|'.join(_ONES[:9])})|({'|'.join(sorted(_WORD_VALUES, key=len, reverse=True))}))\b",
    re.IGNORECASE,
)
# What a quote says in a word and a card may write as a number.
_WORD_FIGURES = (
    (r"half|halv\w+", "50% 2x"), (r"doubl\w+|twice", "2x 100%"), (r"tripl\w+", "3x 200%"),
    (r"thirds?", "33%"), (r"quarter", "25%"), (r"tenfold|order of magnitude", "10x"),
    (r"eightfold", "8x"), (r"zero|no", "0"), (r"a hundred", "100"), (r"a million", "1000000"),
)
_DATE_OR_RELEASE_RE = re.compile(r"\b\d{4}-\d{2}(?:-\d{2})?\b|\b\d+(?:\.\d+){2,}\b|\b24/7\b")
_NUMBER_RE = re.compile(r"(?P<usd>\$)?(?<![\w.@^])(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)")
_SUFFIX_RE = re.compile(r"\+?[\s-]{0,2}([A-Za-z]+|[%×])")
_RANGE_RE = re.compile(r"\s?(?:-|–|—|to)\s?(?=\$?\d)")
# A digit joined to a name (GPT-6.1, Qwen2.5-7B) is part of the name; "sub-100ms" is a figure.
_JOINED_TO_NAME_RE = re.compile(r"(?<![\w.-])(?!sub-)[A-Za-z][\w.-]*-$")
_NAME_BEFORE_RE = re.compile(r"(?:^|[\s(\"'])([\w.-]*[A-Z][\w.-]*|version|python|release)\s$")
_SIZED_MODEL_RE = re.compile(r"[A-Z][\w.-]*\s\d+(?:\.\d+)?\s$")  # the "8B" of "Granite 4.1 8B"
# Capitalized only because they open a sentence, so a digit after them is a figure.
_OPENERS = frozenset(
    "A About Across After All An And Around At Average Before Between But By Cut Cuts Each Every Fewer For From In It "
    "Its Just Keep Median Nearly Of On Only Or Over Roughly Run Runs Start Than That The Their These They This Those To "
    "Top Under Up Use Uses Using With Within".split()
)


class Figure(NamedTuple):
    text: str
    number: float  # as written, with its scale: "2.5 million" is 2_500_000
    kind: str | None  # "percent", "times", "time", "usd", or None when no unit says
    unit: float  # seconds per unit for a time, else 1
    tolerance: float  # half of the last digit written

    def is_in(self, other: "Figure") -> bool:
        if self.kind and other.kind and self.kind != other.kind:
            return False
        ours, theirs, slack = self.number, other.number, self.tolerance
        if self.kind == other.kind == "time":
            ours, theirs, slack = ours * self.unit, theirs * other.unit, slack * self.unit
        return abs(ours - theirs) <= max(min(slack, 0.05 * abs(ours)), 1e-9)


def _plain(text: str) -> str:
    text = _DATE_OR_RELEASE_RE.sub(" ", re.sub("[\u2010\u2011\u2212]", "-", text))
    return re.sub("[\u00a0\u2009\u202f]", " ", text)


def figures(text: str, *, skip_names: bool) -> list[Figure]:
    """The numbers ``text`` states. ``skip_names`` drops a number that follows a name ("Opus 4.8")."""
    text = _plain(text)
    found: list[Figure] = []
    following: tuple[int, str | None, float] | None = None  # start, kind and unit of the number to the right
    for match in reversed(list(_NUMBER_RE.finditer(text))):
        written, end = match["num"], match.end()
        number = float(written.replace(",", ""))
        tolerance = 0.5 * 10.0 ** -len(written.partition(".")[2])
        kind, unit = ("usd" if match["usd"] else None), 1.0
        suffix = _SUFFIX_RE.match(text, end)
        glued = bool(suffix) and suffix.start(1) == end
        if glued and suffix[1] in _NOT_A_COUNT:
            continue
        if suffix and suffix[1] in _SCALE:
            number, tolerance, end = number * _SCALE[suffix[1]], tolerance * _SCALE[suffix[1]], suffix.end()
            suffix = _SUFFIX_RE.match(text, end)
        if suffix and not kind:
            word = suffix[1]
            if word in _PERCENT:
                kind = "percent"
            elif word in _TIMES:
                kind = "times"
            elif word in _SECONDS:
                kind, unit = "time", _SECONDS[word]
        joined = _RANGE_RE.match(text, end)
        if kind is None and joined and following and joined.end() == following[0]:
            kind, unit = following[1:]
        following = (match.start(), kind, unit)
        if kind is None and re.fullmatch(r"(?:19|20)\d\d", written):
            continue
        before = text[: match.start()]
        if _JOINED_TO_NAME_RE.search(before):
            continue
        name = _NAME_BEFORE_RE.search(before)
        if skip_names and kind in (None, "time") and name and name[1] not in _OPENERS:
            continue
        if skip_names and text[match.end() : end] == "B" and _SIZED_MODEL_RE.search(before):
            continue
        if suffix and kind in ("percent", "times", "time"):
            end = max(end, suffix.end())
        found.append(Figure(text[match.start() : end].strip(), number, kind, unit, tolerance))
    return found[::-1]


def quote_figures(quote: str) -> list[Figure]:
    def digits(match: re.Match) -> str:
        tens, ones, single = match.groups()
        return str(_WORD_VALUES[single.lower()] if single else _WORD_VALUES[tens.lower()] + _WORD_VALUES[ones.lower()])

    extra = " ".join(said for pattern, said in _WORD_FIGURES if re.search(rf"\b(?:{pattern})\b", quote, re.IGNORECASE))
    return figures(_NUMBER_WORD_RE.sub(digits, quote), skip_names=False) + figures(extra, skip_names=False)


def missing_figures(text: str, quote: str) -> list[str]:
    """The figures ``text`` states that ``quote`` does not. A number that belongs to a name ("Opus 4.8") is not one."""
    quoted = quote_figures(quote)
    return [f.text for f in figures(text, skip_names=True) if not any(f.is_in(q) for q in quoted)]


_NUMERAL_RE = re.compile(r"\d+(?:[.,]\d+)*")


def missing_numbers(text: str, quote: str) -> list[str]:
    """Every number in ``text`` that ``quote`` does not state, versions and numbers inside names included."""
    quoted, written = quote_figures(quote), set(_NUMERAL_RE.findall(quote))

    def is_stated(figure: Figure) -> bool:
        if _NUMERAL_RE.fullmatch(figure.text):  # may be a version, which nobody rounds
            return any(figure.number == q.number for q in quoted)
        return any(figure.is_in(q) for q in quoted)

    stated = [number for f in figures(text, skip_names=False) if is_stated(f) for number in _NUMERAL_RE.findall(f.text)]

    def supported(number: str) -> bool:
        # "2.2" is the release the quote writes as "2.2.0".
        release = "." in number and any(w.startswith(f"{number}.") for w in written)
        return number in written or number in stated or release

    return [n for n in dict.fromkeys(_NUMERAL_RE.findall(text)) if not supported(n)]
