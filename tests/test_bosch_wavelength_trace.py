"""A channel trace must preserve each original acquisition, including gaps."""
from importlib.resources import files

import h5py
import numpy as np
import pytest

from spectra_sherpa.io.bosch_netcdf import bosch_phase_observations


def test_nearest_channel_per_wafer_preserves_codes_and_irregular_times(tmp_path):
    source = tmp_path / "Day_2024_07_02.nc"
    times = np.array([1720000000., 1720000000.04, 1720000002.])
    with h5py.File(source, "w") as nc:
        nc.attrs["_NCProperties"] = "version=2,netcdf=4.9.2,hdf5=1.14.4"
        for name, wavelengths in [("Wafer_01", [690., 703.6, 720.]), ("Wafer_02", [703., 710., 720.])]:
            g = nc.create_group(name)
            g["times"] = times
            g["times"].attrs["units"] = "seconds since 1970-01-01 00:00:00 UTC"
            g["times"].attrs["calendar"] = "standard"
            g["wavelengths"] = wavelengths
            g["data"] = np.array([[0, 1, 2], [2, 0, 1], [1, 2, 0]], dtype="uint16")
    with h5py.File(str(files("spectra_sherpa").joinpath("data/bosch_netcdf/Dictionary_OES.nc"))) as dictionary:
        decoded = dictionary["data"][:]
    result = bosch_phase_observations(source, wavelength_nm=703.9)
    first, second = result["groups"]
    np.testing.assert_array_equal(first["times"], times)
    np.testing.assert_array_equal(first["signal"], decoded[[1, 0, 2]])
    np.testing.assert_array_equal(second["signal"], decoded[[0, 2, 1]])
    assert first["alignment_wavelength_nm"] == 703.6
    assert second["alignment_wavelength_nm"] == 703.
    assert first["channel_index"] == 1 and second["channel_index"] == 0
    with pytest.raises(ValueError, match="outside"):
        bosch_phase_observations(source, wavelength_nm=500.)
