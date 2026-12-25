"""Resilient tabular file reader for CSV and Excel datasets."""

from __future__ import annotations

import csv
import os
from typing import Optional

import pandas as pd


CSV_ENCODINGS: tuple[str, ...] = ("utf-8-sig", "utf-8", "cp1252", "latin-1")
CSV_DELIMITERS: tuple[str, ...] = (",", ";", "\t", "|")
_SAMPLE_BYTES = 32768


class TabularReadError(ValueError):
    """Raised when a CSV or Excel file cannot be parsed into a non-empty table."""


def _detect_encoding_and_sample(file_path: str) -> tuple[str, str]:
    with open(file_path, "rb") as fh:
        raw = fh.read(_SAMPLE_BYTES)

    if not raw.strip():
        raise TabularReadError("The uploaded file is empty.")

    if b"\x00" in raw:
        raise TabularReadError(
            "The uploaded CSV appears to contain binary data. Export as UTF-8 or Windows-1252 CSV, or upload an .xlsx file."
        )

    for enc in CSV_ENCODINGS:
        try:
            return enc, raw.decode(enc)
        except UnicodeDecodeError:
            continue

    raise TabularReadError(
        "Could not decode CSV text using UTF-8, UTF-8 BOM, Windows-1252, or Latin-1. Re-save the file as UTF-8 CSV."
    )


def _detect_delimiter(sample: str) -> str:
    lines = [line for line in sample.splitlines() if line.strip()][:20]
    if not lines:
        return ","

    header_and_sample = "\n".join(lines)
    try:
        dialect = csv.Sniffer().sniff(header_and_sample, delimiters="".join(CSV_DELIMITERS))
        if dialect.delimiter in CSV_DELIMITERS:
            return dialect.delimiter
    except csv.Error:
        pass

    first_line = lines[0]
    counts = {delim: first_line.count(delim) for delim in CSV_DELIMITERS}
    best_delim, best_count = max(counts.items(), key=lambda item: item[1])
    return best_delim if best_count > 0 else ","


def read_tabular_file(
    file_path: str,
    file_type: str,
    *,
    nrows: Optional[int] = None,
    skip_blank_lines: bool = True,
) -> pd.DataFrame:
    """Read a CSV or Excel file into a DataFrame with encoding and delimiter resilience."""
    if not file_path or not os.path.exists(file_path):
        raise TabularReadError("Dataset file not found on disk.")

    ft = (file_type or "").lower().strip()
    if ft in {"xlsx", "xls", "excel"}:
        try:
            df = pd.read_excel(file_path, nrows=nrows)
        except Exception as exc:
            raise TabularReadError(
                f"Could not read Excel workbook ({exc}). Verify the file is a valid .xlsx or .xls spreadsheet."
            ) from exc
    elif ft == "csv":
        encoding, sample = _detect_encoding_and_sample(file_path)
        delimiter = _detect_delimiter(sample)
        read_kwargs: dict = {
            "encoding": encoding,
            "sep": delimiter,
            "skip_blank_lines": skip_blank_lines,
        }
        if nrows is not None:
            read_kwargs["nrows"] = nrows

        try:
            df = pd.read_csv(file_path, **read_kwargs)
        except pd.errors.ParserError:
            try:
                df = pd.read_csv(
                    file_path,
                    **read_kwargs,
                    engine="python",
                    on_bad_lines="skip",
                )
            except Exception as exc:
                raise TabularReadError(
                    f"Could not parse CSV (detected encoding={encoding}, delimiter={delimiter!r}): {exc}"
                ) from exc
        except pd.errors.EmptyDataError as exc:
            raise TabularReadError("The uploaded CSV contains no readable rows or columns.") from exc
        except Exception as exc:
            raise TabularReadError(
                f"Could not parse CSV (detected encoding={encoding}, delimiter={delimiter!r}): {exc}"
            ) from exc
    else:
        raise TabularReadError(f"Unsupported file type: {file_type}")

    if df is None or df.empty or len(df.columns) == 0:
        raise TabularReadError("The uploaded file is empty or has no header columns.")

    from services.upload_security import UploadSecurityError, enforce_dataframe_bounds

    try:
        enforce_dataframe_bounds(df)
    except UploadSecurityError as exc:
        raise TabularReadError(str(exc)) from exc

    df.columns = [str(col).strip() for col in df.columns]
    return df
