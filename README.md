# Conspector — Neuro-Symbolic Math & Handwriting Pipeline

**Conspector** is an asynchronous Python Telegram bot (**aiogram 3**) that combines language models with deterministic symbolic verification (**AST Guard + SymPy**) and computer-vision page rendering to convert problem statements, PDFs, and notes into realistic handwritten notebook pages, pencil-styled plots, and 2D CAD previews.

---

## Live Telegram Interface & Computer Vision Pipeline

| Voice-to-PDF Telegram Workflow | Perspective-Aware Ink Overlay (Before / After) | Notebook Grid & Geometry Benchmark (50+ Samples) |
| :---: | :---: | :---: |
| ![Telegram Chat Flow](assets/tg_chat_flow.jpg) | ![Perspective Ink Overlay](assets/perspective_rendering.png) | ![CV Geometry Evaluation](assets/cv_dataset_grid.png) |

---

## Neuro-Symbolic Verification Architecture

Standard language model math pipelines suffer from silent arithmetic errors, dropped quadratic roots, and reward-hacking (hardcoding answers in generated code). Conspector isolates symbolic execution from text generation via `verifier.py` and `safe_expr.py`:

```text
User Prompt / PDF
       │
       ▼
Autoformalization (OpenRouter API)
       │
       ├──► [1] Static AST Guard (blocks unsafe imports & non-problem magic numbers)
       │
       ├──► [2] Sandboxed SymPy Solver (independent symbolic root extraction)
       │
       └──► [3] Round-Trip Residual Check (substitutes roots back into LHS - RHS = 0)
                   │
                   ▼
       Deterministic Rendering (Pillow + Custom .ttf + Matplotlib + ezdxf)
```

### Offline Verification Benchmark (`benchmark.py`)

Evaluated across **60 synthetic test cases** (20 valid solutions and 40 injected failure modes):

| Evaluation Category | Cases | Caught by `SymbolicVerifier` | Mechanism |
| :--- | :---: | :---: | :--- |
| Valid Algebraic Solutions | 20 | 20 / 20 passed | Exact root match (`S.Reals`) |
| Sign / Arithmetic Hallucinations | 15 | 15 / 15 caught | Independent `SymPy` solve + override |
| Dropped Quadratic Roots ($\pm x$) | 10 | 10 / 10 caught | Multi-root set equivalence check |
| Hardcoded Magic-Number Answers | 10 | 10 / 10 blocked | Static `ast.Constant` audit against prompt |
| Unsafe Module Imports (`os`, `sys`, etc.) | 5 | 5 / 5 blocked | Strict `ast.Import` allowlist |

![Failure Modes Breakdown](assets/failure_modes.png)

### Current Limitations & Known Failure Modes
- **Autoformalization Sign Inversion:** If a model translates *"3 less than x"* as `x + 3` instead of `x - 3`, both numbers (`3`, `1`) exist in the prompt text, so the AST constant check passes and SymPy solves the misformalized equation.
- **Word Problems Without Explicit Equations:** Purely textual physics or chemistry word problems without an explicit `=` expression fall back to `UNVERIFIED_TEXT` mode.

---

## Repository Structure

```text
Conspector/
├── bot.py                 # Telegram bot handlers & state machine (aiogram 3)
├── main.py                # Application entry point
├── verifier.py            # AST guard & SymPy round-trip verification engine
├── safe_expr.py           # Safe AST mathematical expression compiler
├── math_solver.py         # Solver integrated with SymbolicVerifier
├── benchmark.py           # Reproducible 60-case evaluation & chart generator
├── smoke_test.py          # Offline integration test suite
├── drawer.py              # Handwritten notebook page renderer (Pillow + .ttf)
├── graph_engine.py        # Pencil-styled Matplotlib function plotter
├── notebook_cv.py         # OpenCV notebook grid/line background analyzer
├── cad_engine.py          # Deterministic 2D DXF/PDF schematic generator
├── assets/                # Diagrams, benchmark plots & Telegram UI screenshots
├── requirements.txt
├── .env.example
└── LICENSE
```

---

## Quick Start

1. **Create a virtual environment and install dependencies:**
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # Windows: .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. **Configure environment variables:**
   ```bash
   cp .env.example .env
   ```
   Set `BOT_TOKEN` (from `@BotFather`) and optionally `OPENROUTER_API_KEY` in `.env`.

3. **Run offline smoke tests & reproduce benchmark chart:**
   ```bash
   python smoke_test.py
   python benchmark.py
   ```

4. **Start the Telegram bot:**
   ```bash
   python main.py
   ```

## License

Distributed under the **MIT License**. See [LICENSE](LICENSE) for details.
