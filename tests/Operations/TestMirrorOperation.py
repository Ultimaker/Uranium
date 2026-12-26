from copy import deepcopy

import numpy
import pytest

from UM.Math.Vector import Vector
from UM.Mesh.MeshData import MeshData
from UM.Operations.MirrorOperation import MirrorOperation
from UM.Scene.SceneNode import SceneNode


def triangle(parent, indexed=False):
    node = SceneNode(parent)
    node.setMeshData(MeshData(
        vertices=numpy.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=numpy.float32),
        normals=numpy.array([[0, 0, 1]] * 3, dtype=numpy.float32),
        indices=numpy.array([[0, 1, 2]], dtype=numpy.int32) if indexed else None
    ))
    return node


def assert_facing_up(node):
    mesh = node.getMeshData().getTransformed(node.getWorldTransformation())
    _, normal = mesh.getFacePlane(0)
    numpy.testing.assert_allclose(normal, [0, 0, 1])


@pytest.mark.parametrize("indexed", [False, True])
def test_mirror_copy_preserves_original(indexed):
    root = SceneNode()
    original = triangle(root, indexed)
    copy = deepcopy(original)
    root.addChild(copy)
    operation = MirrorOperation(copy, Vector(-1, 1, 1), mirror_around_center=True)

    for action, x_scale in ((operation.redo, -1), (operation.undo, 1), (operation.redo, -1)):
        action()
        assert copy.getWorldTransformation().getData()[0, 0] == x_scale
        assert_facing_up(original)
        assert_facing_up(copy)
        numpy.testing.assert_array_equal(original.getMeshData().getNormals()[0], [0, 0, 1])


def test_mirror_group_with_shared_mesh():
    group = SceneNode(parent=SceneNode())
    child = triangle(group)
    group.addChild(deepcopy(child))

    MirrorOperation(group, Vector(-1, 1, 1)).redo()

    for node in group.getChildren():
        assert_facing_up(node)


def test_merged_mirrors_restore_winding_and_position():
    node = triangle(SceneNode())
    node.setPosition(Vector(3, 4, 0))
    before = node.getLocalTransformation()
    first = MirrorOperation(node, Vector(-1, 1, 1), mirror_around_center=True)
    first.redo()
    second = MirrorOperation(node, Vector(1, -1, 1), mirror_around_center=True)
    second.redo()
    after = node.getLocalTransformation()

    merged = second.mergeWith(first)
    merged.undo()
    assert node.getLocalTransformation() == before
    assert_facing_up(node)
    merged.redo()
    assert node.getLocalTransformation() == after
    assert_facing_up(node)
