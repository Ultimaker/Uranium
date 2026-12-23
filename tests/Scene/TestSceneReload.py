# Copyright (c) 2026 UltiMaker
# Uranium is released under the terms of the LGPLv3 or higher.

from copy import deepcopy
from typing import List, Optional, Tuple
from unittest.mock import MagicMock, patch

import pytest

from UM.Math.Vector import Vector
from UM.Mesh.MeshBuilder import MeshBuilder
from UM.Mesh.MeshFileHandler import MeshFileHandler
from UM.Mesh.MeshReader import MeshReader
from UM.Scene.GroupDecorator import GroupDecorator
from UM.Scene.Iterator.DepthFirstIterator import DepthFirstIterator
from UM.Scene.Scene import Scene
from UM.Scene.SceneNode import SceneNode

FILE = "/models.3mf"


def model(name: str, height: float, bottom: float = 0, mesh_id: Optional[str] = "", x: float = 0) -> SceneNode:
    """A block that stands at the given place. The mesh ID is the same as the name if it's not given."""
    builder = MeshBuilder()
    builder.addCube(10, height, 10, Vector(0, height / 2, 0))
    builder.setFileName(FILE)
    builder.setMeshId(name if mesh_id == "" else mesh_id)
    node = SceneNode(name = name)
    node.setMeshData(builder.build())
    node.setPosition(Vector(x, bottom, 0))
    node.source_mime_type = MagicMock()
    return node


def group(*parts: SceneNode) -> SceneNode:
    node = SceneNode(name = "group")
    node.addDecorator(GroupDecorator())
    node.source_mime_type = MagicMock()
    for part in parts:
        node.addChild(part)
    return node


class FakeJob:
    """Reads the file in the same way as a ReadMeshJob, but only when we tell it to."""

    def __init__(self, read, *args, **kwargs) -> None:
        self._read = read
        self._result = None  # type: Optional[List[SceneNode]]
        self.finished = MagicMock()

    def start(self) -> None:
        self._result = self._read()

    def finish(self) -> None:
        for call in self.finished.connect.call_args_list:
            call.args[0](self)

    def getResult(self) -> Optional[List[SceneNode]]:
        return self._result

    def getFileName(self) -> str:
        return FILE


class Reloader:
    """A scene with a file in it that can be changed and reloaded."""

    def __init__(self) -> None:
        self.scene = Scene()
        self.application = MagicMock()
        self.application.getController().getScene.return_value = self.scene
        with patch.object(MeshFileHandler, "_FileHandler__instance", None):  # Because it's a singleton.
            self.file_handler = MeshFileHandler(self.application)
        self.new = []  # type: List[Tuple[SceneNode, Optional[SceneNode]]]
        self.scene.newModelsLoaded.emit = self._onNewModelsLoaded  # Signals only work if there is an application.

    def _onNewModelsLoaded(self, nodes: List[Tuple[SceneNode, Optional[SceneNode]]], file_path: str) -> None:
        assert file_path == FILE
        self.new.extend(nodes)
        for node, parent in nodes:
            (parent or self.scene.getRoot()).addChild(node)

    def read(self, nodes: List[SceneNode]) -> List[SceneNode]:
        reader = MeshReader()
        reader._read = lambda _: nodes
        with patch("UM.Application.Application.getInstance", MagicMock(return_value = self.application)):
            return self.file_handler.readerRead(reader, FILE)

    def load(self, *nodes: SceneNode) -> None:
        for node in self.read(list(nodes)):
            self.scene.getRoot().addChild(node)

    def startReload(self, *nodes: SceneNode) -> FakeJob:
        job = FakeJob(lambda: self.read(list(nodes)))
        with patch("UM.Scene.Scene.ReadMeshJob", MagicMock(return_value = job)), patch("os.path.isfile", MagicMock(return_value = True)):
            self.scene.reloadNodes([node for node in DepthFirstIterator(self.scene.getRoot()) if node.getMeshData()], FILE)
        return job

    def reload(self, *nodes: SceneNode) -> None:
        self.startReload(*nodes).finish()

    def blocks(self) -> List[Tuple[str, float, float, float]]:
        """The name, height, bottom and X position of all blocks in the scene."""
        result = []
        for node in DepthFirstIterator(self.scene.getRoot()):
            if node.getMeshData():
                box = node.getMeshData().getExtents(node.getWorldTransformation())
                result.append((node.getName(), pytest.approx(box.height), pytest.approx(box.bottom), pytest.approx(box.center.x)))
        return result


