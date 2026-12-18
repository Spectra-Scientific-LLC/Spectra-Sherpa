"""Credit the original authors of every bundled and linked reference dataset, never a hosting account."""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlparse

import pytest

PACK = Path(__file__).parents[1] / "src/spectra_sherpa/data/release_reference_datasets"
EXAMPLES = json.loads((PACK / "examples.json").read_text(encoding="utf-8"))["examples"]
EXTERNAL = json.loads((PACK / "external-references.json").read_text(encoding="utf-8"))["references"]
ATTRIBUTION = (PACK / "ATTRIBUTION.md").read_text(encoding="utf-8")
# Hosting accounts that distribute datasets on behalf of their authors.
HOSTING_ACCOUNTS = {"chlange", "HTW-KI-Werkstatt", "erkankaratas-eng"}


def _hosting_account(url: str) -> str | None:
    parsed = urlparse(url)
    parts = [part for part in parsed.path.split("/") if part]
    if parsed.netloc == "huggingface.co" and len(parts) >= 2 and parts[0] == "datasets":
        return parts[1]
    if parsed.netloc == "github.com" and parts:
        return parts[0]
    return None


def _credit(text: str) -> str:
    """The leading author credit, before any distribution note or link."""
    return re.split(r"\. (?:Distributed by |Pinned distribution by |Deposited by |https?://)", text, maxsplit=1)[0]


@pytest.mark.parametrize("example", EXAMPLES, ids=[example["id"] for example in EXAMPLES])
def test_bundled_dataset_credits_its_authors(example):
    credit = _credit(example["attribution"])
    account = _hosting_account(example["provider_page"])
    assert credit not in HOSTING_ACCOUNTS | {account}, example["id"]
    assert example["provider"] not in HOSTING_ACCOUNTS | {account}, example["id"]
    assert "coauthors" not in credit and "et al" not in credit, example["id"]
    assert ".." not in example["attribution"], example["id"]
    assert credit.startswith(example["provider"]), example["id"]
    assert f"## {example['label']}\n\n{credit}" in ATTRIBUTION, example["id"]


@pytest.mark.parametrize("reference", EXTERNAL, ids=[reference["id"] for reference in EXTERNAL])
def test_linked_dataset_credits_its_authors(reference):
    credit = _credit(reference["provider"])
    assert credit not in HOSTING_ACCOUNTS | {_hosting_account(reference["provider_page"])}, reference["id"]


def test_distributed_raman_series_credit_their_authors():
    by_id = {example["id"]: example for example in EXAMPLES}
    for name in ("prepared-bioprocess-analytes-anton-532", "prepared-ecoli-fermentation"):
        assert by_id[name]["attribution"].startswith("Lange, Christoph; ")
        assert "Distributed by chlange on Hugging Face." in by_id[name]["attribution"]
    # The distributor names no original authors for this set, so it credits the RamanBench authors.
    ramanbench = by_id["prepared-ecoli-metabolites"]["attribution"]
    assert ramanbench.startswith("Koddenbrock, Mario; ")
    assert "(RamanBench). Distributed by HTW-KI-Werkstatt on Hugging Face." in ramanbench


def test_raman_deposit_credits_and_turmeric_exception():
    by_id = {row["id"]: row for row in EXAMPLES}
    weathered = by_id["prepared-microplastics-weathered"]
    assert weathered["provider"] == "Dong, Mingtan"
    assert weathered["attribution"].startswith(
        "Dong, Mingtan; Zhang, Qiaoqiao; Xing, Xinli; Chen, Wei; She, Zhenbing; Luo, Zejiao."
    )
    for key in ("prepared-raman-mpi", "prepared-raman-spi"):
        assert "Benjamin Lei" in by_id[key]["attribution"]
    assert by_id["prepared-turmeric-lead-chromate"]["license_id"] == "CC-BY-4.0"
    notice = ATTRIBUTION.split("## Turmeric lead chromate")[1].split("## ")[0]
    assert "CC BY-SA" in notice and "CC BY 4.0" in notice and "6014148" in notice
