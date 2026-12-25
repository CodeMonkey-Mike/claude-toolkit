"""Render Excalidraw JSON to PNG using Playwright + headless Chromium.

Usage:
    cd .claude/skills/excalidraw-diagram/references
    uv run python render_excalidraw.py <path-to-file.excalidraw> [--output path.png] [--scale 2] [--width 1920]

First-time setup:
    cd .claude/skills/excalidraw-diagram/references
    uv sync
    uv run playwright install chromium
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn

if TYPE_CHECKING:  # types only: Playwright stays a lazy import inside render
    from typing import TypedDict, TypeGuard

    from playwright.sync_api import Browser, Page, Playwright

    class Element(TypedDict, total=False):
        """What the script reads of one element, as Excalidraw writes it (json-schema.md). Any field may be missing."""
        type: str
        x: float
        y: float
        width: float
        height: float
        points: list[list[float]]  # an arrow's or a line's: each [x, y], counted from the element's own x and y
        isDeleted: bool

    class Diagram(TypedDict):
        """An .excalidraw file, for what the script reads of it."""
        type: str
        elements: list[Element]


def json_object(value: object) -> dict[str, object]:
    """`value`, when it is a JSON object. Anything else is the AttributeError that reading a field of it gives."""
    if isinstance(value, dict):
        return value
    raise AttributeError(f"'{type(value).__name__}' object has no attribute 'get'")


def validate_excalidraw(data: dict[str, object]) -> list[str]:
    """Validate Excalidraw JSON structure. Returns list of errors (empty = valid)."""
    errors: list[str] = []

    if data.get("type") != "excalidraw":
        errors.append(f"Expected type 'excalidraw', got '{data.get('type')}'")

    if "elements" not in data:
        errors.append("Missing 'elements' array")
    elif not isinstance(data["elements"], list):
        errors.append("'elements' must be an array")
    elif len(data["elements"]) == 0:
        errors.append("'elements' array is empty — nothing to render")

    return errors


def is_diagram(data: dict[str, object]) -> TypeGuard[Diagram]:
    """Whether validate_excalidraw finds nothing wrong. It doesn't look inside the elements: one that is no object, or
    has a measure that is no number, fails where the viewport is computed."""
    return not validate_excalidraw(data)


def compute_bounding_box(elements: list[Element]) -> tuple[float, float, float, float]:
    """Compute bounding box (min_x, min_y, max_x, max_y) across all elements."""
    min_x = float("inf")
    min_y = float("inf")
    max_x = float("-inf")
    max_y = float("-inf")

    for el in elements:
        if el.get("isDeleted"):
            continue
        x = el.get("x", 0)
        y = el.get("y", 0)
        w = el.get("width", 0)
        h = el.get("height", 0)

        # For arrows/lines, points array defines the shape relative to x,y
        if el.get("type") in ("arrow", "line") and "points" in el:
            for px, py in el["points"]:
                min_x = min(min_x, x + px)
                min_y = min(min_y, y + py)
                max_x = max(max_x, x + px)
                max_y = max(max_y, y + py)
        else:
            min_x = min(min_x, x)
            min_y = min(min_y, y)
            max_x = max(max_x, x + abs(w))
            max_y = max(max_y, y + abs(h))

    if min_x == float("inf"):
        return (0, 0, 800, 600)

    return (min_x, min_y, max_x, max_y)


def render(
    excalidraw_path: Path,
    output_path: Path | None = None,
    scale: int = 2,
    max_width: int = 1920,
) -> Path:
    """Render an .excalidraw file to PNG. Returns the output PNG path."""
    # Import playwright here so validation errors show before import errors
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("ERROR: playwright not installed.", file=sys.stderr)
        print("Run: cd .claude/skills/excalidraw-diagram/references && uv sync && uv run playwright install chromium", file=sys.stderr)
        sys.exit(1)

    data = load_diagram(excalidraw_path)
    vp_width, vp_height = compute_viewport(data["elements"], max_width)

    # Output path
    if output_path is None:
        output_path = excalidraw_path.with_suffix(".png")

    template_url = find_template().as_uri()

    with sync_playwright() as p:
        browser = launch_chromium(p)
        page = open_template(browser, template_url, vp_width, vp_height, scale)
        draw_diagram(page, browser, data)
        screenshot_svg(page, browser, output_path)
        browser.close()

    return output_path


def load_diagram(excalidraw_path: Path) -> Diagram:
    """Read and validate an .excalidraw file; on bad JSON or an invalid diagram, print why and exit 1."""
    raw = excalidraw_path.read_text(encoding="utf-8")
    try:
        parsed: object = json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"ERROR: Invalid JSON in {excalidraw_path}: {e}", file=sys.stderr)
        sys.exit(1)

    data = json_object(parsed)
    if is_diagram(data):
        return data
    print("ERROR: Invalid Excalidraw file:", file=sys.stderr)
    for err in validate_excalidraw(data):
        print(f"  - {err}", file=sys.stderr)
    sys.exit(1)


def compute_viewport(elements: list[Element], max_width: int) -> tuple[int, int]:
    """The viewport (width, height): the bounding box of the elements not deleted, plus 80 px each side."""
    drawn = [e for e in elements if not e.get("isDeleted")]
    min_x, min_y, max_x, max_y = compute_bounding_box(drawn)
    padding = 80
    diagram_w = max_x - min_x + padding * 2
    diagram_h = max_y - min_y + padding * 2

    # Cap viewport width, let height be natural
    return min(int(diagram_w), max_width), max(int(diagram_h), 600)


def find_template() -> Path:
    """The page template, in the same folder as this script; when it is missing, print where and exit 1."""
    template_path = Path(__file__).parent / "render_template.html"
    if not template_path.exists():
        print(f"ERROR: Template not found at {template_path}", file=sys.stderr)
        sys.exit(1)
    return template_path


def launch_chromium(p: Playwright) -> Browser:
    """Start headless Chromium; when Playwright's Chromium isn't installed, say how to install it and exit 1."""
    try:
        return p.chromium.launch(headless=True)
    except Exception as e:
        if "Executable doesn't exist" in str(e) or "browserType.launch" in str(e):
            print("ERROR: Chromium not installed for Playwright.", file=sys.stderr)
            print("Run: cd .claude/skills/excalidraw-diagram/references && uv run playwright install chromium", file=sys.stderr)
            sys.exit(1)
        raise


def open_template(browser: Browser, template_url: str, vp_width: int, vp_height: int, scale: int) -> Page:
    """A new page of the viewport's size and scale, on the template, once its ES module has loaded."""
    page = browser.new_page(
        viewport={"width": vp_width, "height": vp_height},
        device_scale_factor=scale,
    )
    page.goto(template_url)

    # Wait for the ES module to load (imports from esm.sh)
    page.wait_for_function("window.__moduleReady === true", timeout=30000)
    return page


