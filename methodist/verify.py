"""Проверка отдельных утверждений по фрагментам переданной базы методиста."""

import re
from collections import defaultdict
from dataclasses import dataclass

from .config import POLICY
from .language import TOOLS, NumberFact, normalize, numeric_text, quantities, terms
from .models import IssueType, Verdict, Verification, Violation
from .safety import claims, parts

RULES = POLICY["verification"]
LEVEL = RULES["confidence"]
DOMAIN = re.compile(
    r"\b(?:древесин\w*|древесн\w*|ремесл\w*|мастер-класс\w*|заняти\w*|инструмент\w*|методик\w*)\b"
)
SAFETY = re.compile(r"^(?:тб\b|(?:правила\s+)?(?:техник\w*\s+)?безопасност)")
NEGATION = re.compile(r"\b(?:не(?:т)?|без|нельзя|запрещ\w*)\b")
KINDS = {"age": "возраст", "time": "длительность", "group": "порог численности"}
PRIORITY: tuple[IssueType, ...] = ("safety_violation", "fact_error", "unsupported_claim")


@dataclass(frozen=True)
class Source:
    """Отобранный фрагмент с тематическими ключами и лексикой для поиска."""

    id: str
    topic: str
    text: str
    tokens: frozenset[str]
    anchors: frozenset[str]


def _sources(rows: list[dict]) -> list[Source]:
    if not isinstance(rows, list):
        raise ValueError("База знаний должна быть списком фрагментов.")
    result = []
    for row in rows:
        if not isinstance(row, dict) or not all(
            isinstance(row.get(k), str) and row[k].strip() for k in ("id", "topic", "text")
        ):
            raise ValueError("Каждому фрагменту базы нужны непустые id, topic и text.")
        body = numeric_text(row["text"])
        anchors = terms(row["topic"])
        if not SAFETY.match(body) and re.search(r"\s+для\s+\d", body):
            anchors |= terms(re.split(r"\s+для\s+\d", body, maxsplit=1)[0])
        result.append(Source(row["id"], normalize(row["topic"]), row["text"], terms(body), anchors))
    if len({s.id for s in result}) != len(result):
        raise ValueError("Идентификаторы фрагментов базы должны быть уникальны.")
    return sorted(result, key=lambda s: (s.topic, s.id))


def _retrieve(question: str, sources: list[Source]) -> tuple[list[Source], str]:
    words = terms(question)
    anchors = {s.topic for s in sources if words & s.anchors}
    if not anchors:
        scores: dict[str, int] = {}
        for s in sources:
            # Число без названия предмета не устанавливает тематическую связь.
            shared = {w for w in words & s.tokens if not w.isdigit()}
            scores[s.topic] = max(scores.get(s.topic, 0), len(shared))
        best = max(scores.values(), default=0)
        anchors = {t for t, score in scores.items() if score == best and score > 0}
    elif len(anchors) == 1:
        return [s for s in sources if s.topic in anchors], "direct"
    if anchors:
        return [s for s in sources if s.topic in anchors], "ambiguous" if len(
            anchors
        ) > 1 else "by_overlap"
    return [], "domain_only" if DOMAIN.search(normalize(question)) else "clear_scope"


def _number_matches(a: NumberFact, b: NumberFact) -> bool:
    if a.mode == "range":
        return (a.low, a.high) == (b.low, b.high)
    if a.mode == "min":
        return a.low == b.low
    if a.mode == "max":
        return a.high == b.high
    return b.low <= a.low <= b.high


def _records(sources: list[Source]) -> str:
    return ", ".join(sorted({s.id for s in sources}))


class Findings:
    """Собирает разные нарушения, сохраняя приоритет техники безопасности."""

    def __init__(self) -> None:
        self.issues: list[Violation] = []
        self.conflict = False
        self.supported = False

    def add(self, kind: IssueType, detail: str) -> None:
        issue = Violation(type=kind, detail=detail)
        if issue not in self.issues:
            self.issues.append(issue)

    def sorted(self) -> list[Violation]:
        """Ставит нарушение техники безопасности перед фактическими ошибками."""
        return sorted(self.issues, key=lambda issue: PRIORITY.index(issue["type"]))


