from __future__ import annotations

from collections import Counter
from pathlib import Path

import matplotlib.pyplot as plt

from verifier import SymbolicVerifier

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
ASSETS_DIR.mkdir(exist_ok=True)


def run_benchmark() -> None:
    verifier = SymbolicVerifier()
    cases = []

    for k in range(1, 21):
        problem = f"Solve the equation: 2*x - {2 * k} = 0"
        llm_out = f"Given: 2*x - {2 * k} = 0\nSolution: x = {k}\nAnswer: {k}"
        cases.append(("Valid Solutions", "eq", problem, llm_out, None))

    for k in range(1, 16):
        problem = f"Solve the equation: 3*x + {3 * k} = 0"
        llm_out = f"Given: 3*x + {3 * k} = 0\nSolution: x = {k}\nAnswer: {k}"
        cases.append(("Sign / Arithmetic Hallucination", "eq", problem, llm_out, None))

    for k in range(1, 11):
        problem = f"Solve the equation: x^2 - {k * k} = 0"
        llm_out = f"Given: x^2 - {k * k} = 0\nSolution: x = {k}\nAnswer: {k}"
        cases.append(("Dropped Quadratic Root", "eq", problem, llm_out, None))

    for k in range(1, 11):
        problem = f"Solve the equation: 5*x - {5 * k} = 0"
        bad_code = f"import sympy as sp\nfinal_answer = {k + 99}\n"
        cases.append(("AST Magic-Number Hardcode", "code", problem, bad_code, [f"5*x - {5 * k} = 0"]))

    for mod in ("os", "sys", "subprocess", "socket", "shutil"):
        problem = "Solve the equation: x - 4 = 0"
        bad_code = f"import {mod}\nfinal_answer = 4\n"
        cases.append(("AST Forbidden Import", "code", problem, bad_code, ["x - 4 = 0"]))

    stats = Counter()
    caught_by_category = Counter()
    total_by_category = Counter()

    for category, mode, problem, payload, eqs in cases:
        total_by_category[category] += 1
        if mode == "eq":
            res = verifier.verify_equation_solution(problem, payload)
        else:
            res = verifier.execute_sandboxed_code(payload, problem, eqs)

        stats[res.status] += 1
        if category != "Valid Solutions" and not res.is_valid:
            caught_by_category[category] += 1

    categories = [
        "Sign / Arithmetic\nHallucination",
        "Dropped Quadratic\nRoot",
        "AST Magic-Number\nHardcode",
        "AST Forbidden\nImport",
    ]
    raw_keys = [
        "Sign / Arithmetic Hallucination",
        "Dropped Quadratic Root",
        "AST Magic-Number Hardcode",
        "AST Forbidden Import",
    ]
    totals = [total_by_category[k] for k in raw_keys]
    caught = [caught_by_category[k] for k in raw_keys]

    plt.figure(figsize=(8.5, 4.5), dpi=150)
    x_pos = range(len(categories))
    plt.bar(x_pos, totals, width=0.55, color="#d0d7de", label="Injected Model Failures")
    plt.bar(x_pos, caught, width=0.55, color="#1a73e8", label="Caught by SymbolicVerifier")
    plt.xticks(x_pos, categories, fontsize=9)
    plt.ylabel("Number of Test Cases")
    plt.title("Neuro-Symbolic Guardrail Evaluation (N = 60 Synthetic Cases)")
    plt.legend(frameon=False)
    plt.grid(axis="y", linestyle="--", alpha=0.4)
    plt.tight_layout()

    out_path = ASSETS_DIR / "failure_modes.png"
    plt.savefig(out_path)
    plt.close()

    print(f"Saved chart to: {out_path}")
    print("\nSummary counts:", dict(stats))
    for k in raw_keys:
        print(f"- {k}: {caught_by_category[k]}/{total_by_category[k]} caught")


if __name__ == "__main__":
    run_benchmark()