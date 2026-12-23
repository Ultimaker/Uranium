
from unittest.mock import patch, MagicMock
import sys
import os
import numpy
import pytest

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import RotateTool
from UM.Math.Ray import Ray
from UM.Math.Vector import Vector
from UM.Mesh.MeshData import MeshData
from UM.Scene.SceneNode import SceneNode

mocked_scene = MagicMock()

@pytest.fixture()
def rotate_tool():
    application = MagicMock()
    controller = MagicMock()
    application.getController = MagicMock(return_value=controller)
    controller.getScene = MagicMock(return_value=mocked_scene)
    mocked_scene.reset_mock()
    with patch("UM.Application.Application.getInstance", MagicMock(return_value=application)):
        return RotateTool.RotateTool()


@pytest.mark.parametrize("data", [
    {"attribute": "rotationSnapAngle", "value": 32},
    {"attribute": "rotationSnap", "value": False},
])
def test_getAndSet(data, rotate_tool):
    # Convert the first letter into a capital
    attribute = list(data["attribute"])
    attribute[0] = attribute[0].capitalize()
    attribute = "".join(attribute)

    # mock the correct emit
    rotate_tool.propertyChanged = MagicMock()

    # Attempt to set the value
    getattr(rotate_tool, "set" + attribute)(data["value"])

    # Check if signal fired.
    assert rotate_tool.propertyChanged.emit.call_count == 1

    # Ensure that the value got set
    assert getattr(rotate_tool, "get" + attribute)() == data["value"]

    # Attempt to set the value again
    getattr(rotate_tool, "set" + attribute)(data["value"])
    # The signal should not fire again
    assert rotate_tool.propertyChanged.emit.call_count == 1


@pytest.mark.parametrize("vertices", [
    [[0, 0, 0], [1, 0, 0], [0, 1, 0]],
    [[1, 0, 0], [0, 0, 0], [0, 1, 0]]  # Reversed, as can be the case after mirroring.
])
def test_selectedFaceIsLaidDown(vertices, rotate_tool):
    node = SceneNode()
    node.setMeshData(MeshData(vertices = numpy.array(vertices, dtype = numpy.float32)))
    mocked_scene.findObject = MagicMock(return_value = node)
    # Look at the face from the front.
    mocked_scene.getActiveCamera().getRay = MagicMock(return_value = Ray(Vector(0, 0, 10), Vector(0, 0, -1)))
    rotate_tool._faces_selection_pass = MagicMock()
    rotate_tool._faces_selection_pass.getFaceIdAtPosition = MagicMock(return_value = 0)

    with patch("RotateTool.GroupedOperation"), patch("RotateTool.GravityOperation"), patch("RotateTool.RotateOperation") as rotate_operation:
        rotate_tool._onSelectedFaceChanged(id(node), 0, 0)

    # The side that was in front should now be facing down.
    rotation = rotate_operation.call_args[0][1]
    assert rotation.rotate(Vector(0, 0, 1)).equals(Vector(0, -1, 0), epsilon = 1e-5)
