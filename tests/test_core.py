# ruff: noqa: PLC0415 F401

from __future__ import annotations

import numpy as np
import pytest
from pyg4ometry import gdml


def test_import_legacy():
    with pytest.deprecated_call():
        import l1000geom


def test_import():
    import pygeoml1000


def test_construct(tmp_path):
    from pygeoml1000 import core

    core.construct()


def test_volume_caching():
    """Geometrically identical parts must share a single logical volume.

    Each of these parts is identical across all detector units, so it must be built once and
    placed many times. This guards against a regression where a logical volume name embeds a
    per-detector or per-string identifier, which rebuilds the entire solid tree per placement.
    """
    from pygeoml1000 import core

    registry = core.construct()

    # name stem -> expected number of placements
    expected_placements = {
        "hpge_assembly_clamp_hv_ultem": 336,
        "hpge_assembly_clamp_signal_ultem": 336,
        "hpge_assembly_asic": 336,
        "hpge_string_support_weldment_copper": 1008,
        "hpge_assembly_insulator_ultem": 1008,
        "hpge_string_support_rod_copper": 126,
    }

    for stem, n_expected in expected_placements.items():
        lvs = [name for name in registry.logicalVolumeDict if name.startswith(stem)]
        assert len(lvs) == 1, f"{stem}: expected exactly one cached logical volume, got {lvs}"

        pvs = [name for name in registry.physicalVolumeDict if name.startswith(stem)]
        assert len(pvs) == n_expected, f"{stem}: expected {n_expected} placements, got {len(pvs)}"

    expected_per_position = {
        "hpge_cable_hv": (8, 336),
        "hpge_cable_signal_": (8, 336),
        "hpge_string_hv_cap": (1, 42),
        "hpge_string_signal_cap": (1, 42),
    }

    for stem, (n_lvs, n_pvs) in expected_per_position.items():
        lvs = [name for name in registry.logicalVolumeDict if name.startswith(stem)]
        assert len(lvs) == n_lvs, f"{stem}: expected {n_lvs} cached logical volumes, got {lvs}"

        pvs = [name for name in registry.physicalVolumeDict if name.startswith(stem)]
        assert len(pvs) == n_pvs, f"{stem}: expected {n_pvs} placements, got {len(pvs)}"

    # a coarse guard against per-instance logical volumes creeping back in elsewhere.
    assert len(registry.logicalVolumeDict) < 600


def test_read_back(tmp_path):
    from pygeoml1000 import core

    registry = core.construct()
    # write a GDML file.
    gdml_file_detailed = tmp_path / "segmented.gdml"
    w = gdml.Writer()
    w.addDetector(registry)
    w.write(gdml_file_detailed)
    # try to read it back.
    gdml.Reader(gdml_file_detailed)


def _fnv1a_name_hash(name: str | bytes, fold: bool) -> int:
    """FNV-1a name hash, as used by remage for process and volume names.

    Copied from ``remage.utils.fnv1a_name_hash`` (remage is not available in the CI). This
    has to be kept in sync with the hash used by remage for volume names in output tables.

    With ``fold=False``, the full 32-bit hash is returned, cast to a signed 32-bit integer
    (as stored in the remage output); otherwise it is xor-folded down to 16 bit.
    """
    bs = name.encode("utf-8") if isinstance(name, str) else name

    hash_value = 0x811C9DC5
    for b in bs:
        hash_value ^= b
        hash_value = (hash_value * 0x01000193) & 0xFFFFFFFF

    if not fold:
        return hash_value - (1 << 32) if hash_value & 0x80000000 else hash_value
    # xor-fold down to 16 bit.
    return (hash_value >> 16) ^ (hash_value & 0xFFFF)


def test_volume_name_hashes_unique():
    from pygeoml1000 import core

    reg = core.construct()
    hashes: dict[int, list[str]] = {}
    for name in reg.physicalVolumeDict:
        hashes.setdefault(_fnv1a_name_hash(name, fold=False), []).append(name)

    collisions = {f"{h & 0xFFFFFFFF:#010x}": names for h, names in hashes.items() if len(names) > 1}
    assert not collisions, f"FNV-1a hash collisions between volume names: {collisions}"


def test_material_store():
    # replacing material properties is _not_ a core functionality of this package, but
    # we have to make sure that replaced material properties from the optics package are
    # propagated correctly to the generated GDML files.

    from pygeomoptics import store
    from pygeomoptics.fibers import fiber_core_refractive_index

    from pygeoml1000 import core

    # test that replaced material properties are reflected in the GDML.
    fiber_core_refractive_index.replace_implementation(lambda: 1234)
    reg = core.construct()
    rindex = reg.defineDict["ps_fibers_RINDEX"].eval()
    assert np.all(rindex[:, 1] == [1234, 1234])

    # test that after the reset, the created GDML contains the original values again.
    store.reset_all_to_original()
    reg = core.construct()
    rindex = reg.defineDict["ps_fibers_RINDEX"].eval()
    assert np.all(rindex[:, 1] == [1.6, 1.6])
