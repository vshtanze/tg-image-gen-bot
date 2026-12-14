"""Первый рубеж цензуры: проверка текста промпта до постановки в очередь.

Правила — в data/stoplist.txt (по слову/фразе на строку, `*` в конце — совпадение по началу слова).
Это простой фильтр: второй рубеж — NSFW-классификатор картинки на воркере.
"""
import re
import unicodedata
from pathlib import Path

_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text).lower().replace("ё", "е")
    t = t.translate(_LEET)
    t = re.sub(r"[^\w\s]", " ", t)          # пунктуация -> пробел
    t = re.sub(r"(.)\1{2,}", r"\1\1", t)    # "nuuuude" -> "nuude"
    t = re.sub(r"\s+", " ", t).strip()
    # "n u d e" / "n.u.d.e" -> "nude": склеиваем цепочки одиночных букв
    return re.sub(r"(?<!\w)(\w)(?: (?=\w(?!\w)))", r"\1", t)


class Censor:
    def __init__(self, stoplist_path: Path):
        self._patterns: list[re.Pattern] = []
        for raw in stoplist_path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            prefix = line.endswith("*")
            term = normalize(line.rstrip("*"))
            if not term:
                continue
            body = r"\s*".join(re.escape(part) for part in term.split(" "))
            pattern = rf"(?<!\w){body}" + ("" if prefix else r"(?!\w)")
            self._patterns.append(re.compile(pattern))

    def is_blocked(self, text: str) -> bool:
        normalized = normalize(text)
        return any(p.search(normalized) for p in self._patterns)