def draw_diagram(page: Page, browser: Browser, data: Diagram) -> None:
    """Hand the diagram to the template's renderDiagram and wait until it is drawn; if it fails, close and exit 1."""
    json_str = json.dumps(data)
    result = page.evaluate(f"window.renderDiagram({json_str})")
    failure = render_failure(result)
    if failure is not None:
        exit_with_error(browser, failure)

    # Wait for render completion signal
    page.wait_for_function("window.__renderComplete === true", timeout=15000)


def render_failure(result: object) -> str | None:
    """Why renderDiagram's result is a failure, as the message to print, or None when it succeeded."""
    if not result:
        return "Render failed: renderDiagram returned null"
    answer = json_object(result)
    if answer.get("success"):
        return None
    return f"Render failed: {answer.get('error', 'Unknown render error')}"


def screenshot_svg(page: Page, browser: Browser, output_path: Path) -> None:
    """Save the rendered SVG element as a PNG at output_path; when the page has none, close and exit 1."""
    svg_el = page.query_selector("#root svg")
    if svg_el is None:
        exit_with_error(browser, "No SVG element found after render.")
    svg_el.screenshot(path=str(output_path))


def exit_with_error(browser: Browser, message: str) -> NoReturn:
    """Print the error, close the browser and exit 1."""
    print(f"ERROR: {message}", file=sys.stderr)
    browser.close()
    sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Render Excalidraw JSON to PNG")
    parser.add_argument("input", type=Path, help="Path to .excalidraw JSON file")
    parser.add_argument("--output", "-o", type=Path, default=None, help="Output PNG path (default: same name with .png)")
    parser.add_argument("--scale", "-s", type=int, default=2, help="Device scale factor (default: 2)")
    parser.add_argument("--width", "-w", type=int, default=1920, help="Max viewport width (default: 1920)")
    args = parser.parse_args()

    if not args.input.exists():
        print(f"ERROR: File not found: {args.input}", file=sys.stderr)
        sys.exit(1)

    png_path = render(args.input, args.output, args.scale, args.width)
    print(str(png_path))


if __name__ == "__main__":
    main()
