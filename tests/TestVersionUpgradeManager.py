# Copyright (c) 2026 UltiMaker
# Uranium is released under the terms of the LGPLv3 or higher.

from pathlib import Path
from typing import List, Optional, Tuple
from unittest.mock import MagicMock, patch

import pytest

from UM.MimeTypeDatabase import MimeType, MimeTypeDatabase
from UM.Resources import Resources
from UM.VersionUpgradeManager import VersionUpgradeManager


def upgradePreferences(serialized: str, filename: str) -> Tuple[List[str], List[str]]:
    return [filename], [serialized.replace("version = 1", "version = 2")]


@pytest.mark.parametrize("config_preferences, expected_preferences", [
    ("version = 2, from config", "version = 2, from config"),  # Already current, must not be overwritten.
    ("version = 1, from config", "version = 2, from config"),  # Outdated as well, must be upgraded in place.
    (None, "version = 2, from data")  # Missing, so import the preferences from the data path.
])
def test_upgradeStalePreferencesInDataPath(
    config_preferences: Optional[str],
    expected_preferences: str,
    upgrade_manager: VersionUpgradeManager,
    tmp_path: Path
) -> None:
    config_path = tmp_path / "config"
    data_path = tmp_path / "data"
    config_path.mkdir()
    data_path.mkdir()
    if config_preferences is not None:
        (config_path / "test.cfg").write_text(config_preferences, encoding = "utf-8")
    (data_path / "test.cfg").write_text("version = 1, from data", encoding = "utf-8")

    upgrade_plugin_metadata = {
        "version_upgrade": {("preferences", 1): ("preferences", 2, upgradePreferences)},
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
        _Resources__config_storage_path = str(config_path),
        _Resources__data_storage_path = str(data_path)
    ), patch.object(MimeTypeDatabase, "_MimeTypeDatabase__custom_mimetypes", [mime_type]):
        upgrade_manager.upgrade()

    assert (config_path / "test.cfg").read_text(encoding = "utf-8") == expected_preferences
    assert (data_path / "test.cfg").read_text(encoding = "utf-8") == "version = 1, from data"