@pytest.fixture
def reloader() -> Reloader:
    return Reloader()


def test_newModel(reloader):
    reloader.load(model("a", 10), model("b", 10))
    new_model = model("c", 10)
    reloader.reload(model("a", 20), model("b", 10), new_model)
    assert reloader.new == [(new_model, None)]
    assert [block[:2] for block in reloader.blocks()] == [("a", 20), ("b", 10), ("c", 10)]

    # It's no longer new the next time.
    reloader.reload(model("a", 20), model("b", 10), model("c", 30))
    assert len(reloader.new) == 1
    assert [block[:2] for block in reloader.blocks()] == [("a", 20), ("b", 10), ("c", 30)]


def test_sameModelAgain(reloader):
    reloader.load(model("a", 10))
    reloader.reload(model("a", 10), model("a", 10, x = 20))
    assert len(reloader.blocks()) == 2


def test_removedByUser(reloader):
    reloader.load(model("a", 10), model("b", 10))
    reloader.scene.getRoot().getChildren()[1].setParent(None)
    reloader.reload(model("a", 20), model("b", 20))
    assert reloader.new == []
    assert [block[:2] for block in reloader.blocks()] == [("a", 20)]


def test_failedToRead(reloader):
    reloader.load(model("a", 10), model("b", 10))
    reloader.scene.getRoot().getChildren()[1].setParent(None)
    reloader.reload()
    reloader.reload(model("a", 20), model("b", 20), model("c", 10))
    assert [block[:2] for block in reloader.blocks()] == [("a", 20), ("c", 10)]


def test_reloadBeforePreviousFinished(reloader):
    reloader.load(model("a", 10))
    jobs = [reloader.startReload(model("a", 10), model("b", 10)) for _ in range(2)]
    for job in jobs:
        job.finish()
    assert [block[:2] for block in reloader.blocks()] == [("a", 10), ("b", 10)]


def test_partsKeepFitting(reloader):
    reloader.load(group(model("box", 10), model("lid", 2, bottom = 10)))
    scene_group = reloader.scene.getRoot().getChildren()[0]
    scene_group.setPosition(Vector(50, 0, 0))
    reloader.scene.getRoot().addChild(deepcopy(scene_group))

    reloader.reload(group(model("box", 25), model("lid", 2, bottom = 25)))
    assert reloader.new == []
    assert reloader.blocks() == [("box", 25, 0, 50), ("lid", 2, 25, 50)] * 2


def test_groupInGroup(reloader):
    def assembly(height: float) -> SceneNode:
        tops = [group(model("lid", 2), model("knob", 1, bottom = 2)) for _ in range(3)]
        for index, top in enumerate(tops):
            top.setPosition(Vector(index * 20, height, 0))
        return group(model("box", height), *tops)

    reloader.load(assembly(10))
    reloader.scene.getRoot().getChildren()[0].getChildren()[3].translate(Vector(0, 0, 30))  # Moved by the user, so this one stays.
    reloader.reload(assembly(25))
    assert reloader.new == []
    assert reloader.blocks() == [("box", 25, 0, 0), ("lid", 2, 25, 0), ("knob", 1, 27, 0), ("lid", 2, 25, 20), ("knob", 1, 27, 20), ("lid", 2, 10, 40), ("knob", 1, 12, 40)]


