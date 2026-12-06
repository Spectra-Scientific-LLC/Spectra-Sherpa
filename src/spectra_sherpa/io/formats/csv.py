"""Native CSV format plugin backed by Sherpa's existing CSV authority."""

from __future__ import annotations

import csv
import tempfile
from collections.abc import Iterable, Mapping
from pathlib import Path

from spectra_sherpa.app.lib.portable_csv import (
    MAX_PORTABLE_CSV_ENVELOPE_BYTES,
    PORTABLE_CSV_PREFIX,
    portable_csv_envelope_decoded_size,
)
from spectra_sherpa.core.prepared_data import CSV_LAYOUTS, csv_layout_settings
from spectra_sherpa.ingestion_errors import (
    AmbiguousFormatError,
    ParserLimitError,
    UnreadableSpectrumError,
    UnsupportedFormatVariantError,
)
from spectra_sherpa.io.base import BoundedSource
from spectra_sherpa.io.formats._helpers import dataset_asset, ingestion_result
from spectra_sherpa.io.formats._text_limits import require_csv_working_set
from spectra_sherpa.io.types import IngestionResult, ParserLimits, ProbeConfidence, ProbeResult


class CsvPlugin:
    format_id = "csv"
    display_name = "CSV"
    description = "Delimited numeric spectra or feature tables (.csv, .tsv, .txt, .dat)"
    extensions = (".csv", ".tsv", ".txt", ".dat")
    parser_id = "spectrasherpa.csv"
    parser_version = "3"

    def probe(self, source: BoundedSource) -> ProbeResult:
        prefix = source.probe_prefix()
        if source.extension not in self.extensions:
            return ProbeResult(self.format_id, None, ProbeConfidence.NO_MATCH, bytes_inspected=len(prefix))
        if b"\x00" in prefix:
            return ProbeResult(
                self.format_id,
                None,
                ProbeConfidence.NO_MATCH,
                ("NUL byte contradicts delimited text",),
                len(prefix),
            )
        try:
            text = prefix.decode("utf-8-sig")
        except UnicodeDecodeError:
            return ProbeResult(
                self.format_id,
                None,
                ProbeConfidence.NO_MATCH,
                ("prefix is not UTF-8 text",),
                len(prefix),
            )
        if source.extension in _GENERIC_TEXT_EXTENSIONS:
            # .txt and .dat are claimed only as a consistent table, and only
            # COMPATIBLE, so an instrument text format probing EXACT wins.
            if _text_table_delimiter(text) is None:
                return ProbeResult(
                    self.format_id,
                    None,
                    ProbeConfidence.NO_MATCH,
                    ("text is not a consistently delimited table",),
                    len(prefix),
                )
            return ProbeResult(
                self.format_id,
                "delimited-text",
                ProbeConfidence.COMPATIBLE,
                (f"consistently delimited {source.extension} table",),
                len(prefix),
            )
        first_line = text.splitlines()[0] if text.splitlines() else ""
        delimiters = tuple(separator for separator in (",", ";", "\t") if separator in first_line)
        confidence = ProbeConfidence.EXACT if delimiters else ProbeConfidence.COMPATIBLE
        evidence = (f"delimiters={''.join(delimiters)}",) if delimiters else ("CSV extension with textual prefix",)
        return ProbeResult(self.format_id, "delimited-text", confidence, evidence, len(prefix))

    def read(
        self,
        source: BoundedSource,
        *,
        limits: ParserLimits,
        parser_options: Mapping[str, str] | None = None,
    ) -> IngestionResult:
        options = dict(parser_options or {})
        unknown = set(options) - {"csv_layout"}
        if unknown:
            raise UnsupportedFormatVariantError(f"CSV parser options are not recognized: {sorted(unknown)}")
        csv_layout = options.get("csv_layout")
        if csv_layout not in {None, *CSV_LAYOUTS}:
            raise UnsupportedFormatVariantError(f"Unsupported CSV layout: {csv_layout!r}")
        structural_layout, decimal = csv_layout_settings(csv_layout)
        parser_layout = None if structural_layout == "auto" else structural_layout
        try:
            require_csv_working_set(
                source_bytes=source.size_bytes,
                cell_count=0,
                limits=limits,
                format_id=self.format_id,
                streaming_snapshot=True,
            )
            from spectra_sherpa.app.lib.io import parse_csv_snapshot_as_sherpa

            with tempfile.TemporaryDirectory(prefix="sherpa-text-table-") as scratch:
                parse_path = source.snapshot_path
                with parse_path.open(encoding="utf-8-sig", newline="") as stream:
                    sample = stream.read(8192)
                    stream.seek(0)
                    is_portable = sample.startswith(PORTABLE_CSV_PREFIX)
                    if is_portable:
                        max_metadata = min(limits.max_metadata_bytes, MAX_PORTABLE_CSV_ENVELOPE_BYTES)
                        line_limit = len(PORTABLE_CSV_PREFIX) + 4 * ((max_metadata + 2) // 3) + 2
                        first_line = stream.readline(line_limit + 1)
                        source.require_metadata_bytes(
                            portable_csv_envelope_decoded_size(first_line),
                            format_id=self.format_id,
                        )
                        if len(first_line) > line_limit or not first_line.endswith(("\n", "\r")):
                            raise ValueError("portable CSV metadata envelope has no bounded tabular body")
                        body_offset = stream.tell()
                        sample = stream.read(8192)
                        stream.seek(body_offset)
                    delimiter = _csv_delimiter(sample, source.extension, is_portable=is_portable, decimal=decimal)
                    cell_count = 0
                    if delimiter == _WHITESPACE:
                        # The shared parser reads tab-delimited fields. Stream
                        # the normalization to a separate, immutable parse input.
                        parse_path = Path(scratch) / source.path.name
                        with parse_path.open("w", encoding="utf-8", newline="") as normalized:
                            for line in stream:
                                fields = line.split()
                                cell_count += len(fields)
                                source.require_elements(cell_count, format_id=self.format_id)
                                normalized.write("\t".join(fields) + "\n")
                        delimiter = "\t"
                    else:
                        cell_count = _count_csv_cells(csv.reader(stream, delimiter=delimiter), source)

                require_csv_working_set(
                    source_bytes=source.size_bytes,
                    cell_count=cell_count,
                    limits=limits,
                    format_id=self.format_id,
                    # Portable CSV materializes a text frame to reconcile its
                    # typed envelope, so retain its existing admission estimate.
                    streaming_snapshot=not is_portable,
                )
                dataset = parse_csv_snapshot_as_sherpa(
                    parse_path,
                    delimiter=delimiter,
                    csv_layout=parser_layout,
                    decimal=decimal,
                    csv_profile=csv_layout,
                    _infer_implicit_target=False,
                    _resolve_prepared_overrides=False,
                )
            dataset.set_extra("csv.profile", csv_layout or "auto")
            dataset.set_extra("csv.delimiter", delimiter)
            dataset.set_extra("csv.decimal", decimal)
        except UnicodeDecodeError as exc:
            raise UnreadableSpectrumError(format_id=self.format_id, detail="CSV is not UTF-8 text") from exc
        except Exception as exc:
            if isinstance(
                exc, (AmbiguousFormatError, ParserLimitError, UnreadableSpectrumError, UnsupportedFormatVariantError)
            ):
                raise
            raise UnreadableSpectrumError(format_id=self.format_id, detail=source.exception_detail(exc)) from exc
        source.require_elements(int(dataset.X.size), format_id=self.format_id)
        dataset.meta["source_file"] = source.path.name
        return ingestion_result(
            source=source,
            format_id=self.format_id,
            variant="delimited-text",
            parser_id=self.parser_id,
            parser_version=self.parser_version,
            assets=(dataset_asset(dataset, asset_id="table"),),
        )


_GENERIC_TEXT_EXTENSIONS = frozenset({".txt", ".dat"})
_WHITESPACE = "whitespace"


def _count_csv_cells(rows: Iterable[list[str]], source: BoundedSource) -> int:
    count = 0
    for row in rows:
        count += len(row)
        source.require_elements(count, format_id="csv")
    return count


def _csv_delimiter(sample: str, extension: str, *, is_portable: bool, decimal: str) -> str:
    if extension in {".tsv", *_GENERIC_TEXT_EXTENSIONS} and not is_portable:
        detected = _text_table_delimiter(sample, decimal=decimal)
        if detected is not None:
            return detected
    try:
        return csv.Sniffer().sniff(sample, delimiters=";\t" if decimal == "," else ",;\t").delimiter
    except csv.Error:
        return ";" if decimal == "," else ","


def _text_table_delimiter(text: str, *, decimal: str = ".") -> str | None:
    """Return the one delimiter that splits every leading line consistently.

    A header may have one field fewer than its rows (R row names). Returns
    ``"whitespace"`` for space-aligned columns, or None when the text is not
    a table of at least two columns.
    """

    raw_lines = text.splitlines()
    if len(raw_lines) > 2 and not text.endswith(("\n", "\r")):
        raw_lines = raw_lines[:-1]  # a bounded prefix may cut the last line short
    lines = [line for line in raw_lines[:20] if line.strip()]
    if len(lines) < 2:
        return None
    candidates = ("\t", ";") if decimal == "," else ("\t", ",", ";")
    for delimiter in (*candidates, _WHITESPACE):
        widths = [len(line.split()) if delimiter == _WHITESPACE else line.count(delimiter) + 1 for line in lines]
        body = set(widths[1:])
        if len(body) == 1 and min(body) >= 2 and (widths[0] == widths[1] or widths[0] == widths[1] - 1 >= 2):
            return delimiter
    return None


PLUGIN = CsvPlugin()
