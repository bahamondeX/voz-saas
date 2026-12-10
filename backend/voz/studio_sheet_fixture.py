"""Bounded A1 ranges and inert spreadsheet data for the local Studio fixture."""

import re
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field


@dataclass(frozen=True)
class Span:
    col: int
    row: int
    end_col: int
    end_row: int

    @property
    def a1(self) -> str:
        start = address(self.col, self.row)
        end = address(self.end_col, self.end_row)
        return start if start == end else f"{start}:{end}"

    def contains(self, other: "Span") -> bool:
        return (self.col <= other.col <= other.end_col <= self.end_col
                and self.row <= other.row <= other.end_row <= self.end_row)


def address(col: int, row: int) -> str:
    return f"{chr(ord('A') + col)}{row}"


def parse_range(value: str) -> Span:
    match = re.fullmatch(r"([A-Z])([1-9][0-9]?)(?::([A-Z])([1-9][0-9]?))?", value.strip().upper())
    if not match:
        raise ValueError("Usa un rango A1 pequeño de una sola pestaña.")
    first, start, last, end = match.groups()
    col, end_col = ord(first) - ord("A"), ord(last or first) - ord("A")
    row, end_row = int(start), int(end or start)
    width, height = end_col - col + 1, end_row - row + 1
    if not (1 <= width <= 3 and 1 <= height <= 4):
        raise ValueError("El rango admite hasta 3 columnas por 4 filas.")
    return Span(col, row, end_col, end_row)


class SheetGrant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    read: list[str] = Field(default_factory=list, max_length=10)
    draft: list[str] = Field(default_factory=list, max_length=10)


@dataclass(frozen=True)
class Sheet:
    name: str
    revision: str
    cells: tuple[tuple[str | int, ...], ...]
    hidden: bool = False
    literal_changes: tuple[tuple[str, str], ...] = ()

    def cell(self, col: int, row: int):
        coordinate = address(col, row)
        for cell, text in self.literal_changes:
            if cell == coordinate:
                return {"address": coordinate, "kind": "text", "value": text}
        line = self.cells[row - 1] if row <= len(self.cells) else ()
        data = line[col] if col < len(line) else ""
        kind = "number" if isinstance(data, int) else "formula" if data.startswith("=") else "text"
        return {"address": coordinate, "kind": kind, "value": data}


SHEETS = {
    "repuestos": Sheet("Repuestos", "s1", (
        ("Pieza", "Stock", "Nota"), ("Filtro", 3, "=SUM(B2:B3)"),
        ("Correa", 2, "Revisar en el próximo mantenimiento"), ("Aceite", 4, "Datos ficticios"),
    )),
    "turnos": Sheet("Turnos", "s1", (("Turno", "Estado"), ("Mañana", "Por revisar"))),
    "oculta": Sheet("Inventario reservado", "s1", (("Datos fuera del alcance",),), hidden=True),
}