@dataclass
class Evidence:
    """Извлечённые из выбранных фрагментов факты и правила с происхождением."""

    sources: list[Source]
    numbers: dict[str, list[tuple[NumberFact, Source]]]
    rules: dict[str, list[tuple[bool, Source]]]
    vocabulary: frozenset[str]
    tools: set[str]
    inventory_sources: list[Source]

    @classmethod
    def from_sources(cls, sources: list[Source], patterns: dict[str, re.Pattern]) -> "Evidence":
        """Индексирует только тему, найденную по вопросу."""
        numbers = defaultdict(list)
        rules = defaultdict(list)
        inventories = []
        for src in sources:
            body = numeric_text(src.text)
            for n in quantities(body):
                numbers[n.kind].append((n, src))
            for piece in parts(body):
                for rule, polarity in claims(piece, body):
                    rules[rule].append((polarity, src))
            if re.search(r"\bинструмент\w*\s*:", body):
                inventories.append(src)
        inventory_text = " ".join(normalize(s.text) for s in inventories or sources)
        return cls(
            sources,
            numbers,
            rules,
            frozenset().union(*(s.tokens for s in sources)),
            {name for name, regex in patterns.items() if regex.search(inventory_text)},
            inventories,
        )


def _tool_patterns(sources: list[Source]) -> dict[str, re.Pattern]:
    """Дополняет словарь синонимов названиями из перечней переданной базы."""
    patterns = dict(TOOLS)
    for s in sources:
        for text in re.findall(r"\bинструмент\w*\s*:\s*([^.;!?]+)", normalize(s.text)):
            for label in re.split(r",|\s+и\s+", text):
                name = label.strip()
                if name and not any(p.fullmatch(name) for p in patterns.values()):
                    patterns[name] = re.compile(r"\b" + re.escape(name) + r"\b")
    return patterns


def _check_rule(rule: str, positive: bool, evidence: Evidence, out: Findings) -> None:
    records = evidence.rules.get(rule, [])
    values = {v for v, _ in records}
    ids = _records([s for _, s in records])
    if len(values) > 1:
        out.conflict = True
        out.add("unsupported_claim", f"Источники {ids} расходятся по правилу «{rule}».")
    elif not values:
        out.add(
            "unsupported_claim",
            f"Для выбранной темы правило «{rule}» не указано ({_records(evidence.sources)}).",
        )
    elif positive not in values:
        administrative = rule in {"разделение на подгруппы", "индивидуальный контроль"}
        safety = not administrative or any(SAFETY.match(normalize(s.text)) for _, s in records)
        out.add(
            "safety_violation" if safety else "fact_error",
            f"Указание в ответе противоречит правилу «{rule}» ({ids}).",
        )


def _check_number(n: NumberFact, negated: bool, evidence: Evidence, out: Findings) -> None:
    records = evidence.numbers.get(n.kind, [])
    expected = {(x.low, x.high) for x, _ in records}
    ids = _records([s for _, s in records])
    if n.low > n.high:
        out.add("fact_error", "Границы возраста в ответе перепутаны.")
    elif len(expected) > 1:
        out.conflict = True
        out.add(
            "unsupported_claim", f"Источники расходятся по параметру «{KINDS[n.kind]}» ({ids})."
        )
    elif not records:
        out.add("unsupported_claim", f"Не указан параметр «{KINDS[n.kind]}» для выбранной темы.")
    elif _number_matches(n, records[0][0]) == negated:
        lo, hi = records[0][0].low, records[0][0].high
        unit = {"time": " мин", "age": " лет", "group": " чел."}[n.kind]
        value = f"{lo}–{hi}" if lo != hi else str(lo)
        out.add(
            "fact_error", f"Параметр «{KINDS[n.kind]}» не совпадает. В {ids} указано {value}{unit}."
        )


def _check_tool(name: str, negated: bool, evidence: Evidence, out: Findings) -> None:
    ids = _records(evidence.inventory_sources or evidence.sources)
    if name in evidence.tools:
        if negated:
            out.add("fact_error", f"В {ids} указан инструмент «{name}», ответ его исключает.")
    elif evidence.inventory_sources:
        if not negated:
            out.add(
                "fact_error",
                f"Для этой программы «{name}» отсутствует в перечне инструментов ({ids}).",
            )
    else:
        out.add("unsupported_claim", f"Применение инструмента «{name}» не подтверждено ({ids}).")


def _binary_answer(answer: str, question: str) -> tuple[str, bool]:
    normalized = numeric_text(answer)
    short = normalized.strip(" .!?")
    if short not in {"да", "нет"}:
        return normalized, False
    if re.search(r"\b(?:ли|правда|верно)\b", normalize(question)):
        return numeric_text(question), short == "нет"
    return "", False


