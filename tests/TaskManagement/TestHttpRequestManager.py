import time
from unittest import mock

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QCoreApplication, QEvent, QEventLoop, QTimer
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply

from UM.TaskManagement.HttpRequestManager import HttpRequestManager
from UM.TaskManagement.HttpRequestScope import HttpRequestScope


@pytest.fixture(scope = "session")
def qt_application():
    # Destroying the application between tests also destroys shared Qt objects.
    return QCoreApplication.instance() or QCoreApplication([])


@pytest.mark.parametrize("url, expected_error, reachable", [
    ("unsupported://local", QNetworkReply.NetworkError.ProtocolUnknownError, True),
    ("http://", QNetworkReply.NetworkError.HostNotFoundError, False),
])
def test_repeatedRequestErrors(monkeypatch, qt_application, url, expected_error, reachable):
    monkeypatch.setattr(HttpRequestManager, "_HttpRequestManager__instance", None)
    manager = HttpRequestManager()
    loop = QEventLoop()

    def onError(reply, error):
        # A callback can run a nested event loop while another request finishes.
        qt_application.sendPostedEvents(manager, manager.event_type)
        if not sip.isdeleted(previous):
            qt_application.sendPostedEvents(previous, QEvent.Type.DeferredDelete)
        errors.append((reply.error() if not sip.isdeleted(reply) else None, error))
        if len(errors) == 2:
            loop.quit()

    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    for _ in range(3):
        errors = []
        previous = manager.findChild(QNetworkAccessManager)
        requests = [manager.get(url, scope = HttpRequestScope(), error_callback = onError) for _ in range(2)]
        timer.start(5000)
        loop.exec()
        timer.stop()
        if not sip.isdeleted(previous):
            qt_application.sendPostedEvents(previous, QEvent.Type.DeferredDelete)
        assert errors == [(expected_error, expected_error)] * 2
        assert sip.isdeleted(previous) is not reachable
        # Callers can keep the request, so it must not hand out a reply that was deleted along with its manager.
        assert [request.reply is None for request in requests] == [not reachable] * 2
        assert manager.isInternetReachable is reachable
        assert len(manager.findChildren(QNetworkAccessManager)) == 1


def test_abortBeforeStart(monkeypatch, qt_application):
    monkeypatch.setattr(HttpRequestManager, "_HttpRequestManager__instance", None)
    manager = HttpRequestManager()
    errors = []
    request = manager.get("unsupported://local", scope = HttpRequestScope(),
                          error_callback = lambda reply, error: errors.append(error))
    qt_application.sendPostedEvents(manager, manager.event_type)  # Issue the request, but don't let Qt start it yet.
    manager.abortRequest(request)
    for _ in range(10):  # Qt finishes the request for the abort, and again when it tries to start it.
        qt_application.processEvents()
    assert errors == [QNetworkReply.NetworkError.OperationCanceledError]


#
# Test a GET request and it should succeed.
#
@pytest.mark.skip(reason = "This runs and works perfectly fine if you run this without junitxml.")
def test_getSuccessful() -> None:
    app = QCoreApplication([])
    http_request_manager = HttpRequestManager.getInstance()

    cbo = mock.Mock()

    def callback(*args, **kwargs):
        cbo.callback(*args, **kwargs)
        # quit now so we don't need to wait
        http_request_manager.callLater(0, app.quit)

    request_data = http_request_manager.get(url = "http://localhost:8080/success", callback = callback)
    # Make sure that if something goes wrong, we quit after 10 seconds
    http_request_manager.callLater(10.0, app.quit)

    app.exec()
    http_request_manager.cleanup()  # Remove all unscheduled events

    cbo.callback.assert_called_once_with(request_data.reply)


