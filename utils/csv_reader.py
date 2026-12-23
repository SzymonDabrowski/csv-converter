import csv
import logging
import chardet
from utils import sanitizer

Row = list[str]
Table = list[Row]

logger = logging.getLogger(__name__)


class Csv:
    SAMPLE_SIZE = 4096
    ENCODING_SAMPLE_SIZE = 8192

    @staticmethod
    def _detect_encoding(filename: str) -> str:
        with open(filename, "rb") as raw_file:
            sample = raw_file.read(Csv.ENCODING_SAMPLE_SIZE)
            result = chardet.detect(sample)
            return result.get("encoding") or "utf-8"

    @staticmethod
    def _detect_dialect(sample: str) -> csv.Dialect:
        try:
            return csv.Sniffer().sniff(sample)
        except csv.Error:
            logger.warning("Could not detect CSV dialect, using excel default")
            return csv.get_dialect("excel")

    @staticmethod
    def read(filename: str, sanitize: bool = False) -> Table:
        encoding = Csv._detect_encoding(filename)

        with open(filename, "r", newline="", encoding=encoding) as file:
            sample = file.read(Csv.SAMPLE_SIZE)
            dialect = Csv._detect_dialect(sample)
            file.seek(0)

            reader = csv.reader(file, dialect)

            data = list(reader)

        return sanitizer.Sanitizer.sanitize_data(data) if sanitize else data

    @staticmethod
    def export(data: Table, filename: str, sanitize: bool = False) -> None:
        if sanitize:
            data = sanitizer.Sanitizer.sanitize_data(data)

        with open(filename, "w", newline="", encoding="utf-8") as file:
            writer = csv.writer(
                file,
                delimiter="\t",
                quotechar='"',
                quoting=csv.QUOTE_MINIMAL,
            )
            writer.writerows(data)

    @staticmethod
    def get_column_names(filename: str) -> Row:
        encoding = Csv._detect_encoding(filename)

        with open(filename, "r", newline="", encoding=encoding) as file:
            sample = file.read(Csv.SAMPLE_SIZE)
            dialect = Csv._detect_dialect(sample)
            file.seek(0)

            reader = csv.reader(file, dialect)
            return next(reader)
