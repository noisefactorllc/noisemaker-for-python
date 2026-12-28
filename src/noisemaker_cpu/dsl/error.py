"""DSL diagnostic error — port of noisemaker-cpu src/dsl/error.js.

Carries a source location so tokenizer/parser/compiler failures point at the
offending line and column, formatted identically to the JS engine.
"""

from __future__ import annotations

TAB_WIDTH = 4


class DslError(SyntaxError):
    def __init__(self, message: str, location: dict | None = None, code: str | None = None):
        location = location or {}
        source_name = location.get("sourceName", "<dsl>")
        line = location.get("line", 1)
        column = location.get("column", 1)
        super().__init__(f"{source_name}:{line}:{column}: {message}")
        self.source_name = source_name
        self.line = line
        self.column = column
        self.code = code


def _tab_step(width: int) -> int:
    """Spaces a tab adds at the given zero-based display column."""
    return TAB_WIDTH - width % TAB_WIDTH


def format_source_line(source: str, line: int, column: int) -> tuple[str, str]:
    """Return the (source row, caret row) pair for a 1-based line and column.

    Mirrors the JS error formatter: only LF ends a line, and the CR of a CRLF
    terminator is dropped so CRLF rows render like LF ones. A bare CR is not a
    line break — the tokenizer counts it as one ordinary column — so it stays
    in the row and advances the display column by one, exactly as the column
    the lexer reported.

    Tabs are expanded to TAB_WIDTH stops in both rows. The caret offset is the
    display width of the raw prefix before ``column``, so a tab-indented line
    lines up under the reported column instead of drifting by one space per
    skipped tab stop.
    """
    # The tokenizer drops a leading byte-order mark before it counts columns,
    # so the row must be stripped the same way or the caret lands one short.
    if source[:1] == "\ufeff":
        source = source[1:]
    rows = source.split("\n")
    index = int(line) - 1
    raw = rows[index] if 0 <= index < len(rows) else ""
    if raw.endswith("\r") and index + 1 < len(rows):
        raw = raw[:-1]
    offset = max(int(column) - 1, 0)
    expanded = []
    width = 0
    caret = None
    for position, char in enumerate(raw):
        if position == offset:
            caret = width
        if char == "\t":
            step = _tab_step(width)
            expanded.append(" " * step)
        else:
            step = 1
            # A bare CR counts a column in the lexer but prints as nothing;
            # render it as a space so the row keeps the caret aligned.
            expanded.append(" " if char == "\r" else char)
        width += step
    if caret is None:
        caret = width
    row = "".join(expanded)
    return row, " " * caret + "^"


def format_diagnostic(source: str, error: "DslError") -> str:
    """Render a DslError with its source row and an aligned caret row."""
    row, caret = format_source_line(source, error.line, error.column)
    if not row:
        return str(error)
    return f"{str(error)}\n{row}\n{caret}"