def test_openedAgainAfterChange(reloader):
    for height in (10, 15):
        reloader.load(group(model("box", height), model("lid", 2, bottom = height)))
    reloader.reload(group(model("box", 25), model("lid", 2, bottom = 25)))
    assert reloader.new == []
    assert reloader.blocks() == [("box", 25, 0, 0), ("lid", 2, 25, 0)] * 2


def test_samePartMultipleTimes(reloader):
    reloader.load(group(*[model("screw", 10, x = x) for x in (0, 20, 40)]))
    reloader.reload(group(*[model("screw", 15, x = x) for x in (20, 40, 60, 80)]))
    assert reloader.blocks() == [("screw", 15, 0, x) for x in (20, 40, 60, 80)]


def test_modelIsAlsoAPart(reloader):
    reloader.load(model("a", 10), group(model("a", 10), model("lid", 2, bottom = 10)))
    reloader.reload(model("a", 25), group(model("a", 25), model("lid", 2, bottom = 25)))
    assert reloader.scene.getRoot().getChildren()[0].getPosition() == Vector(0, 0, 0)  # It's not a part, so it stays in place.
    assert reloader.blocks()[1:] == [("a", 25, 0, 0), ("lid", 2, 25, 0)]


def test_partMovedByUser(reloader):
    reloader.load(group(model("box", 10), model("lid", 2, bottom = 10)))
    reloader.scene.getRoot().getChildren()[0].getChildren()[1].translate(Vector(30, 0, 0))
    reloader.reload(group(model("box", 25), model("lid", 2, bottom = 25)))
    assert reloader.blocks() == [("box", 25, 0, 0), ("lid", 2, 10, 30)]


def test_newPart(reloader):
    reloader.load(group(model("box", 10), model("lid", 2, bottom = 10)))
    reloader.scene.getRoot().addChild(deepcopy(reloader.scene.getRoot().getChildren()[0]))
    reloader.reload(group(model("box", 10), model("lid", 2, bottom = 10), model("knob", 1, bottom = 12)))
    assert [parent for _, parent in reloader.new] == reloader.scene.getRoot().getChildren()
    assert reloader.blocks() == [("box", 10, 0, 0), ("lid", 2, 10, 0), ("knob", 1, 12, 0)] * 2


def test_newPartInGroupInGroup(reloader):
    def assembly(height: float, *new_parts: SceneNode) -> SceneNode:
        tops = [group(model("lid", 2), model("knob", 1, bottom = 2), *new_parts), group(model("lid", 2), model("knob", 1, bottom = 2))]
        for index, top in enumerate(tops):
            top.setPosition(Vector(index * 20, height, 0))
        return group(model("box", height), *tops)

    reloader.load(assembly(10))
    reloader.reload(assembly(25, model("cap", 1, bottom = 3)))
    assert [parent for _, parent in reloader.new] == [reloader.scene.getRoot().getChildren()[0].getChildren()[1]]
    assert ("cap", 1, 28, 0) in reloader.blocks()


def test_newPartOfRemovedGroup(reloader):
    reloader.load(model("a", 10), group(model("box", 10), model("lid", 2, bottom = 10)))
    reloader.scene.getRoot().getChildren()[1].setParent(None)
    reloader.reload(model("a", 10), group(model("box", 10), model("lid", 2, bottom = 10), model("knob", 1, bottom = 12)))
    assert reloader.new == []


def test_onePartLeft(reloader):
    reloader.load(group(model("box", 10), model("lid", 2, bottom = 10)))
    reloader.reload(model("box", 10, x = 70))
    assert reloader.blocks() == [("box", 10, 0, 0), ("lid", 2, 10, 0)]


def test_partsWithoutIds(reloader):
    reloader.load(group(model("box", 10, mesh_id = None), model("lid", 2, bottom = 10, mesh_id = None)))
    reloader.reload(group(model("box", 25, mesh_id = None), model("lid", 2, bottom = 25, mesh_id = None)))
    assert reloader.blocks() == [("box", 10, 0, 0), ("lid", 2, 10, 0)]
