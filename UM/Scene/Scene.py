# Copyright (c) 2022 Ultimaker B.V.
# Uranium is released under the terms of the LGPLv3 or higher.

from contextvars import ContextVar
from copy import deepcopy
import functools  # For partial to update files that were changed.
import os.path  # To watch files for changes.
import tempfile
import threading
from typing import Callable, List, Optional, Any, Dict, Tuple

from PyQt6.QtCore import QFileSystemWatcher  # To watch files for changes.

from UM.FileHandler.FileHandler import resolveAnySymlink
from UM.Logger import Logger
from UM.Math.Matrix import Matrix
from UM.Mesh.ReadMeshJob import ReadMeshJob  # To reload a mesh when its file was changed.
from UM.Message import Message  # To display a message for reloading files that were changed.
from UM.Scene.Camera import Camera
from UM.Scene.Iterator.BreadthFirstIterator import BreadthFirstIterator
from UM.Scene.SceneNode import SceneNode
from UM.Signal import Signal, signalemitter
from UM.i18n import i18nCatalog
from UM.Platform import Platform
if Platform.isWindows():
    from PyQt6.QtCore import QEventLoop  # Windows fix for using file watcher on removable devices.

i18n_catalog = i18nCatalog("uranium")
from time import time

_MeshKey = Tuple[Optional[str], bool]  # The ID of a mesh, and whether it is a part of a group.
_FileContents = Dict[_MeshKey, List[List[Matrix]]]  # Where the meshes in a file are. See _getTransformations.


# Readers also run outside mesh jobs, for example when opening a workspace. Only the
# worker reloading this file should defer recording it until the scene applies it.
_reloading_file: ContextVar[Optional[str]] = ContextVar("reloading_file", default = None)


class _ReloadMeshJob(ReadMeshJob):
    def __init__(self, file_path: str, on_reload: Callable, on_done: Optional[Callable]) -> None:
        super().__init__(file_path, add_to_recent_files = file_path != tempfile.gettempdir())
        # Signal connections are weak. Keep the callbacks alive for the lifetime of this job.
        self._on_reload = on_reload
        self._on_done = on_done
        self.finished.connect(on_reload)
        if on_done:
            self.finished.connect(on_done)

    def run(self) -> None:
        token = _reloading_file.set(self.getFileName())
        try:
            super().run()
        finally:
            _reloading_file.reset(token)


