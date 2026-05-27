from typing import Union

Cell = Union[str, int, float]
Row = list[Cell]
Table = list[Row]


class Sanitizer:
    """
    Utility class for normalizing CSV string data.

    Guarantees:
    - Only string values are modified
    - Non-string values are preserved unchanged
    - Input data is not mutated
    """

    @staticmethod
    def sanitize_cell(value: Cell) -> Cell:
        """
        Normalize whitespace in string values.
        Non-string values are returned unchanged.
        """
        if isinstance(value, str):
            return " ".join(value.split())
        return value

    @staticmethod
    def sanitize_row(row: Row) -> Row:
        """
        Sanitize all cells in a single CSV row.
        """
        return [Sanitizer.sanitize_cell(cell) for cell in row]

    @staticmethod
    def sanitize_data(data: Table) -> Table:
        """
        Sanitize an entire CSV table.
        """
        return [Sanitizer.sanitize_row(row) for row in data]
