# Copyright (c) 2026 UltiMaker
# Uranium is released under the terms of the LGPLv3 or higher.

import numpy
from enum import Enum

from PyQt6 import sip
from PyQt6.QtOpenGL import QOpenGLBuffer

from UM.View.GL.OpenGL import OpenGL


class BufferTexture:
    """A buffer texture: an array of texels stored in a GPU buffer, that the shaders read with `texelFetch()`.

    It allows to give big arrays of data to the shaders without using vertex attributes, for example for the shaders that
    generate their geometry from the vertex index (vertex pulling). It can be bound like any other texture
    (:py:meth:`UM.View.GL.ShaderProgram.ShaderProgram.setTexture`), and the matching uniform of the shader (a `samplerBuffer`,
    an `isamplerBuffer` or a `usamplerBuffer`) has to be set to the texture unit.

    Buffer textures are part of OpenGL 3.1 and later.
    """

    class Format(Enum):
        """The internal formats, as the name of their OpenGL constant, with the GLSL sampler to use."""
        R32F = "GL_R32F"  # samplerBuffer, float
        RGBA32F = "GL_RGBA32F"  # samplerBuffer, vec4
        RGB32F = "GL_RGB32F"  # samplerBuffer, vec3. OpenGL 4.0 and later
        RGBA16F = "GL_RGBA16F"  # samplerBuffer, vec4 of half floats
        R32UI = "GL_R32UI"  # usamplerBuffer, unsigned integer
        RGBA8UI = "GL_RGBA8UI"  # usamplerBuffer, uvec4 of 4 bytes

    @staticmethod
    def getMaxTexelCount() -> int:
        """The maximum number of texels of a buffer texture on this machine. An OpenGL context has to be current."""
        gl = OpenGL.getInstance().getBindingsObject()
        return int(gl.glGetIntegerv(gl.GL_MAX_TEXTURE_BUFFER_SIZE))

    def __init__(self, data: numpy.ndarray, internal_format: "BufferTexture.Format") -> None:
        """Create the buffer texture and upload the data. An OpenGL context has to be current.

        :param data: The texels, as a numpy array: the type has to match the internal format (for example float32 for the RGB32F
                     format, float16 for RGBA16F, uint8 for RGBA8UI, uint32 for R32UI), and the number of values per texel as well.
        :param internal_format: One of the :py:class:`BufferTexture.Format`.
        """
        self._gl = OpenGL.getInstance().getBindingsObject()
        self._buffer = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        self._buffer.create()
        self._buffer.bind()
        data = numpy.ascontiguousarray(data)
        self._buffer.allocate(sip.voidptr(data), data.nbytes)  # Uploaded directly from the memory of the array, without a copy
        self._buffer.release()
        self._texture_id = int(self._gl.glGenTextures(1))
        self._gl.glBindTexture(self._gl.GL_TEXTURE_BUFFER, self._texture_id)
        self._gl.glTexBuffer(self._gl.GL_TEXTURE_BUFFER, getattr(self._gl, internal_format.value), self._buffer.bufferId())
        self._gl.glBindTexture(self._gl.GL_TEXTURE_BUFFER, 0)
        self._size_in_bytes = data.nbytes

    def getSizeInBytes(self) -> int:
        return self._size_in_bytes

    def bind(self, texture_unit: int) -> None:
        """Bind the texture to a certain texture unit.

        :param texture_unit: The texture unit to bind to.
        """
        self._gl.glActiveTexture(self._gl.GL_TEXTURE0 + texture_unit)
        self._gl.glBindTexture(self._gl.GL_TEXTURE_BUFFER, self._texture_id)

    def release(self, texture_unit: int) -> None:
        """Release the texture from a certain texture unit.

        :param texture_unit: The texture unit to release from.
        """
        self._gl.glActiveTexture(self._gl.GL_TEXTURE0 + texture_unit)
        self._gl.glBindTexture(self._gl.GL_TEXTURE_BUFFER, 0)

    def destroy(self) -> None:
        """Free the GPU memory. An OpenGL context has to be current."""
        if self._texture_id:
            self._gl.glDeleteTextures(1, [self._texture_id])
            self._texture_id = 0
        self._buffer.destroy()
