"""The guidance names only what the scientist can find on the screen."""

from pathlib import Path

from spectra_sherpa.mcp.guidance import BUILDING_A_PORTFOLIO, PORTFOLIO_LABELS

ROOT = Path(__file__).resolve().parents[1] / "frontend/src"
SCREENS = [
    "views/data/DataContent.vue",
    "views/data/DataContentsPanel.vue",
    "views/data/DatasetAnalysisReadinessCard.vue",
    "components/DatasetCurationPanel.vue",
]


def test_every_label_in_the_portfolio_guidance_is_on_my_dataset():
    text = "\n".join((ROOT / path).read_text(encoding="utf-8") for path in SCREENS)
    for label in PORTFOLIO_LABELS:
        assert label in BUILDING_A_PORTFOLIO.text, label
        assert label in text, f"My Dataset no longer shows {label!r}"


def test_the_guidance_never_lets_the_assistant_save():
    text = BUILDING_A_PORTFOLIO.text
    assert "You cannot create or" in text and "change one" in text
    assert "matches_source" in text and "new name" in text
