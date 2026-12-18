"""Optional SDL2 sound for the Steam Library launch animation."""

from __future__ import annotations

import ctypes as c
from collections.abc import Callable
from contextlib import ExitStack, suppress

from .library_view import bind

_INIT_AUDIO = 0x10
_S16LSB = 0x8010
_FREQUENCY = 48_000
_CHANNELS = 2
_BYTES_PER_SECOND = _FREQUENCY * _CHANNELS * 2
_AUDIO_ERRORS = (AttributeError, OSError, RuntimeError, TypeError, c.ArgumentError)


class _AudioSpec(c.Structure):
    # SDL_AudioSpec. The zero-initialized NULL callback selects queued audio.
    _fields_ = [
        ("freq", c.c_int),
        ("format", c.c_uint16),
        ("channels", c.c_uint8),
        ("silence", c.c_uint8),
        ("samples", c.c_uint16),
        ("padding", c.c_uint16),
        ("size", c.c_uint32),
        ("callback", c.c_void_p),
        ("userdata", c.c_void_p),
    ]


def play_sound(sdl: c.CDLL, pcm: bytes) -> Callable[[], None]:
    """Queue a 2.0 or 2.2 second stereo S16LE clip. Stop before SDL_Quit, even on skip."""
    resources = ExitStack()

    def stop() -> None:
        with suppress(*_AUDIO_ERRORS):
            resources.close()

    if not isinstance(pcm, bytes) or len(pcm) not in (2 * _BYTES_PER_SECOND, 22 * _BYTES_PER_SECOND // 10):
        return stop

    try:
        i, u, p = c.c_int, c.c_uint32, c.c_void_p
        bind(sdl, "SDL_InitSubSystem", i, u)
        bind(sdl, "SDL_QuitSubSystem", None, u)
        bind(sdl, "SDL_OpenAudioDevice", u, c.c_char_p, i, c.POINTER(_AudioSpec), c.POINTER(_AudioSpec), i)
        bind(sdl, "SDL_CloseAudioDevice", None, u)
        bind(sdl, "SDL_QueueAudio", i, u, p, u)
        bind(sdl, "SDL_ClearQueuedAudio", None, u)
        bind(sdl, "SDL_PauseAudioDevice", None, u, i)

        if sdl.SDL_InitSubSystem(_INIT_AUDIO) != 0:
            return stop
        resources.callback(sdl.SDL_QuitSubSystem, _INIT_AUDIO)
        spec = _AudioSpec(freq=_FREQUENCY, format=_S16LSB, channels=_CHANNELS, samples=512)
        device = sdl.SDL_OpenAudioDevice(None, 0, c.byref(spec), None, 0)
        if device:
            resources.callback(sdl.SDL_CloseAudioDevice, device)
            resources.callback(sdl.SDL_ClearQueuedAudio, device)
            # SDL copies the bytes before returning. No Python buffer or callback stays live.
            if sdl.SDL_QueueAudio(device, pcm, len(pcm)) == 0:
                sdl.SDL_PauseAudioDevice(device, 0)
                return stop
    except _AUDIO_ERRORS:
        pass
    stop()
    return stop
