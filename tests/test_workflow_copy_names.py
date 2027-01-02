from unittest.mock import AsyncMock, MagicMock

from spectra_sherpa.app.api.v1.routes.workflows.crud import _unique_copy_name


async def test_copy_numbering_uses_original_stem():
    session = AsyncMock()
    result = MagicMock()
    result.scalars.return_value.all.return_value = ["PLS (copy)", "PLS (copy) (2)"]
    session.execute.return_value = result
    assert await _unique_copy_name("PLS (copy) (copy) (2) (copy)", 3, 1, session) == "PLS (copy) (3)"
    assert await _unique_copy_name("PLS (2025)", 3, 1, session) == "PLS (2025) (copy)"
