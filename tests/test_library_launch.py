"""Steam launch timing, input isolation and decoding against the packaged clips."""

from __future__ import annotations

import ctypes as c
import os
import struct
import sys
import tempfile
import unittest
import zipfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock, patch

from vdeck import library_launch as intro
from vdeck.library import BUTTON, CLICK, KEY, QUIT, WINDOW, Window, show_launch
from vdeck.library_model import Library, Request
from vdeck.library_preferences import LaunchPreferences


def ready() -> Library:
    app = Library()
    app.launch = LaunchPreferences()
    app.apply(
        Request("get_snapshot"),
        {
            "success": True,
            "runtime": {"state": "DISCONNECTED"},
            "settings": {},
            "connections": [{"id": "one", "display_name": "Test", "protocol": "wireguard"}],
            "resolved_language": "en",
        },
    )
    return app


class LaunchTests(unittest.TestCase):
    def test_off_does_not_attempt_media_or_sound(self) -> None:
        app = ready()
        app.launch = LaunchPreferences("off", True)
        ui = Mock()
        with patch.object(intro, "open_launch") as start:
            show_launch(ui, app, Mock())
            start.assert_not_called()
        self.assertFalse(ui.mock_calls)

    def test_late_frames_and_resume(self) -> None:
        with patch.object(intro, "clock") as now, patch.object(intro.Launch, "_load") as load:
            clip = intro.Launch.__new__(intro.Launch)
            clip.count, clip.start, clip.index = 120, 50, 0
            now.return_value = 50.5
            self.assertTrue(clip.advance())
            self.assertTrue(clip.advance())
            load.assert_called_once_with(30)
            self.assertIn(clip.delay_ms(), (16, 17))
            now.return_value = 52
            self.assertFalse(clip.advance())
            now.return_value = 1500
            self.assertFalse(clip.advance())
            load.assert_called_once_with(30)

    def test_invalid_or_missing_assets_are_optional(self) -> None:
        with tempfile.TemporaryDirectory() as directory, patch.object(intro, "ASSETS", Path(directory)):
            for content in (None, b"not a zip"):
                if content:
                    (Path(directory) / "prism.zip").write_bytes(content)
                with ExitStack() as stack:
                    self.assertIsNone(intro.open_launch(stack, Mock(), 1, LaunchPreferences()))
            with patch.object(intro, "_decoder", side_effect=OSError), ExitStack() as stack:
                with zipfile.ZipFile(Path(directory) / "prism.zip", "w"):
                    pass
                self.assertIsNone(intro.open_launch(stack, Mock(), 1, LaunchPreferences()))

    def test_skip_does_not_activate_a_profile_and_quit_still_closes(self) -> None:
        def event(target: c.Array[c.c_char], delay: int) -> int:
            struct.pack_into("=I", target, 0, kind)
            target[12] = button
            return 1

        for kind, button in [(BUTTON, 0), (CLICK, 1), (KEY, 0), (WINDOW, 13), (QUIT, 0)]:
            with self.subTest(kind=kind, button=button):
                ui = Mock(visible=True)
                ui.handle.side_effect = Window.handle.__get__(ui)
                ui.sdl.SDL_WaitEventTimeout.side_effect = event
                ui.sdl.SDL_PollEvent.return_value = 0
                app = ready()
                core = Mock()
                clip = Mock(index=0, texture=11)
                clip.advance.side_effect = [True, False]
                clip.delay_ms.return_value = 16
                with patch.object(intro, "open_launch", return_value=clip):
                    show_launch(ui, app, core)
                self.assertEqual(clip.advance.call_count, 1)
                self.assertEqual(app.closing, kind == QUIT)
                self.assertEqual(ui.visible, kind != WINDOW)
                self.assertIsNone(app.busy)
                self.assertEqual(app.page, "home")
                core.tick.assert_called_with(app, True)
                ui.present.assert_called_once_with(11)

    def test_both_clips_have_a_complete_frame_sequence_and_faded_audio(self) -> None:
        for name, count in intro.FRAMES.items():
            with self.subTest(clip=name), zipfile.ZipFile(intro.ASSETS / f"{name}.zip") as archive:
                self.assertEqual(archive.namelist(), [f"{i}.webp" for i in range(count)] + ["sound.pcm"])
                audio = archive.read("sound.pcm")
                self.assertEqual(len(audio), count * 3200)
                self.assertEqual(audio[-16:], bytes(16))
                self.assertTrue(any(audio))
                self.assertIsNone(archive.testzip())

    @unittest.skipUnless(sys.platform == "linux", "Run native graphics in the Linux lab")
    def test_native_playback_and_cleanup(self) -> None:
        with (
            patch.dict(
                os.environ, {"SDL_VIDEODRIVER": "dummy", "SDL_RENDER_DRIVER": "software", "SDL_AUDIODRIVER": "dummy"}
            ),
            ExitStack() as window,
        ):
            try:
                ui = Window(window)
                intro._decoder()
            except OSError as exc:
                self.skipTest(str(exc))
            app = ready()
            ui.upload(app)
            for name, frames in intro.FRAMES.items():
                with self.subTest(clip=name), ExitStack() as stack, patch.object(intro, "play_sound") as play:
                    clip = intro.open_launch(stack, ui.sdl, ui.renderer, LaunchPreferences(name, False))
                    self.assertIsNotNone(clip)
                    assert clip
                    for frame in range(frames):
                        clip._load(frame)
                        if frame in (0, frames // 2, frames - 1):
                            self.assertTrue(ui.present(clip.texture))
                        if frame == frames // 2:
                            self.assertEqual(clip.pixels[3], b"\xff")
                    self.assertLess(clip.pixels[3][0], 10)
                    play.assert_not_called()
                    clip.frames.close()
                    clip.start -= 0.5
                    self.assertFalse(clip.advance())
                self.assertIsNone(clip.frames.fp)
            with ExitStack() as stack:
                self.assertIsNotNone(intro.open_launch(stack, ui.sdl, ui.renderer, LaunchPreferences()))
                self.assertNotEqual(ui.sdl.SDL_WasInit(0x10), 0)
            self.assertEqual(ui.sdl.SDL_WasInit(0x10), 0)
            ui.render(app)
