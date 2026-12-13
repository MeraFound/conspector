import os
import tempfile
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
CACHE_DIR = PROJECT_DIR / ".runtime_cache"
CACHE_DIR.mkdir(exist_ok=True)
os.environ.setdefault("MPLCONFIGDIR", str(CACHE_DIR / "matplotlib"))
os.environ.setdefault("XDG_CACHE_HOME", str(CACHE_DIR))
os.environ.setdefault("BOT_TOKEN", "123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijk")
os.environ.setdefault("PRIMARY_ADMIN_ID", "1")

from bot import parse_content_and_graphs
from cad_engine import generate_schematic_vector, CADSpecNotSupported
from cad_parametric import generate_from_request
from drawer import generate_handwritten_pages
from graph_engine import generate_function_graph
from verifier import SymbolicVerifier


def main() -> None:
    output_dir = PROJECT_DIR / "downloads"
    output_dir.mkdir(exist_ok=True)

    graph = generate_function_graph("sin(x)")
    assert graph is not None and graph.width > 100

    data = parse_content_and_graphs(
        "Sample handwriting check\n[GRAPH: sin(x)]\n\n| x | y |\n|---|---|\n| 1 | 2 |"
    )
    pages = generate_handwritten_pages(
        data,
        str(PROJECT_DIR / "mera.ttf"),
        notebook_type="bg_grid",
    )
    assert pages and all(page.width > 0 and page.height > 0 for page in pages)

    exactly_one_page = generate_handwritten_pages(
        [{"type": "text", "content": "\n".join(["Line"] * 22)}],
        str(PROJECT_DIR / "mera.ttf"),
        notebook_type="bg_grid",
    )
    assert len(exactly_one_page) == 1, "A trailing blank page was generated"

    with tempfile.TemporaryDirectory(dir=output_dir) as temp_dir:
        prefix = str(Path(temp_dir) / "cad_test")
        try:
            generate_schematic_vector(prefix, description="ESP32 and I2C sensor")
        except CADSpecNotSupported:
            pass
        else:
            raise AssertionError("CAD must reject fabricated circuits")
        gear = generate_from_request(prefix, "Spur gear with 15 teeth and 80 mm diameter")
        assert Path(gear["pdf"]).is_file() and Path(gear["dxf"]).is_file()
        assert gear["quality"] == "educational_preview_only"

    verifier = SymbolicVerifier()
    bad_res = verifier.verify_equation_solution(
        "Solve the equation: x^2 - 9 = 0",
        "Given: x^2 - 9 = 0\nSolution: x = 3\nAnswer: 3",
    )
    assert not bad_res.is_valid and bad_res.status == "MISMATCH"

    good_res = verifier.verify_equation_solution(
        "Solve the equation: 2*x - 10 = 0",
        "Given: 2*x - 10 = 0\nSolution: x = 5\nAnswer: 5",
    )
    assert good_res.is_valid and good_res.status == "VERIFIED"

    ast_res = verifier.execute_sandboxed_code(
        "import sympy as sp\nfinal_answer = 42\n",
        "Solve the equation: 2*x - 6 = 0",
    )
    assert not ast_res.is_valid and ast_res.status == "AST_REJECTED"

    print(f"OK: graph, table, handwriting ({len(pages)} page(s)), CAD preview, and symbolic verifier")


if __name__ == "__main__":
    main()