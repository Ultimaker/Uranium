# Copyright (c) 2026 UltiMaker
# Uranium is released under the terms of the LGPLv3 or higher.

from pathlib import Path
from typing import Callable, Dict, List, Tuple
from unittest.mock import MagicMock, patch

import pytest

from UM.MimeTypeDatabase import MimeType, MimeTypeDatabase
from UM.Resources import Resources
from UM.VersionUpgradeManager import VersionUpgradeManager

UpgradeFunction = Callable[[str, str], Tuple[List[str], List[str]]]


def upgradePreferences(serialized: str, filename: str) -> Tuple[List[str], List[str]]:
    return [filename], [serialized.replace("version = 1", "version = 2")]


def renamePreferences(serialized: str, filename: str) -> Tuple[List[str], List[str]]:
    return ["renamed"], upgradePreferences(serialized, filename)[1]


def splitPreferences(serialized: str, filename: str) -> Tuple[List[str], List[str]]:
    return [filename, "split"], upgradePreferences(serialized, filename)[1] * 2


@pytest.fixture
def storage_paths(tmp_path: Path) -> Dict[str, Path]:
    paths = {"config": tmp_path / "config", "data": tmp_path / "data"}
    for path in paths.values():
        path.mkdir()
    return paths


def upgradeFiles(
    upgrade_manager: VersionUpgradeManager,
    storage_paths: Dict[str, Path],
    upgrade_function: UpgradeFunction
) -> None:
    upgrade_plugin_metadata = {
        "version_upgrade": {("preferences", 1): ("preferences", 2, upgrade_function)},
        "sources": {"preferences": {
            "get_version": lambda serialized: int(serialized[len("version = ")]),
            "location": {"."}
        }}
    }
    with patch.object(upgrade_manager._registry, "getMetaData", MagicMock(return_value = upgrade_plugin_metadata)):
        upgrade_manager._addVersionUpgrade(MagicMock())
    upgrade_manager.setCurrentVersions({
        ("preferences", 2): (Resources.Preferences, "application/x-uranium-preferences")
    })

    # Other tests clear the registered MIME types, so don't depend on the preferences type still being there.
    mime_type = MimeType(name = "application/x-uranium-preferences", comment = "", suffixes = ["cfg"])
    with patch.multiple(
        Resources,
        _Resources__config_storage_path = str(storage_paths["config"]),
        _Resources__data_storage_path = str(storage_paths["data"])
    ), patch.object(MimeTypeDatabase, "_MimeTypeDatabase__custom_mimetypes", [mime_type]):
        upgrade_manager.upgrade()


@pytest.mark.parametrize("config_files, upgrade_function, expected_config_files", [
    # Already current, must not be overwritten.
    ({"test": "version = 2, from config"}, upgradePreferences, {"test": "version = 2, from config"}),
    # Outdated as well, must be upgraded in place.
    ({"test": "version = 1, from config"}, upgradePreferences, {"test": "version = 2, from config"}),
    # Missing, so import the preferences from the data path.
    ({}, upgradePreferences, {"test": "version = 2, from data"}),
    # The upgrade changes the file name.
    ({"test": "version = 1, from config"}, renamePreferences,
     {"test": "version = 1, from config", "renamed": "version = 2, from config"}),
    # Upgraded to another file name on an earlier start, must not be overwritten.
    ({"test": "version = 1, from config", "renamed": "version = 2, changed"}, renamePreferences,
     {"test": "version = 1, from config", "renamed": "version = 2, changed"}),
    # The upgrade creates multiple files, of which one exists already.
    ({"test": "version = 1, from config", "split": "version = 2, changed"}, splitPreferences,
     {"test": "version = 2, from config", "split": "version = 2, changed"})
])
def test_upgradeWithOldPreferencesInDataPath(
    config_files: Dict[str, str],
    upgrade_function: UpgradeFunction,
    expected_config_files: Dict[str, str],
    upgrade_manager: VersionUpgradeManager,
    storage_paths: Dict[str, Path]
) -> None:
    for name, contents in config_files.items():
        (storage_paths["config"] / (name + ".cfg")).write_text(contents, encoding = "utf-8")
    old_file = storage_paths["data"] / "test.cfg"
    old_file.write_text("version = 1, from data", encoding = "utf-8")

    upgradeFiles(upgrade_manager, storage_paths, upgrade_function)

    result = {path.stem: path.read_text(encoding = "utf-8") for path in storage_paths["config"].iterdir()}
    assert result == expected_config_files
    assert old_file.read_text(encoding = "utf-8") == "version = 1, from data"


def test_upgradeLinkedPreferences(upgrade_manager: VersionUpgradeManager, storage_paths: Dict[str, Path]) -> None:
    """Linking the preferences to the data path is a known workaround, those must still be upgraded."""

    old_file = storage_paths["data"] / "test.cfg"
    old_file.write_text("version = 1, linked", encoding = "utf-8")
    linked_file = storage_paths["config"] / "test.cfg"
    try:
        linked_file.symlink_to(old_file)
    except OSError:
        pytest.skip("Creating symbolic links is not allowed.")

    upgradeFiles(upgrade_manager, storage_paths, upgradePreferences)

    assert linked_file.read_text(encoding = "utf-8") == "version = 2, linked"
