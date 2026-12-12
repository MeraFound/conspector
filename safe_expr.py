"""Безопасное вычисление математических выражений от пользователя/ИИ.

Никакого eval/exec: выражение разбирается модулем ast и вычисляется обходом дерева,
в котором разрешены только числа, переменная x, константы, арифметика и белый список
функций numpy. Всё остальное (атрибуты, индексы, вызовы произвольных имён, импорты,
лямбды, строки, списки) — ошибка ExprError.
"""
from __future__ import annotations

import ast
import re

import numpy as np

MAX_LEN = 200
MAX_NODES = 120


class ExprError(ValueError):
    pass


FUNCS = {
    "sin": np.sin, "cos": np.cos, "tan": np.tan, "tg": np.tan, "ctg": lambda v: 1.0 / np.tan(v),
    "asin": np.arcsin, "arcsin": np.arcsin, "acos": np.arccos, "arccos": np.arccos,
    "atan": np.arctan, "arctan": np.arctan, "arctg": np.arctan,
    "sinh": np.sinh, "cosh": np.cosh, "tanh": np.tanh,
    "exp": np.exp, "ln": np.log, "log": np.log, "lg": np.log10, "log10": np.log10, "log2": np.log2,
    "sqrt": np.sqrt, "abs": np.abs, "sign": np.sign, "floor": np.floor, "ceil": np.ceil,
}
CONSTS = {"pi": float(np.pi), "e": float(np.e)}
VARS = ("x",)

_UNI = {"π": "pi", "−": "-", "–": "-", "×": "*", "·": "*", "÷": "/", "√": "sqrt", "²": "**2", "³": "**3",
        "^": "**", ",": "."}


def preprocess(src: str) -> str:
    s = (src or "").strip()
    if len(s) > MAX_LEN:
        raise ExprError("выражение слишком длинное")
    s = re.sub(r"^\s*(y|f\s*\(\s*x\s*\))\s*=\s*", "", s, flags=re.I)
    for a, b in _UNI.items():
        s = s.replace(a, b)
    s = s.replace(" ", "")
    s = s.replace("|x|", "abs(x)")
    # неявное умножение: 2x, 2(x+1), )(, )x, x(, 3sin(x), xsin(x), pi x
    s = re.sub(r"(\d)(?=[a-zA-Z(])(?![eE]\d)", r"\1*", s)
    s = re.sub(r"\)(?=[\w(])", r")*", s)
    s = re.sub(r"\b(x|pi|e)\((?!\))", r"\1*(", s)
    s = re.sub(r"\b(x|pi)(?=[a-zA-Z])", r"\1*", s)
    s = re.sub(r"(?<![\w.])(\d+\.?\d*)(?=(x|pi)\b)", r"\1*", s)
    return s


def _check(tree: ast.AST):
    n = 0
    for node in ast.walk(tree):
        n += 1
        if n > MAX_NODES:
            raise ExprError("выражение слишком сложное")
        if isinstance(node, (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Load, ast.Add, ast.Sub, ast.Mult,
                             ast.Div, ast.Pow, ast.Mod, ast.USub, ast.UAdd, ast.FloorDiv)):
            continue
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise ExprError("недопустимая константа")
            continue
        if isinstance(node, ast.Name):
            if node.id not in FUNCS and node.id not in CONSTS and node.id not in VARS:
                raise ExprError(f"неизвестное имя: {node.id}")
            continue
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in FUNCS or node.keywords \
                    or len(node.args) != 1:
                raise ExprError("недопустимый вызов функции")
            continue
        raise ExprError(f"недопустимая конструкция: {type(node).__name__}")


def compile_expr(src: str):
    """-> функция f(x: ndarray) -> ndarray. Бросает ExprError."""
    s = preprocess(src)
    if not s:
        raise ExprError("пустое выражение")
    try:
        tree = ast.parse(s, mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        raise ExprError("не удалось разобрать выражение")
    _check(tree)

    def ev(node, x):
        if isinstance(node, ast.Expression):
            return ev(node.body, x)
        if isinstance(node, ast.Constant):
            return np.float64(node.value)
        if isinstance(node, ast.Name):
            if node.id == "x":
                return x
            if node.id in CONSTS:
                return np.float64(CONSTS[node.id])
            raise ExprError("функция без аргумента")
        if isinstance(node, ast.UnaryOp):
            v = ev(node.operand, x)
            return -v if isinstance(node.op, ast.USub) else v
        if isinstance(node, ast.BinOp):
            a, b = ev(node.left, x), ev(node.right, x)
            op = node.op
            if isinstance(op, ast.Add):
                return a + b
            if isinstance(op, ast.Sub):
                return a - b
            if isinstance(op, ast.Mult):
                return a * b
            if isinstance(op, ast.Div):
                return a / b
            if isinstance(op, ast.Mod):
                return np.mod(a, b)
            if isinstance(op, ast.FloorDiv):
                return np.floor(a / b)
            if isinstance(op, ast.Pow):
                return np.power(a, np.clip(b, -50, 50))
        if isinstance(node, ast.Call):
            return FUNCS[node.func.id](ev(node.args[0], x))
        raise ExprError("недопустимая конструкция")

    def f(x):
        x = np.asarray(x, dtype=np.float64)
        with np.errstate(all="ignore"):
            y = ev(tree, x)
            y = np.asarray(y, dtype=np.float64)
            if y.shape != x.shape:
                y = np.broadcast_to(y, x.shape).copy()
        return y

    return f


def evaluate(src: str, x) -> np.ndarray:
    return compile_expr(src)(x)
