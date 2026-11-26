"""AI に渡す文から個人を特定できる値を取り除く。"""

import re

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
_PHONE = re.compile(r"(\+?\d[\d\- ()]{8,}\d)")
_URL = re.compile(r"https?://\S+")


def mask(text: str, names: list[str] | None = None) -> str:
    """メールアドレス・電話番号・URL と、指定した氏名（姓・名それぞれ）を伏せる。"""
    text = _EMAIL.sub("［メール］", text)
    text = _URL.sub("［URL］", text)
    text = _PHONE.sub("［電話番号］", text)
    for name in names or []:
        for part in {name, *re.split(r"[\s　]+", name)}:
            if len(part) >= 2:
                text = text.replace(part, "［お客様］")
    return text


def age_band(birth_year: int | None, this_year: int) -> str | None:
    if not birth_year:
        return None
    age = this_year - birth_year
    return f"{max(age // 10 * 10, 10)}代"
