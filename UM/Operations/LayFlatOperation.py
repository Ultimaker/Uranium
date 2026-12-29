# Copyright (c) 2021 Ultimaker B.V.
# Uranium is released under the terms of the LGPLv3 or higher.

from typing import Optional, Union

from . import Operation

from UM.Operations.GravityOperation import GravityOperation
from UM.Mesh.MeshData import transformVertices
from UM.Scene.SceneNode import SceneNode
from UM.Math.Matrix import Matrix
from UM.Math.Vector import Vector
from UM.Math.Quaternion import Quaternion

from UM.Signal import Signal

import math
import time


class LayFlatOperation(Operation.Operation):
    """Operation that lays a mesh flat on the scene."""

    progress = Signal()
    """Signal that indicates that the progress meter has changed."""

    def __init__(self, node: SceneNode, orientation: Optional[Quaternion] = None) -> None:
        """Creates the operation.

        An optional orientation may be added if the answer of this lay flat
        operation is already known.

        :param node: The scene node to apply the operation on.
        :param orientation: A pre-calculated result orientation.
        """

        super().__init__()
        self._node = node #Node the operation is applied on.

        self._progress_emit_time = None #Time when the progress signal was most recently emitted.
        self._progress = 0 #Current progress. Expressed in number of vertices it has processed (ranging from 0 to n).

        self._old_transformation = node.getLocalTransformation()
        self._new_transformation: Optional[Matrix] = None
        self._orientation = orientation

    def process(self) -> None:
        """Computes some orientation to hopefully lay the object flat.

        No promises! This algorithm finds the lowest three vertices and lays
        them flat. This is a rather naive heuristic, but fast and practical.
        """

        # Based on https://github.com/daid/Cura/blob/SteamEngine/Cura/util/printableObject.py#L207
        # Note: Y & Z axis are swapped

        #Transform mesh first to get the current positions of the vertices.
        transformed_vertices = self._node.getMeshDataTransformedVertices()

        if transformed_vertices is None or len(transformed_vertices) == 0:
            return
        min_y_vertex = transformed_vertices[transformed_vertices.argmin(0)[1]]
        dot_min = 1.0 #Minimum y-component of direction vector.
        dot_v = None

        #Find the second-lowest vertex.
        for v in transformed_vertices:
            diff = v - min_y_vertex #From this vertex to the lowest vertex.
            length = math.sqrt(diff[0] * diff[0] + diff[1] * diff[1] + diff[2] * diff[2])
            if length < 5: #Ignore lines smaller than half a centimetre. It's unreliable at such small distances.
                continue
            dot = (diff[1] / length) #Y-component of direction vector.
            if dot_min > dot:
                dot_min = dot
                dot_v = diff
            self._emitProgress(1)

        if dot_v is None: #Couldn't find any vertex further than 5mm from the lowest vertex.
            self._emitProgress(len(transformed_vertices))
            return

        # Align the lowest edge with X for the second pass without moving the scene node.
        yaw = Quaternion.fromAngleAxis(math.atan2(dot_v[2], dot_v[0]), Vector.Unit_Y)
        alignment = Quaternion.fromAngleAxis(-math.asin(dot_min), Vector.Unit_Z) * yaw
        transformed_vertices = transformVertices(transformed_vertices - min_y_vertex, alignment.toMatrix())

        min_y_vertex = transformed_vertices[transformed_vertices.argmin(0)[1]]
        dot_min = 1.0
        dot_v = None

        #Find the second-lowest vertex again.
        for v in transformed_vertices:
            diff = v - min_y_vertex #From this vertex to the lowest vertex.
            length = math.sqrt(diff[2] * diff[2] + diff[1] * diff[1])
            if length < 5: #Ignore lines smaller than half a centimetre. It's unreliable at such small distances.
                continue
            dot = (diff[1] / length) #Y-component of direction vector.
            if dot_min > dot:
                dot_min = dot
                dot_v = diff
            self._emitProgress(1)

        if dot_v is None: #Couldn't find any vertex further than 5mm from the lowest vertex.
            return

        #Rotate the mesh such that the second-lowest vertex gets the same height as the lowest vertex.
        if dot_v[2] < 0:
            rad = -math.asin(dot_min)
        else:
            rad = math.asin(dot_min)
        alignment = Quaternion.fromAngleAxis(rad, Vector.Unit_X) * alignment

        # Recover the supporting plane's normal before alignment so the search's yaw is never applied.
        normal = alignment.getInverse().rotate(Vector.Unit_Y)
        tilt = Quaternion.rotationTo(normal, Vector.Unit_Y)
        if tilt == Quaternion() or not self._node.isEnabled():
            return

        # Apply the world-space tilt about the node's own pivot, even inside a rotated group.
        transformation = self._node.getWorldTransformation()
        transformation.preMultiply(tilt.toMatrix())
        parent = self._node.getParent()
        if parent is not None:
            transformation.preMultiply(parent.getWorldTransformation().getInverse())
        transformation.setTranslation(self._node.getPosition())
        self._node.setTransformation(transformation)
        self._dropToBuildPlate()

    def _emitProgress(self, progress):
        """Increments the progress.

        This lets the progress bar update to give the user an impression of how
        long he still has to wait.

        :param progress: The amount of progress made since the last emission.
        """

        # Rate-limited progress notification
        # This is done to prevent the UI from being flooded with progress signals.
        self._progress += progress
        new_time = time.monotonic()
        if not self._progress_emit_time or new_time - self._progress_emit_time > 0.5: #Must be longer than half a second ago.
            self._progress_emit_time = new_time
            self.progress.emit(self._progress)
            self._progress = 0

    def _dropToBuildPlate(self) -> None:
        GravityOperation(self._node).redo()
        self._new_transformation = self._node.getLocalTransformation()

    def undo(self) -> None:
        """Undoes this lay flat operation."""

        self._node.setTransformation(self._old_transformation)

    def redo(self) -> None:
        """Re-does this lay flat operation."""

        if self._new_transformation is not None:
            self._node.setTransformation(self._new_transformation)
        else:
            if self._orientation is not None:
                self._node.setOrientation(self._orientation)
            self._dropToBuildPlate()

    def mergeWith(self, other: Operation.Operation) -> Union[bool, "LayFlatOperation"]:
        """Merge this lay flat operation with another lay flat operation.

        If multiple lay flat operations are executed in sequence, the user needs
        to press undo only once to undo them all.

        You should ONLY merge a lay flat operation with an older operation. It
        is NOT symmetric.

        :param other: The lay flat operation to merge this operation with. The
        specified operation must be an older operation than this operation.
        :return: True if the merge was successful, or False otherwise.
        """

        if type(other) is not LayFlatOperation: #Must be a LayFlatOperation.
            return False

        if other._node != self._node: #Must be on the same node.
            return False

        if other._new_transformation is None or self._new_transformation is None:
            return False

        op = LayFlatOperation(self._node)
        op._old_transformation = other._old_transformation
        op._new_transformation = self._new_transformation
        return op

    def __repr__(self):
        """Makes a programmer-readable representation of this operation."""

        return "LayFlatOp.(node={0})".format(self._node)
