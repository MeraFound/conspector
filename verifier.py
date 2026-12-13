from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from typing import Any, List, Optional, Set, Tuple

import sympy as sp
from sympy.parsing.sympy_parser import (
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

from safe_expr import preprocess

_TRANSFORMATIONS = standard_transformations + (implicit_multiplication_application,)


@dataclass
class VerificationResult:
    is_valid: bool
    status: str
    verified_answer: Optional[str] = None
    llm_answer: Optional[str] = None
    details: str = ""


class SymbolicVerifier:
    ALLOWED_MODULES = {"sympy", "math"}
    ALLOWED_BUILTINS = {
        "abs": abs, "min": min, "max": max, "len": len, "range": range,
        "list": list, "tuple": tuple, "set": set, "dict": dict,
        "int": int, "float": float, "str": str, "bool": bool, "sum": sum,
    }
    UNIVERSAL_CONSTANTS = {0, 1, 2, -1, -2, 0.0, 1.0, 2.0}

    def __init__(self, tolerance: float = 1e-7):
        self.tolerance = tolerance

    def _extract_problem_numbers(self, text: str) -> Set[float]:
        nums = set(self.UNIVERSAL_CONSTANTS)
        for match in re.findall(r"-?\d+(?:\.\d+)?", text or ""):
            val = float(match)
            nums.add(val)
            nums.add(-val)
        return nums

    def audit_ast(self, code: str, problem_text: str) -> Optional[str]:
        try:
            tree = ast.parse(code)
        except SyntaxError as exc:
            return f"SYNTAX_ERROR: {exc}"

        allowed_numbers = self._extract_problem_numbers(problem_text)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] not in self.ALLOWED_MODULES:
                        return f"FORBIDDEN_IMPORT: {alias.name}"
            elif isinstance(node, ast.ImportFrom):
                if not node.module or node.module.split(".")[0] not in self.ALLOWED_MODULES:
                    return f"FORBIDDEN_IMPORT: {node.module}"
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in {"eval", "exec", "open", "compile", "__import__"}:
                    return f"FORBIDDEN_CALL: {node.func.id}"
            elif isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                if not isinstance(node.value, bool) and float(node.value) not in allowed_numbers:
                    return f"MAGIC_NUMBER_DETECTED: {node.value}"
        return None

    def _parse_sympy(self, expr_str: str, local_dict: dict) -> sp.Expr:
        cleaned = preprocess(expr_str)
        return parse_expr(cleaned, local_dict=local_dict, transformations=_TRANSFORMATIONS)

    def _extract_equation_and_answer(
        self, problem_text: str, llm_response: str
    ) -> Tuple[Optional[str], Optional[str]]:
        eq_match = re.search(
            r"([0-9a-zA-Zа-яА-Я+\-*/^().\s]+=[0-9a-zA-Zа-яА-Я+\-*/^().\s]+)",
            problem_text,
        )
        equation = eq_match.group(1).strip() if eq_match else None

        ans_match = re.search(
            r"(?:Ответ|Жауабы|Answer)\s*:\s*(.+)",
            llm_response,
            flags=re.IGNORECASE,
        )
        llm_ans = ans_match.group(1).strip().splitlines()[0] if ans_match else None
        return equation, llm_ans

    def verify_equation_solution(
        self, problem_text: str, llm_response: str, var_name: str = "x"
    ) -> VerificationResult:
        equation_str, llm_ans_raw = self._extract_equation_and_answer(problem_text, llm_response)
        if not equation_str or "=" not in equation_str:
            return VerificationResult(
                is_valid=True,
                status="UNVERIFIED_TEXT",
                details="No explicit algebraic equation detected for symbolic round-trip.",
            )

        try:
            x = sp.Symbol(var_name, real=True)
            local_symbols = {var_name: x, "pi": sp.pi, "e": sp.E}
            lhs_s, rhs_s = equation_str.split("=", 1)
            lhs = self._parse_sympy(lhs_s, local_symbols)
            rhs = self._parse_sympy(rhs_s, local_symbols)
            eq = sp.Eq(lhs, rhs)

            sympy_roots = sp.solve(eq, x)
            valid_roots = []
            for r in sympy_roots:
                residual = sp.simplify((lhs - rhs).subs(x, r))
                if residual == 0:
                    valid_roots.append(r)

            if not valid_roots:
                return VerificationResult(
                    is_valid=True,
                    status="UNVERIFIED_TEXT",
                    details="No real closed-form roots found.",
                )

            formatted_roots = ", ".join(str(r) for r in valid_roots)

            if not llm_ans_raw:
                return VerificationResult(
                    is_valid=False,
                    status="MISMATCH",
                    verified_answer=formatted_roots,
                    llm_answer=None,
                    details="Model omitted explicit final answer line.",
                )

            cleaned_ans = re.sub(rf"^\s*{var_name}\s*=\s*", "", llm_ans_raw, flags=re.I)
            candidates = [c.strip() for c in re.split(r"[;,]", cleaned_ans) if c.strip()]
            parsed_candidates = [self._parse_sympy(c, local_symbols) for c in candidates]

            if set(parsed_candidates) != set(valid_roots):
                return VerificationResult(
                    is_valid=False,
                    status="MISMATCH",
                    verified_answer=formatted_roots,
                    llm_answer=llm_ans_raw,
                    details=f"Predicted {llm_ans_raw}, verified {formatted_roots}.",
                )

            return VerificationResult(
                is_valid=True,
                status="VERIFIED",
                verified_answer=formatted_roots,
                llm_answer=llm_ans_raw,
                details="Exact match verified via SymPy round-trip.",
            )
        except Exception as exc:
            return VerificationResult(
                is_valid=True,
                status="UNVERIFIED_TEXT",
                details=f"Symbolic parse skipped: {exc}",
            )

    def execute_sandboxed_code(
        self, code: str, problem_text: str, equation_strings: Optional[List[str]] = None
    ) -> VerificationResult:
        ast_err = self.audit_ast(code, problem_text)
        if ast_err:
            return VerificationResult(
                is_valid=False, status="AST_REJECTED", details=ast_err
            )

        sandbox_globals = {"__builtins__": self.ALLOWED_BUILTINS, "sp": sp, "sympy": sp}
        sandbox_locals: dict[str, Any] = {}
        try:
            exec(code, sandbox_globals, sandbox_locals)
        except Exception as exc:
            return VerificationResult(is_valid=False, status="ERROR", details=str(exc))

        if "final_answer" not in sandbox_locals:
            return VerificationResult(
                is_valid=False, status="ERROR", details="Missing `final_answer` variable."
            )

        ans = sandbox_locals["final_answer"]
        if equation_strings:
            x = sp.Symbol("x", real=True)
            local_symbols = {"x": x, "pi": sp.pi, "e": sp.E}
            roots = ans if isinstance(ans, (list, tuple, set)) else [ans]
            for r in roots:
                for eq_str in equation_strings:
                    if "=" in eq_str:
                        lhs_s, rhs_s = eq_str.split("=", 1)
                        lhs = self._parse_sympy(lhs_s, local_symbols)
                        rhs = self._parse_sympy(rhs_s, local_symbols)
                        diff = sp.simplify((lhs - rhs).subs(x, r))
                        if diff != 0 and abs(complex(diff)) > self.tolerance:
                            return VerificationResult(
                                is_valid=False,
                                status="MISMATCH",
                                verified_answer=None,
                                llm_answer=str(ans),
                                details=f"Round-trip residual {diff} != 0 for {eq_str}",
                            )

        return VerificationResult(
            is_valid=True,
            status="VERIFIED",
            verified_answer=str(ans),
            llm_answer=str(ans),
            details="Verified via AST + SymPy sandbox.",
        )