#
# Test a GET request and it should fail with a 404 Page Not Found.
#
@pytest.mark.skip(reason = "This runs and works perfectly fine if you run this without junitxml.")
def test_getFail404() -> None:
    app = QCoreApplication([])
    http_request_manager = HttpRequestManager.getInstance()

    cbo = mock.Mock()

    def callback(*args, **kwargs):
        cbo.callback(*args, **kwargs)
        # quit now so we don't need to wait
        http_request_manager.callLater(0, app.quit)

    def error_callback(*args, **kwargs):
        cbo.error_callback(*args, **kwargs)
        # quit now so we don't need to wait
        http_request_manager.callLater(0, app.quit)

    request_data = http_request_manager.get(url = "http://localhost:8080/do_not_exist",
                                            callback = callback,
                                            error_callback = error_callback)
    # Make sure that if something goes wrong, we quit after 10 seconds
    http_request_manager.callLater(10.0, app.quit)

    app.exec()
    http_request_manager.cleanup()  # Remove all unscheduled events

    cbo.error_callback.assert_called_once_with(request_data.reply, QNetworkReply.NetworkError.ContentNotFoundError)
    cbo.callback.assert_not_called()


#
# Test a GET request and it should time out.
#
@pytest.mark.skip(reason = "This runs and works perfectly fine if you run this without junitxml.")
def test_getTimeout() -> None:
    app = QCoreApplication([])
    http_request_manager = HttpRequestManager.getInstance()

    cbo = mock.Mock()

    def error_callback(*args, **kwargs):
        cbo.error_callback(*args, **kwargs)
        # quit now so we don't need to wait
        http_request_manager.callLater(0, app.quit)

    request_data = http_request_manager.get(url = "http://localhost:8080/timeout",
                                            error_callback = error_callback, timeout = 1)
    # Make sure that if something goes wrong, we quit after 10 seconds
    http_request_manager.callLater(10.0, app.quit)

    app.exec()
    http_request_manager.cleanup()  # Remove all unscheduled events

    cbo.error_callback.assert_called_once_with(request_data.reply, QNetworkReply.NetworkError.OperationCanceledError)
    assert request_data.is_aborted_due_to_timeout


#
# Test a GET request that requires Basic Auth to access. This test provides correct auth data and expects an HTTP
# 200 as a result.
#
@pytest.mark.skip(reason = "This runs and works perfectly fine if you run this without junitxml.")
def test_getBasicAuthSuccess() -> None:
    app = QCoreApplication([])
    http_request_manager = HttpRequestManager.getInstance()

    cbo = mock.Mock()

    def callback(*args, **kwargs):
        cbo.callback(*args, **kwargs)
        # quit now so we don't need to wait
        http_request_manager.callLater(0, app.quit)

    def error_callback(*args, **kwargs):
        cbo.callback(*args, **kwargs)
        # quit now so we don't need to wait
        http_request_manager.callLater(0, app.quit)

    request_data = http_request_manager.get(url="http://localhost:8080/auth",
                                            headers_dict = {"Authorization": "Basic dXNlcjp1c2Vy"},
                                            callback = callback,
                                            error_callback=error_callback)
    # Make sure that if something goes wrong, we quit after 10 seconds
    http_request_manager.callLater(10.0, app.quit)

    app.exec()
    http_request_manager.cleanup()  # Remove all unscheduled events

    cbo.callback.assert_called_once_with(request_data.reply)
    cbo.error_callback.assert_not_called()

#
# Test a GET request that requires Basic Auth to access. This test doesn't provide auth data and expects an HTTP
# 401 as a result.
#
@pytest.mark.skip(reason = "This runs and works perfectly fine if you run this without junitxml.")
def test_getBasicAuthFail() -> None:
    app = QCoreApplication([])
    http_request_manager = HttpRequestManager.getInstance()

    cbo = mock.Mock()

    def callback(*args, **kwargs):
        cbo.callback(*args, **kwargs)
        # quit now so we don't need to wait
        http_request_manager.callLater(0, app.quit)

    def error_callback(*args, **kwargs):
        cbo.error_callback(*args, **kwargs)
        # quit now so we don't need to wait
        http_request_manager.callLater(0, app.quit)

    request_data = http_request_manager.get(url="http://localhost:8080/auth",
                                            callback=callback,
                                            error_callback = error_callback)
    # Make sure that if something goes wrong, we quit after 10 seconds
    http_request_manager.callLater(10.0, app.quit)

    app.exec()
    http_request_manager.cleanup()  # Remove all unscheduled events

    cbo.error_callback.assert_called_once_with(request_data.reply, request_data.reply.error())
    cbo.callback.assert_not_called()
