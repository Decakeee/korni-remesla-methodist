"""Нормализация русского текста, предметный словарь и разбор числовых утверждений."""

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache

DASHES = str.maketrans({ch: "-" for ch in "–—−‑‐‒"})


def normalize(text: str) -> str:
    """Сводит варианты дефиса, Ё и пробельные символы к единому написанию."""
    return " ".join(
        unicodedata.normalize("NFKC", text).casefold().replace("ё", "е").translate(DASHES).split()
    )


# Синонимы описывают язык предметной области. Списки разрешённых инструментов
# и числовые нормы ниже не задаются: они извлекаются из переданных материалов.
TOOL_PATTERNS = {
    "нож-копировальник": r"нож\w*[\s-]+копировальник\w*",
    "молоток": r"молот(?:ок|к\w*)",
    "стусло": r"стусл\w*",
    "ножницы": r"ножниц\w*",
    "клеевой пистолет": r"(?:термо)?пистолет\w*\s+(?:для\s+клея|клеев\w*)|клеев\w*\s+пистолет\w*|термопистолет\w*",
    "клей ПВА": r"кле[йяею]\s+пва|пва[\s-]+кле[йяею]",
    "шаблоны": r"шаблон\w*",
    "лобзик": r"лобзик\w*",
    "наждачная бумага": r"наждачн\w*\s+бумаг\w*|наждачк\w*",
    "акриловые краски": r"акрилов\w*\s+краск\w*|краск\w*\s+акрилов\w*",
    "лист бересты": r"лист\w*\s+берест\w*",
}
TOOLS = {name: re.compile(r"\b(?:" + expr + r")\b") for name, expr in TOOL_PATTERNS.items()}

ALIASES = {
    "сосна": r"сосн\w*",
    "дуб": r"дуб(?:ов\w*|а|у|ом|е|ы)?",
    "береза": r"берез\w*|берест\w*",
    "ель": r"ел(?:ов\w*|ь|и|ью|ям|ями)",
    "липа": r"лип(?:а|ы|е|у|ой|ов\w*)",
    "резьба": r"резьб\w*",
    "плетение": r"плетени\w*|плести|плетен\w*",
    "прут": r"прут\w*",
    "роспись": r"роспис\w*|распис\w*|расписыва\w*",
    "выпиловка": r"выпил\w*",
    "мозаика": r"мозаик\w*",
    "группа": r"групп\w*",
    "подгруппа": r"подгрупп\w*",
    "делить": r"(?:раз|по)?дели\w*|разбей\w*|разби\w*",
    "проверить": r"прове(?:р|ря)\w*|осмотр\w*",
    "закрепить": r"(?:за|при)?креп\w*|(?:за)?фиксир\w*",
    "ребенок": r"дет(?:и|ей|ям|ьми|ский|ского)|реб[её]н\w*|ребят\w*",
    "перчатки": r"перчат\w*",
    "струбцина": r"струбцин\w*",
    "взрослый": r"взросл\w*",
    "индивидуальный": r"индивидуальн\w*|персональн\w*",
    "контроль": r"контрол\w*",
    "нож": r"нож(?:а|ом|у|е)?",
}
LANG_WORDS = [(word, re.compile(r"\b(?:" + expr + r")\b")) for word, expr in ALIASES.items()]
STOP = set(
    """а без бы был быть в во вот всего вы где да для до его ее если еще за и из или им их к как
какая какие каких какой какого какую каждого каждому каждый количество ли можно могут мы на над надо
нам нас не него нельзя нет ни но нужен нужна нужно нужны нужны необходимые необходим необходимы
обязательно обычно он она они о об от перед по под пожалуйста при про с сами сам самостоятельно
со так также там то того только у уже через чем человека человек участников участника это эту я
зачем чего что чтобы сколько ваш ваши ее всю ли все детям""".split()
)
FILLER = re.compile(
    r"^(?:заняти|программ[аеуыой]|урок|мастер-класс|"
    r"дли(?:т|те)|продолжител|занима[ею]|рассчита|подход|возраст|"
    r"рекоменд|использ|пользо|нужн|потребу|понадоб|требу|ука[зж]|"
    r"проведен|проводи|обеспеч|работа|держи|долж|может|можн|следу|делае|"
    r"минут|час(?:а|ов)?$|инструмент|правил|техник|безопасност|необход|тб$)"
)
ENDING = re.compile(
    r"(иями|ами|ями|ыми|ими|ого|его|ому|ему|ую|юю|ый|ий|ая|яя|ое|ее|ие|ые|ом|ем|ой|ов|ей|ах|ях|ам|ям|ы|и|а|е|у|ю|ь|я)$"
)


