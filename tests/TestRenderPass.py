# Copyright (c) 2026 UltiMaker
# Uranium is released under the terms of the LGPLv3 or higher.

from unittest.mock import MagicMock, patch

from UM.View.RenderPass import RenderPass


def test_bindRemovesScissorBeforeClearing():
    """Qt Quick can leave its scissor test on, which would limit the clear and all drawing to a part of the buffer."""
    gl = MagicMock()
    enabled = {gl.GL_SCISSOR_TEST}
    enabled_during_clear = []
    gl.glEnable.side_effect = enabled.add
    gl.glDisable.side_effect = enabled.discard
    gl.glClear.side_effect = lambda mask: enabled_during_clear.append(set(enabled))

    with patch("UM.View.GL.OpenGL.OpenGL.getInstance") as get_open_gl, \
            patch("UM.Qt.QtApplication.QtApplication.getInstance") as get_application:
        get_open_gl.return_value.getBindingsObject.return_value = gl
        get_application.return_value.isShuttingDown.return_value = False
        RenderPass("test", 10, 10).bind()

    assert len(enabled_during_clear) == 1
    assert gl.GL_SCISSOR_TEST not in enabled_during_clear[0]  # The whole buffer gets cleared.
    assert gl.GL_SCISSOR_TEST not in enabled  # The whole buffer can be drawn to.
