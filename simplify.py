"""Rule-based text simplifier for Eduable (prototype).

This is a deliberate placeholder. It does three honest, explainable things:
1. replaces hard words using a small dictionary (WORD_MAP),
2. splits long sentences at commas / conjunctions,
3. reports a readability estimate and flags edits for the teacher to check.

Swap `simplify()` for an LLM call later; keep the same return shape so the
rest of the app does not change.
"""
import re

# hard word -> easier word. Teachers can extend this list.
WORD_MAP = {
    "convert": "turn",
    "transform": "change",
    "utilize": "use",
    "approximately": "about",
    "numerous": "many",
    "demonstrate": "show",
    "photosynthesis": "photosynthesis",  # key term: keep, do not replace
    "energy": "energy",
    "glucose": "sugar",
    "chlorophyll": "the green part of the leaf",
    "organisms": "living things",
    "precipitation": "rain",
    "evaporation": "water turning into vapour",
    "consequently": "so",
    "therefore": "so",
    "however": "but",
    "additionally": "also",
    "obtain": "get",
    "require": "need",
    "sufficient": "enough",
    "commence": "start",
}

# Words that must never be replaced (subject terms the student must learn).
KEEP_TERMS = {"photosynthesis", "energy", "oxygen", "carbon dioxide"}

GRADE_MAX_WORDS = {3: 8, 4: 10, 5: 12, 6: 14, 7: 16, 8: 18, 9: 20, 10: 22}


def split_sentences(text):
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def count_syllables(word):
    word = re.sub(r"[^a-z]", "", word.lower())
    if not word:
        return 0
    groups = re.findall(r"[aeiouy]+", word)
    n = len(groups)
    if word.endswith("e") and n > 1:
        n -= 1
    return max(n, 1)


def readability(text):
    """Flesch-Kincaid grade level. Rough guide only, not a verdict."""
    sentences = split_sentences(text)
    words = re.findall(r"[A-Za-z']+", text)
    if not sentences or not words:
        return 0.0
    syllables = sum(count_syllables(w) for w in words)
    grade = 0.39 * (len(words) / len(sentences)) + 11.8 * (syllables / len(words)) - 15.59
    return round(max(grade, 0.0), 1)


def _replace_words(sentence, changes):
    def swap(match):
        word = match.group(0)
        low = word.lower()
        new = WORD_MAP.get(low)
        if new and low not in KEEP_TERMS and new != low:
            changes.append({"from": word, "to": new, "kind": "word"})
            return new.capitalize() if word[0].isupper() else new
        return word

    return re.sub(r"[A-Za-z]+", swap, sentence)


MIN_PIECE_WORDS = 5


def _split_long(sentence, max_words, changes):
    """Split only at clean clause boundaries: '; ' or ', and/but/so '.

    Both halves must be long enough to be full clauses. If no clean cut exists
    the sentence is left whole and flagged: a rule can't split it safely
    (e.g. '..., using X to do Y' would leave a fragment). Real splitting
    needs a language model plus teacher review.
    """
    words = sentence.split()
    if len(words) <= max_words:
        return [sentence]
    body = sentence.rstrip(".!?")
    pieces = re.split(r";\s+|,\s+(?:and|but|so)\s+", body)
    pieces = [p.strip() for p in pieces if p.strip()]
    if len(pieces) < 2 or any(len(p.split()) < MIN_PIECE_WORDS for p in pieces):
        changes.append({"from": sentence, "to": sentence, "kind": "long", "words": len(words)})
        return [sentence]
    out = [p[0].upper() + p[1:] + "." for p in pieces]
    changes.append({"from": sentence, "to": " ".join(out), "kind": "split"})
    return out


def simplify(text, grade=5):
    """Return dict: simplified text, per-sentence review flags, grade levels."""
    max_words = GRADE_MAX_WORDS.get(int(grade), 12)
    sentences = split_sentences(text)
    result_sentences = []
    flags = []
    for idx, sent in enumerate(sentences):
        changes = []
        replaced = _replace_words(sent, changes)
        pieces = _split_long(replaced, max_words, changes)
        result_sentences.extend(pieces)
        word_changes = [c for c in changes if c["kind"] == "word"]
        long_changes = [c for c in changes if c["kind"] == "long"]
        if long_changes:
            flags.append(
                {
                    "sentence_index": idx,
                    "original": sent,
                    "reason": f"Long sentence ({long_changes[0]['words']} words) left as written. "
                    "Please split it by hand for this grade.",
                }
            )
        if word_changes:
            flags.append(
                {
                    "sentence_index": idx,
                    "original": sent,
                    "reason": "Words replaced: "
                    + ", ".join(f'"{c["from"]}" -> "{c["to"]}"' for c in word_changes)
                    + ". Check the meaning is still exact.",
                }
            )
    simplified = " ".join(result_sentences)
    return {
        "simplified": simplified,
        "flags": flags,
        "grade_before": readability(text),
        "grade_after": readability(simplified),
        "target_grade": int(grade),
    }