@signalemitter
class Scene:
    """Container object for the scene graph

    The main purpose of this class is to provide the root SceneNode.
    """

    def __init__(self) -> None:
        super().__init__()

        from UM.Scene.SceneNode import SceneNode
        self._root = SceneNode(name = "Root")
        self._root.setCalculateBoundingBox(False)
        self._connectSignalsRoot()
        self._active_camera: Optional[Camera] = None
        self._ignore_scene_changes: bool = False
        self._lock = threading.Lock()

        # Watching file for changes.
        self._file_watcher = QFileSystemWatcher()
        self._file_watcher.fileChanged.connect(self._onFileChanged)

        self._reload_message: Optional[Message] = None

        # Keep one snapshot per open. Reloads update the latest one.
        self._file_contents: Dict[str, List[_FileContents]] = {}
        self._pending_reloads: Dict[str, List[_ReloadMeshJob]] = {}

        self._metadata: Dict[str, Any] = {}

    def setMetaDataEntry(self, key: str, entry: Any) -> None:
        self._metadata[key] = entry

    def clearMetaData(self):
        self._metadata = {}

    def getMetaData(self):
        return self._metadata.copy()

    def _connectSignalsRoot(self) -> None:
        self._root.transformationChanged.connect(self.sceneChanged)
        self._root.childrenChanged.connect(self.sceneChanged)
        self._root.meshDataChanged.connect(self.sceneChanged)

    def _disconnectSignalsRoot(self) -> None:
        self._root.transformationChanged.disconnect(self.sceneChanged)
        self._root.childrenChanged.disconnect(self.sceneChanged)
        self._root.meshDataChanged.disconnect(self.sceneChanged)

    def setIgnoreSceneChanges(self, ignore_scene_changes: bool) -> None:
        if self._ignore_scene_changes != ignore_scene_changes:
            self._ignore_scene_changes = ignore_scene_changes
            if self._ignore_scene_changes:
                self._disconnectSignalsRoot()
            else:
                self._connectSignalsRoot()

    def getRoot(self) -> SceneNode:
        """Get the root node of the scene."""

        return self._root

    def setRoot(self, node: SceneNode) -> None:
        """Change the root node of the scene"""

        if self._root != node:
            if not self._ignore_scene_changes:
                self._disconnectSignalsRoot()
            self._root = node
            if not self._ignore_scene_changes:
                self._connectSignalsRoot()
            self.rootChanged.emit()

    rootChanged = Signal()

    def getActiveCamera(self) -> Optional[Camera]:
        """Get the camera that should be used for rendering."""

        return self._active_camera

    def getAllCameras(self) -> List[Camera]:
        cameras = []
        for node in BreadthFirstIterator(self._root):
            if isinstance(node, Camera):
                cameras.append(node)
        return cameras

    def setActiveCamera(self, name: str) -> None:
        """Set the camera that should be used for rendering.

        :param name: The name of the camera to use.
        """

        camera = self.findCamera(name)
        if camera and camera != self._active_camera:
            if self._active_camera:
                self._active_camera.perspectiveChanged.disconnect(self.sceneChanged)
            self._active_camera = camera
            self._active_camera.perspectiveChanged.connect(self.sceneChanged)
        else:
            Logger.log("w", "Couldn't find camera with name [%s] to activate!" % name)

    sceneChanged = Signal()
    """Signal that is emitted whenever something in the scene changes.

    :param object: The object that triggered the change.
    """

    def findObject(self, object_id: int) -> Optional[SceneNode]:
        """Find an object by id.

        :param object_id: The id of the object to search for, as returned by the python id() method.

        :return: The object if found, or None if not.
        """

        for node in BreadthFirstIterator(self._root):
            if id(node) == object_id:
                return node
        return None

    def findCamera(self, name: str) -> Optional[Camera]:
        for node in BreadthFirstIterator(self._root):
            if isinstance(node, Camera) and node.getName() == name:
                return node
        return None

    def addWatchedFile(self, file_path: str) -> None:
        """Add a file to be watched for changes.

        :param file_path: The path to the file that must be watched.
        """

        # File watcher causes cura to crash on windows if threaded from removable device (usb, ...).
        # Create QEventLoop earlier to fix this.
        if Platform.isWindows():
            QEventLoop()
        self._file_watcher.addPath(file_path)

    def removeWatchedFile(self, file_path: str) -> None:
        """Remove a file so that it will no longer be watched for changes.

        :param file_path: The path to the file that must no longer be watched.
        """

        self._file_watcher.removePath(file_path)

    def setFileContents(self, file_path: str, nodes: List[SceneNode], replace_last: bool = False) -> None:
        """Remember which meshes were read from a file, to be able to see what is different when it gets reloaded.

        :param file_path: The path to the file that was read.
        :param nodes: The nodes that were read from the file.
        :param replace_last: Whether this is still the same time that the file was read, but with the nodes changed.
        """

        if file_path == _reloading_file.get():
            return  # _reloadJobFinished records the completed result.

        if nodes:  # Otherwise reading failed, so keep what we have.
            # Keep the older ones: If the file gets opened again instead of reloaded, there are models from both in the scene.
            contents = self._file_contents.setdefault(file_path, [])
            if replace_last:
                del contents[-1:]
            contents.append(self._getContents(self._getMeshNodes(nodes)))

    @staticmethod
    def _getMeshNodes(nodes: List[SceneNode]) -> Dict[_MeshKey, List[SceneNode]]:
        """Get all nodes with a mesh. The same mesh can be in a file multiple times, so there can be multiple of each."""
        result = {}  # type: Dict[_MeshKey, List[SceneNode]]
        for node in nodes:
            for mesh_node in [node] + node.getAllChildren():
                mesh_data = mesh_node.getMeshData()
                if mesh_data:
                    result.setdefault((mesh_data.getMeshId(), mesh_node is not node), []).append(mesh_node)
        return result

    @staticmethod
    def _getTransformations(node: SceneNode) -> List[Matrix]:
        """Get the transformation of a node, followed by those of the groups that it's in. A group can be in a group too.

        This doesn't include the outermost node, since that is not a part of anything.
        """
        result = []  # type: List[Matrix]
        while node.getParent():
            result.append(node.getLocalTransformation())
            node = node.getParent()
        return result

    @classmethod
    def _getContents(cls, mesh_nodes: Dict[_MeshKey, List[SceneNode]]) -> _FileContents:
        return {key: [cls._getTransformations(node) for node in nodes] for key, nodes in mesh_nodes.items()}

    newModelsLoaded = Signal()
    """Emitted when a file is reloaded and there are models in it that weren't there before.

    These are not in the scene yet. It's up to the application to add them.
    :param nodes: A list of tuples, with each new node and the group in the scene that it's a part of. The group is None
    if the node isn't a part of an existing group.
    :param file_path: The path to the file that was reloaded.
    """

    def _onFileChanged(self, file_path: str) -> None:
        """Triggered whenever a file is changed that we currently have loaded."""

        try:
            if os.path.getsize(file_path) == 0:  # File is empty.
                return
        except EnvironmentError:  # Or it doesn't exist anymore, or we have no access anymore.
            return

        # On Mac the reload file dialog would pop up for recently downloaded files, even if the file did not change
        # prevent such unwanted updates by checking if the modified time is recent enough, otherwise don't show a popup
        if Platform.isOSX() and time() - os.path.getmtime(file_path) > 10000:
            return

        from UM.Scene.Iterator.DepthFirstIterator import DepthFirstIterator
        modified_nodes = [node for node in DepthFirstIterator(self.getRoot()) if node.getMeshData() and node.getMeshData().getFileName() == file_path]  # type: ignore

        if modified_nodes:
            # Hide the message if it was already visible
            # Todo: keep one message for each modified file, when multiple had been updated at same time
            if self._reload_message is not None:
                self._reload_message.hide()

            self._reload_message = Message(i18n_catalog.i18nc("@info", "Would you like to reload {filename}?").format(
                                                filename = os.path.basename(file_path)),
                                            title = i18n_catalog.i18nc("@info:title", "File has been modified"))
            self._reload_message.addAction("reload", i18n_catalog.i18nc("@action:button", "Reload"),
                                           icon = "",
                                           description = i18n_catalog.i18nc("@action:description", "This will trigger the modified files to reload from disk."))
            self._reload_callback = functools.partial(self._reloadNodes, modified_nodes, file_path)
            self._reload_message.actionTriggered.connect(self._reload_callback)
            self._reload_message.show()

    def reloadNodes(self, nodes: List["SceneNode"], file_path: str, on_done: Optional[Callable] = None):
        """Reloads a list of nodes.

        :param nodes: The list of nodes that needs to be reloaded.
        :param file_path: The path to the file that was reloaded.
        :param on_done: Optional callback to call when reloading is finished.
        """

        self._reloadNodes(nodes, file_path, "", "reload", on_done)

    def _reloadNodes(self, nodes: List["SceneNode"], file_path: str, message: str, action: str, on_done: Optional[Callable] = None) -> None:
        """Reloads a list of nodes after the user pressed the "Reload" button.

        :param nodes: The list of nodes that needs to be reloaded.
        :param file_path: The path to the file that was reloaded.
        :param message: The message that triggered the action to reload them.
        :param action: The button that triggered the action to reload them.
        :param on_done: Optional callback to call when reloading is finished.
        """

        if action != "reload":
            return
        if self._reload_message is not None:
            self._reload_message.hide()

        if not file_path or not os.path.isfile(file_path):  # File doesn't exist anymore.
            return

        file_path = resolveAnySymlink(file_path)
        previous_contents = self._file_contents.get(file_path, []).copy()
        reload_finished_callback = functools.partial(self._reloadJobFinished, nodes, previous_contents)
        job = _ReloadMeshJob(file_path, reload_finished_callback, on_done)
        self._pending_reloads.setdefault(file_path, []).append(job)
        job.start()

    def _reloadJobFinished(self, replaced_nodes: List[SceneNode], previous_contents: List[_FileContents], job: _ReloadMeshJob) -> None:
        """Triggered when reloading has finished.

        This then puts the resulting mesh data in the nodes, and looks for what is new in the file.
        Objects in the scene that are not in the reloaded file will be kept. (same as in the ReloadAll action)
        :param replaced_nodes: The nodes in the scene that came from this file.
        :param previous_contents: Snapshots of the file when the reload was requested, one per open.
        """
        file_path = job.getFileName()
        pending = self._pending_reloads.get(file_path, [])
        if job not in pending:
            return  # A newer reload already succeeded.
        failed = job.hasError() or not job.getResult()
        if failed:
            pending.remove(job)
        else:
            # A late result must not roll back the meshes or make additions look new again.
            del pending[:pending.index(job) + 1]
        if not pending:
            del self._pending_reloads[file_path]
        if failed:
            return

        mesh_nodes = self._getMeshNodes(job.getResult())
        last_contents = previous_contents[-1] if previous_contents else {}

        reloaded_nodes = []  # type: List[Tuple[SceneNode, SceneNode]]  # Nodes in the scene with their counterpart in the file.
        # Get all transformations before changing any, since parts can be in the same group.
        for replaced_node, transformations in [(node, self._getTransformations(node)) for node in replaced_nodes]:
            mesh_id = replaced_node.getMeshData().getMeshId()
            matching_nodes = mesh_nodes.get((mesh_id, False), [])
            matching_parts = mesh_nodes.get((mesh_id, True), [])
            # The parts with this mesh that were in the same place in their group, with their index in the file.
            previous_parts = [(index, part) for contents in reversed(previous_contents)
                              for index, part in enumerate(contents.get((mesh_id, True), [])) if part[:1] == transformations[:1]]
            if mesh_id is None:  # Not all file types have IDs. Without those we can't tell the parts of a group apart.
                matching_nodes = matching_nodes[-1:]
            elif matching_parts and (previous_parts or (mesh_id, False) not in last_contents):
                matching_nodes = matching_parts
            if not matching_nodes:
                continue

            # Parts of a group must keep fitting together, so they have to move along with changes in the file. Except
            # if the user moved a part: Then it's not in the same place as in the file any more.
            matching_node = matching_nodes[0]
            if previous_parts and matching_nodes is matching_parts:
                # Prefer the one for which the groups around it are in the same place too.
                index, previous_part = max(previous_parts, key = lambda part: transformations[:len(part[1])] == part[1])
                if index < len(matching_nodes):
                    matching_node = matching_nodes[index]
                    node = replaced_node
                    for current, previous, new in zip(transformations, previous_part, self._getTransformations(matching_node)):
                        if current == previous:
                            node.setTransformation(new)
                        node = node.getParent()
            replaced_node.setMeshData(matching_node.getMeshData())
            reloaded_nodes.append((replaced_node, matching_node))

        # Look for what wasn't in the file before. What was there but isn't in the scene now, was removed by the user.
        new_nodes = []  # type: List[SceneNode]
        for (mesh_id, is_part), nodes in mesh_nodes.items():
            if mesh_id is not None and last_contents:
                known_count = len(last_contents.get((mesh_id, True), []))
                if not is_part:
                    known_count += len(last_contents.get((mesh_id, False), []))
                new_nodes.extend(nodes[known_count:])

        new_models = []  # type: List[Tuple[SceneNode, Optional[SceneNode]]]
        for node in job.getResult():
            parts = [part for part in [node] + node.getAllChildren() if part.getMeshData()]
            new_parts = [part for part in parts if part in new_nodes]
            if new_parts and len(new_parts) == len(parts):
                new_models.append((node, None))
                continue
            for part in new_parts:  # Only some parts are new, so these belong in the groups that have the other parts.
                groups = []  # type: List[SceneNode]
                for replaced_node, matching_node in reloaded_nodes:
                    group = replaced_node.getParent()
                    if matching_node.getParent() == part.getParent() and group and group.callDecoration("isGroup") and group not in groups:
                        groups.append(group)
                new_models.extend((deepcopy(part), group) for group in groups)

        # Change this in place. If the user reloads again before this one is finished, that has the same previous contents.
        last_contents.clear()
        last_contents.update(self._getContents(mesh_nodes))
        if not previous_contents:
            self._file_contents.setdefault(file_path, [last_contents])

        if new_models:
            self.newModelsLoaded.emit(new_models, file_path)
