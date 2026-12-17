"""Inspect the local Zenodo 17122442 subset after running download_data.py."""

import argparse
from pathlib import Path

import h5py
from download_data import FILES


def describe(name: str, item: h5py.Group | h5py.Dataset) -> None:
    if isinstance(item, h5py.Dataset):
        print(f"Dataset {name}  shape={item.shape}  dtype={item.dtype}")
    else:
        print(f"Group {name}")
    for key in item.attrs:
        if key not in {"DIMENSION_LIST", "REFERENCE_LIST"}:
            print(f"  {key} = {item.attrs[key]!r}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    directory = parser.parse_args().directory
    for filename in FILES:
        print(f"=== {filename} ===")
        with h5py.File(directory / filename, "r") as source:
            describe("/", source)
            source.visititems(describe)


if __name__ == "__main__":
    main()
