"""Non-destructive student identity entry: never forge checker signatures/dates."""
from __future__ import annotations
import re
from dataclasses import dataclass

_GROUP=re.compile(r'^\d{2}-\d{3}-\d{2}-\d{2}$')

@dataclass(frozen=True)
class StudentStamp:
    variant:int
    author:str
    checker:str
    group:str


def parse_cadexample(command:str,telegram_user:str='Учебный образец')->StudentStamp:
    """Example: /cadexample 26 | Турбаев Тимур | Ногай А.А. | 05-062-26-21"""
    raw=command.split(maxsplit=1)
    if len(raw)<2:raise ValueError('Формат: /cadexample 1 | ФИО | Проверил | 05-062-26-21')
    chunks=[s.strip() for s in raw[1].split('|')]
    try:var=int(chunks[0])
    except ValueError:raise ValueError('Вариант должен быть числом')
    if var not in (1,26):raise ValueError('В демонстрационном режиме поддерживаются варианты 1 и 26')
    author=chunks[1] if len(chunks)>1 and chunks[1] else telegram_user.strip()
    checker=chunks[2] if len(chunks)>2 else ''
    group=chunks[3] if len(chunks)>3 and chunks[3] else '05-062-26-21'
    for name,s,max_chars in [('ФИО',author,64),('Проверил',checker,64)]:
        if '\n' in s or '\r' in s or len(s)>max_chars:raise ValueError(f'Неверное поле {name}')
    if not _GROUP.fullmatch(group):raise ValueError('Группа должна иметь формат 05-062-26-21')
    return StudentStamp(var,author,checker,group)
