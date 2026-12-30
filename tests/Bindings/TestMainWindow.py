from unittest.mock import MagicMock

from PyQt6.QtQuick import QQuickWindow

from UM.Qt.Bindings.MainWindow import MainWindow


def test_toggleFullscreenAfterNativeEntry():
    window = MagicMock(spec = MainWindow)
    MainWindow.exitFullscreen(window)
    window.setVisibility.reset_mock()

    # The macOS green button enters full screen without invoking toggleFullscreen.
    window.visibility.return_value = QQuickWindow.Visibility.FullScreen
    MainWindow.toggleFullscreen(window)

    window.setVisibility.assert_called_once_with(QQuickWindow.Visibility.Windowed)