@lru_cache(maxsize=2048)
def stem(word: str) -> str:
    """Снимает одно окончание; короткие основы и числа сохраняются."""
    if len(word) <= 3:
        return word
    stripped = ENDING.sub("", word)
    return stripped if len(stripped) >= 3 else word


def tool_key(value: str) -> str:
    """Канонический ключ инструмента; неизвестные названия тоже поддерживаются."""
    value = normalize(value)
    return next((k for k, p in TOOLS.items() if p.fullmatch(value)), value)


def terms(text: str) -> frozenset[str]:
    """Возвращает значимые слова фразы с учётом предметных синонимов."""
    text = normalize(text)
    for i, pattern in enumerate(TOOLS.values()):
        text = pattern.sub(f" tool{i} ", text)
    for word, pattern in LANG_WORDS:
        text = pattern.sub(word, text)
    return frozenset(
        stem(w)
        for w in re.findall(r"[a-zа-я0-9]+", text)
        if len(w) > 1 and w not in STOP and not FILLER.match(w)
    )


AGE_FACT = re.compile(
    r"(?<![\d.,])(?:(от|с|до)\s+)?(\d+)(?:\s*(?:-|до)\s*(\d+))?"
    r"\s*(?:лет(?:н\w*)?|год(?:а|ов)?|года)\b"
)
AMOUNT = r"\d+(?:[.,]\d+)?"
TIME_FACT = re.compile(
    rf"(?<![\d.,])(?:({AMOUNT})\s*(?:час(?:а|ов)?|ч)\b"
    rf"(?:\s*(?:и\s*)?({AMOUNT})\s*(?:минут\w*|мин)\b)?"
    rf"|({AMOUNT})\s*(?:минут\w*|мин)\b)"
)
GROUP_LIMIT = re.compile(r"(?:более|больше|свыше)\s+(\d+)\s+(?:человек|детей|участник\w*)")


@dataclass(frozen=True)
class NumberFact:
    """Числовое утверждение и интервал в нормализованном тексте."""

    kind: str
    low: Decimal
    high: Decimal
    mode: str
    span: tuple[int, int]


def quantities(text: str) -> Iterator[NumberFact]:
    """Извлекает возраст, длительность в минутах и порог численности."""
    for match in AGE_FACT.finditer(text):
        lo, hi = Decimal(match[2]), Decimal(match[3] or match[2])
        mode = (
            "range" if match[3] else {"с": "min", "от": "min", "до": "max"}.get(match[1], "point")
        )
        yield NumberFact("age", lo, hi, mode, match.span())
    for match in TIME_FACT.finditer(text):
        h, m, only_m = (Decimal((x or "0").replace(",", ".")) for x in match.groups())
        minutes = h * 60 + m + only_m
        yield NumberFact("time", minutes, minutes, "point", match.span())
    for match in GROUP_LIMIT.finditer(text):
        n = Decimal(match[1])
        yield NumberFact("group", n, n, "point", match.span())


def numeric_text(text: str) -> str:
    """Приводит запись часов словами к числам, не изменяя факты источника."""
    return re.sub(
        r"\b(?:полтора|полторы)\s+час\w*",
        "1.5 часа",
        re.sub(r"\bполчаса\b", "30 минут", normalize(text)),
    )
