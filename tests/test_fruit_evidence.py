import pytest

from spectra_sherpa.app.services.fruit_evidence import _metric


@pytest.mark.parametrize(
    "value, printed, outcome",
    [(0.8249735302870038, "0.82", "printed_match"), (0.825, "0.82", "different"), (0.825, "0.83", "printed_match")],
)
def test_printed_precision_uses_single_decimal_rounding(value, printed, outcome):
    assert _metric(value, printed).outcome == outcome


def test_printed_agreement_cannot_resolve_unknown_denominator():
    for value in (2.4023182254654873, 2.3969935412750765):
        assert _metric(value, "2.40", unresolved=True).outcome == "formula_unresolved"