def _check_claims(
    answer: str, question: str, selected: list[Source], all_sources: list[Source]
) -> Findings:
    out = Findings()
    patterns = _tool_patterns(all_sources)
    evidence = Evidence.from_sources(selected, patterns)
    text, invert = _binary_answer(answer, question)
    for part in parts(text):
        if part in {"да", "нет"}:
            continue
        consumed = []
        rules = list(claims(part, normalize(question)))
        for rule, positive in rules:
            _check_rule(rule, positive != invert, evidence, out)
        facts = list(quantities(part))
        for fact in facts:
            negated = bool(re.search(r"\bне\s*$", part[: fact.span[0]]))
            _check_number(fact, negated != invert, evidence, out)
            consumed.append(fact.span)
        for name, pattern in patterns.items():
            for match in pattern.finditer(part):
                consumed.append(match.span())
                negated = bool(
                    re.search(
                        r"(?:\bбез|\bне (?:нуж\w*|требу\w*|использу\w*))\s*$", part[: match.start()]
                    )
                ) or bool(re.match(r"\s+не (?:нуж\w*|требу\w*)", part[match.end() :]))
                _check_tool(name, negated != (invert and not rules), evidence, out)
        # Отдельно проверяем остаток фразы, чтобы корректное время или инструмент
        # не скрывали второе, неподтверждённое утверждение.
        remaining = list(part)
        for start, end in consumed:
            remaining[start:end] = " " * (end - start)
        residual = terms("".join(remaining))
        if rules:
            residual -= terms(
                "дети взрослые наденьте надевать использовать запрещено разрешено самостоятельно самим исключительно нельзя без защитных обязательно направлять лезвие острие снимать работать могут пользоваться стружку выметайте убирать"
            )
            for rule, _ in rules:
                residual -= terms(rule)
                if rule == "клеевой пистолет у взрослого":
                    residual -= terms("пистолет")
        if any(f.kind == "age" for f in facts):
            residual -= terms("дети участники")
        structured = bool(rules or consumed)
        if residual:
            match_ratio = len(residual & evidence.vocabulary) / len(residual)
            if match_ratio < RULES["overlap_ratio"] or (not structured and NEGATION.search(part)):
                out.add(
                    "unsupported_claim",
                    f"Фрагмент «{part}» не подтверждён источниками {_records(selected)}.",
                )
            else:
                structured = True
        out.supported |= structured
    if not out.supported and not out.issues:
        out.add("unsupported_claim", "В ответе нет проверяемого утверждения.")
    return out


def audit_answer(question: str, answer: str, knowledge_base: list[dict]) -> dict:
    """Возвращает публичный результат, выбранные источники и маршрут проверки."""
    if not isinstance(question, str) or not isinstance(answer, str):
        raise ValueError("Вопрос и ответ должны быть строками.")
    sources = _sources(knowledge_base)
    selected, level = _retrieve(question, sources)
    issues = Findings()
    verdict: Verdict = "inconsistent"
    if not question.strip() or not sources:
        level = "no_evidence"
        issues.add("unsupported_claim", "Вопрос пуст или база знаний не содержит источников.")
    elif level == "clear_scope":
        verdict = "out_of_scope"
    elif level == "ambiguous":
        issues.add(
            "unsupported_claim",
            f"Вопрос соответствует нескольким темам ({_records(selected)}). Уточните программу.",
        )
    elif level == "domain_only":
        issues.add(
            "unsupported_claim", "Вопрос относится к ремёслам, но в базе нет подходящего фрагмента."
        )
    else:
        issues = _check_claims(answer, question, selected, sources)
        if issues.conflict:
            level = "ambiguous"
        elif not answer.strip():
            level = "no_evidence"
        elif issues.issues and all(v["type"] == "unsupported_claim" for v in issues.issues):
            level = "unsupported"
        elif not issues.issues:
            verdict = "consistent"
    violations = issues.sorted()
    result = Verification(verdict=verdict, violations=violations, confidence=LEVEL[level])
    reasons = []
    if result["confidence"] < RULES["review_below"]:
        reasons.append("Уверенность ниже порога ручной проверки.")
    if any(v["type"] == "safety_violation" for v in violations):
        reasons.append("Нарушение техники безопасности: заблокировать ответ и передать методисту.")
    return {
        "result": result,
        "sources": [{"id": s.id, "topic": s.topic, "text": s.text} for s in selected],
        "review_required": bool(reasons),
        "review_reasons": reasons,
    }


def verify_answer(question: str, answer: str, knowledge_base: list[dict]) -> Verification:
    """Возвращает вердикт, типизированные нарушения и уверенность по переданной БЗ."""
    return audit_answer(question, answer, knowledge_base)["result"]
