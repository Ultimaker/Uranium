# Copyright (c) 2026 UltiMaker
# Uranium is released under the terms of the LGPLv3 or higher.

from unittest.mock import MagicMock, patch

from PyQt6.QtCore import QDir
import pytest

from ..LocalFileOutputDevice import LocalFileOutputDevice


@pytest.mark.parametrize("use_fixed_paths, relative_file, expected_folder", [
    (False, None, "new_folder"),
    (True, None, "old_folder"),
    (False, "model.stl", "."),
    (False, "new_folder/model.stl", "new_folder"),
])
def test_rememberFolderOfSavedFile(tmp_path, monkeypatch, use_fixed_paths, relative_file, expected_folder):
    """The next save must start in the folder of the saved file, unless the user chose a fixed folder."""
    monkeypatch.chdir(tmp_path)
    old_folder = tmp_path / "old_folder"
    new_folder = tmp_path / "new_folder"
    old_folder.mkdir()
    new_folder.mkdir()
    file_name = relative_file or str(new_folder / "model.stl")

    preferences = {
        "local_file/last_used_type": "model/stl",
        "local_file/dialog_save_path": str(old_folder),
        "local_file/use_fixed_dialog_paths": use_fixed_paths
    }
    application = MagicMock()
    application.getPreferences().getValue = preferences.get
    application.getPreferences().setValue = preferences.__setitem__

    file_handler = MagicMock()
    file_handler.getSupportedFileTypesWrite.return_value = [
        {"mime_type": "model/stl", "extension": "stl", "description": "STL File", "hide_in_file_dialog": False}
    ]

    dialog = MagicMock()
    dialog.directory.return_value = QDir(str(old_folder))  # The file dialog on Linux doesn't update this.
    dialog.selectedFiles.return_value = [file_name]
    dialog.selectedNameFilter.return_value = "STL File (*.stl)"

    module = LocalFileOutputDevice.__module__
    with patch("UM.Application.Application.getInstance", MagicMock(return_value = application)):
        with patch(module + ".QFileDialog", MagicMock(return_value = dialog)):
            device = LocalFileOutputDevice()
            with patch.object(device, "_performWrite") as perform_write:
                device.requestWrite([MagicMock()], "model", file_handler = file_handler)

    assert perform_write.call_args.args[0] == file_name
    assert preferences["local_file/dialog_save_path"] == str(tmp_path / expected_folder)
