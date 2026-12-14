import re

SEPARATORS = re.compile(r"[\s,，、;；]+")
HALFWIDTH = str.maketrans({chr(code): chr(code - 0xFEE0) for code in range(0xFF01, 0xFF5F)})


def is_correct(kind, expected, answer):
    if not answer.strip():
        return False
    if kind == "single":
        return answer.strip() == expected.strip()
    if kind == "multiple":
        return set(SEPARATORS.sub("", answer.upper())) == set(expected)
    return "".join(answer.translate(HALFWIDTH).split()) == "".join(expected.translate(HALFWIDTH).split())


def total_score(correct_count, question_count):
    return round(100 * correct_count / question_count, 1)
