import math

import pytest

from UM.Math.Quaternion import Quaternion
from UM.Math.Vector import Vector
from UM.Mesh.MeshBuilder import MeshBuilder
from UM.Operations.LayFlatOperation import LayFlatOperation
from UM.Scene.SceneNode import SceneNode


@pytest.mark.parametrize("tilt, expected_tilt", [(0, 0), (15, 0), (165, 180)])
def test_layFlatInPlace(tilt: int, expected_tilt: int) -> None:
    mesh = MeshBuilder()
    mesh.addCube(30, 10, 16)
    node = SceneNode()
    node.setMeshData(mesh.build())
    heading = Quaternion.fromAngleAxis(math.radians(30), Vector.Unit_Y)
    node.setOrientation(heading * Quaternion.fromAngleAxis(math.radians(tilt), Vector.Unit_Z))
    node.setPosition(Vector(35, 20 if tilt else 5, -25))
    original = node.getLocalTransformation()

    operation = LayFlatOperation(node)
    operation.redo()  # The operation stack pushes the operation before the lay-flat job runs.
    operation.process()

    expected = heading * Quaternion.fromAngleAxis(math.radians(expected_tilt), Vector.Unit_Z)
    expected_transform = expected.toMatrix()
    expected_transform.setTranslation(Vector(35, 5, -25))
    assert node.getLocalTransformation().getData() == pytest.approx(expected_transform.getData(), abs=1e-5)
    result = node.getLocalTransformation()

    operation.undo()
    assert node.getLocalTransformation() == original
    operation.redo()
    assert node.getLocalTransformation() == result
