# Copyright (c) 2026 UltiMaker
# Uranium is released under the terms of the LGPLv3 or higher.

from unittest.mock import MagicMock, patch

import pytest

from UM.Math.AxisAlignedBox import AxisAlignedBox
from UM.Math.Vector import Vector
from UM.Mesh.MeshBuilder import MeshBuilder
from UM.Mesh.MeshReader import MeshReader
from UM.Mesh.ReadMeshJob import ReadMeshJob
from UM.Scene.SceneNode import SceneNode


def loadWithScaleToFit(model_height, maximum_bounds):
    """Load a model of the given height with "scale to fit" enabled.

    :return: The loaded node, and the text of the message about the scaling.
    """

    builder = MeshBuilder()
    builder.addCube(10, model_height, 10, Vector(0, model_height / 2, 0))
    node = SceneNode()
    node.setMeshData(builder.build())

    application = MagicMock()
    application.getInstance.return_value = application
    application.getController().getScene()._maximum_bounds = maximum_bounds
    application.getPreferences().getValue = {"mesh/scale_to_fit": True, "mesh/scale_tiny_meshes": True}.get
    handler = application.getMeshFileHandler()
    handler.getReaderForFile().preRead.return_value = MeshReader.PreReadResult.accepted
    handler.getReaderForFile().emptyFileHintSet.return_value = False
    handler.readerRead.return_value = [node]

    with patch("UM.Qt.QtApplication.QtApplication.getInstance", MagicMock(return_value = application)):
        with patch("UM.FileHandler.ReadFileJob.Message"), patch("UM.Mesh.ReadMeshJob.Message") as message:
            job = ReadMeshJob("model.stl", handler)
            job.run()

    assert job.getResult() == [node]
    return node, message.call_args[0][0]


@pytest.mark.parametrize("model_height", range(500, 1500, 100))
def test_scaleToFitStaysWithinBounds(model_height):
    # A build height that isn't a round number, as you get when compensating for material shrinkage.
    maximum_bounds = AxisAlignedBox(Vector(-100, 0, -100), Vector(100, 319.9 * 100 / 100.4, 100))

    node, _ = loadWithScaleToFit(model_height, maximum_bounds)

    assert not node.collidesWithBbox(maximum_bounds)
    assert node.getBoundingBox().height == pytest.approx(maximum_bounds.height, abs = 0.01)


def test_scaleToFitMessage():
    maximum_bounds = AxisAlignedBox(Vector(-100, 0, -100), Vector(100, 200, 100))

    _, message = loadWithScaleToFit(400, maximum_bounds)

    assert "50%" in message  # The room left for rounding errors shouldn't be visible to the user.
