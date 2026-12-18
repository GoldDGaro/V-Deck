# Steam launch artwork

The ready-to-ship files are in `assets/launch`. Normal builds use those files directly.
The renderer draws the original shield, light trails, rings and wordmark. The end of each scene
uses an alpha mask to reveal the actual SDL dashboard, including its current language and VPN status.
There are no embedded profiles or screenshots.

To regenerate both archives from this directory, use Node.js with `@napi-rs/canvas` 0.1.100
and Python with NumPy 2.3.5. Run `python3 build.py`. The Python script runs the renderer,
synthesizes the stereo cues, then packages the frames and sound with fixed ZIP timestamps.
Neither authoring dependency is used by the client or installer.

Each ZIP contains individually addressable 960 × 600 WebP frames at 60 fps and a 48 kHz
stereo signed 16-bit little-endian `sound.pcm`. Prism has 120 frames and Eclipse has 132.
The client decodes one frame at a time and skips late frames. To change duration, update
the frame counts in the renderer, packer, `library_launch.py` and the audio length check.
