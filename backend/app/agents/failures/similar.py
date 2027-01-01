"""How alike two bug reports are by their words. Used when no model can judge it."""

import re

_COMMON = set(
    "a an and are as at be but by can could did do does doesn for from get has have how if in into is isn it its "
    "me my no not of on or our please should so than that the their then there this to was we were when which "
    "while will with you your bug error issue problem fails failed failing".split()
)


def _words(text: str) -> set[str]:
    words = re.findall(r"[a-z]+|\d+", text.lower().replace("'", ""))
    return {re.sub(r"(ing|ed|es|s)$", "", w) if len(w) > 4 else w for w in words} - _COMMON


def _places(text: str) -> set[str]:
    return {
        re.sub(r"/[\d{*][^/\s]*", "/*", p).rstrip("/.,:")
        for p in re.findall(r"(?<!:)(?<!/)(/[a-z][\w/{}*-]+)", text.lower())
    }


def probability(new_title: str, new_text: str, old_title: str, old_text: str) -> int:
    """0 to 85. Words alone never prove that two reports are the same."""
    title, old = _words(new_title), _words(old_title)
    if not title or not old:
        return 0
    titles = len(title & old) / max(min(len(title), len(old)), 3)  # one shared word says little
    everything, old_all = title | _words(new_text), old | _words(old_text)
    bodies = len(everything & old_all) / min(len(everything), len(old_all))
    score = 0.65 * titles + 0.35 * bodies
    places, old_places = _places(f"{new_title} {new_text}"), _places(f"{old_title} {old_text}")
    if places and old_places:
        score += 0.1 if places & old_places else -0.25
    return round(85 * min(max(score, 0), 1))
