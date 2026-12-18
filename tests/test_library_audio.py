"""Launch sound uses only its own SDL2 device and subsystem reference."""

from __future__ import annotations

import ctypes as c
import os
import sys
import unittest
from unittest.mock import ANY, Mock, call, patch

from vdeck.library_audio import play_sound

PCM = bytes(384_000)


class LaunchAudioTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sdl = Mock()
        self.sdl.SDL_InitSubSystem.return_value = 0
        self.sdl.SDL_OpenAudioDevice.return_value = 9
        self.sdl.SDL_QueueAudio.return_value = 0

    def test_queue_and_stop_once(self) -> None:
        for count in (384_000, 422_400):
            with self.subTest(count=count):
                self.sdl.reset_mock()
                data = bytes(count)
                stop = play_sound(self.sdl, data)
                self.sdl.SDL_InitSubSystem.assert_called_once_with(0x10)
                self.sdl.SDL_OpenAudioDevice.assert_called_once_with(None, 0, ANY, None, 0)
                spec = self.sdl.SDL_OpenAudioDevice.call_args.args[2]._obj
                self.assertEqual((spec.freq, spec.channels, spec.format), (48_000, 2, 0x8010))
                self.assertIsNone(spec.callback)
                self.sdl.SDL_QueueAudio.assert_called_once_with(9, data, count)
                self.sdl.SDL_PauseAudioDevice.assert_called_once_with(9, 0)
                self.sdl.SDL_CloseAudioDevice.assert_not_called()
                stop()
                stop()
                self.assertEqual(
                    self.sdl.method_calls[4:],
                    [call.SDL_ClearQueuedAudio(9), call.SDL_CloseAudioDevice(9), call.SDL_QuitSubSystem(0x10)],
                )

    def test_invalid_clip_or_missing_symbols_never_init_audio(self) -> None:
        for count in (0, 16, 383_999, 384_004, 422_401):
            play_sound(self.sdl, bytes(count))()
        del self.sdl.SDL_QueueAudio
        play_sound(self.sdl, PCM)()
        self.sdl.SDL_InitSubSystem.assert_not_called()

    def test_unavailable_audio(self) -> None:
        self.sdl.SDL_InitSubSystem.return_value = -1
        play_sound(self.sdl, PCM)()
        self.sdl.SDL_QuitSubSystem.assert_not_called()
        self.sdl.SDL_OpenAudioDevice.assert_not_called()
        self.sdl.SDL_InitSubSystem.return_value = 0
        self.sdl.SDL_OpenAudioDevice.return_value = 0
        play_sound(self.sdl, PCM)()
        self.sdl.SDL_QuitSubSystem.assert_called_once_with(0x10)
        self.sdl.SDL_CloseAudioDevice.assert_not_called()
        self.sdl.SDL_QueueAudio.assert_not_called()

    def test_queue_failure_releases_immediately(self) -> None:
        self.sdl.SDL_QueueAudio.return_value = -1
        stop = play_sound(self.sdl, PCM)
        self.sdl.SDL_QuitSubSystem.assert_called_once_with(0x10)
        self.sdl.SDL_PauseAudioDevice.assert_not_called()
        stop()
        self.sdl.SDL_CloseAudioDevice.assert_called_once_with(9)

    def test_native_errors_do_not_break_start_or_cleanup(self) -> None:
        self.sdl.SDL_PauseAudioDevice.side_effect = OSError
        self.sdl.SDL_ClearQueuedAudio.side_effect = OSError
        play_sound(self.sdl, PCM)()
        self.sdl.SDL_CloseAudioDevice.assert_called_once_with(9)
        self.sdl.SDL_QuitSubSystem.assert_called_once_with(0x10)

    @unittest.skipUnless(sys.platform == "linux", "SteamOS uses Linux SDL2")
    def test_sdl_dummy_audio(self) -> None:
        with patch.dict(os.environ, {"SDL_AUDIODRIVER": "dummy"}):
            try:
                sdl = c.CDLL("libSDL2-2.0.so.0")
            except OSError as exc:
                self.skipTest(str(exc))
            if sdl.SDL_WasInit(0x10):
                self.skipTest("Audio already initialized")
            sdl.SDL_GetCurrentAudioDriver.restype = c.c_char_p
            stop = play_sound(sdl, PCM)
            try:
                self.assertEqual(sdl.SDL_GetCurrentAudioDriver(), b"dummy")
            finally:
                stop()
            self.assertEqual(sdl.SDL_WasInit(0x10), 0)
