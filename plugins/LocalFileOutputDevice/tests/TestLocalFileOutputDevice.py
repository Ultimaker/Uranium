# Copyright (c) 2026 UltiMaker
# Uranium is released under the terms of the LGPLv3 or higher.

from unittest.mock import MagicMock, patch

from PyQt6.QtCore import QDir
import pytest

from ..LocalFileOutputDevice import LocalFileOutputDevice


@pytest.mark.parametrize("use_fixed_paths, expected_folder", [(False, "/new_folder"), (True, "/old_folder")])
def test_rememberFolderOfSavedFile(use_fixed_paths, expected_folder):
    """The next save must start in the folder of the saved file, unless the user chose a fixed folder."""
    preferences = {
        "local_file/last_used_type": "model/stl",
        "local_file/dialog_save_path": "/old_folder",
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
    dialog.directory.return_value = QDir("/old_folder")  # The file dialog on Linux doesn't update this.
    dialog.selectedFiles.return_value = ["/new_folder/model.stl"]
    dialog.selectedNameFilter.return_value = "STL File (*.stl)"

    module = LocalFileOutputDevice.__module__
    with patch("UM.Application.Application.getInstance", MagicMock(return_value = application)):
        with patch(module + ".QFileDialog", MagicMock(return_value = dialog)):
            device = LocalFileOutputDevice()
            with patch.object(device, "_performWrite") as perform_write:
                device.requestWrite([MagicMock()], "model", file_handler = file_handler)

    assert perform_write.call_args.args[0] == "/new_folder/model.stl"
    assert preferences["local_file/dialog_save_path"] == expected_folder
