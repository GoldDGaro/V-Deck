"""V-Deck · generative motion studies. No samples."""

import numpy as np

TAU = 2 * np.pi
SR = 48000


def freq(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def curve(x):
    y = np.clip(x, 0, 1)
    return y * y * (3.0 - 2.0 * y)


def band(rng, n, hz, width):
    ff = np.fft.rfftfreq(n, 1 / SR)
    spectrum = np.fft.rfft(rng.normal(0, 1, n))
    filt = np.exp(-0.5 * (np.log2((ff + 0.001) / hz) / width) ** 2)
    y = np.fft.irfft(spectrum * filt, n=n)
    return y / np.std(y)


def design(name, hit, end):
    eclipse = name == "eclipse"
    N = round(end * SR)
    t = np.arange(N) / SR
    rng = np.random.default_rng(310 + int(eclipse))
    bus = np.zeros((N, 2))

    def layer(x, pan=0):
        a = np.pi / 4 * (1 + pan)
        bus[:, 0] += x * np.cos(a)
        bus[:, 1] += x * np.sin(a)

    def env(at, att, rel):
        u = np.maximum(0, t - at)
        return curve(u / att) * np.exp(-np.maximum(u - att, 0) / rel)

    # Air bends around the mark, narrow bands converge into a single overtone.
    p = curve(t / hit)
    a = curve((t + 0.02) / (hit + 0.04)) * (1 - curve((t - hit + 0.04) / 0.17))
    for side in (-1, 1):
        pan = 0.84 * side * np.cos(p * 2 * np.pi - 0.5) * (1 - 0.75 * p) if eclipse else side * 0.84 * (1 - p)
        w = curve((t - 0.06 + 0.03 * side) / (hit - 0.1))
        ph = TAU * freq(69) * np.cumsum(1 + side * 0.016 * (1 - w) ** 2) / SR
        layer(0.071 * a**2 * np.sin(ph + side * 0.3), pan)
        layer(0.042 * a * np.sin(ph / 2 + side * 0.25), pan * 0.7)
        # Breath, high filaments & silk.
        rise = curve((t - 0.035) / (0.64 * hit)) * (1 - curve((t - 0.84 * hit) / 0.26))
        layer(0.013 * rise * band(rng, N, 460, 0.72) * (1 - w * 0.7), pan)
        layer(0.010 * rise * band(rng, N, 1280, 0.54) * (0.4 + w), pan)
        layer(0.004 * rise**2 * band(rng, N, 4480, 0.48), pan)
        for note in [50, 57, 64, 66]:
            phase = TAU * freq(note) * (t + side * 0.0014 * np.sin(t * 3)) / (1 + side * 0.00035)
            layer(0.028 * rise * np.sin(phase), pan * 0.67)
    if eclipse:
        # A slow-moving sidereal overtone orbit, harmonic handoff from the
        # leading edge to the resolving chord.
        for side in [-1, 1]:
            theta = p * TAU * 1.2 + side * 0.15
            pan = 0.78 * side * np.sin(theta - 1.0)
            pos = 1.0 + side * 0.37 * np.cos(theta - 1.0)
            bloom = curve((t - 0.032) / 0.33) * (1 - curve((t - 0.58) / 0.5))
            h = TAU * freq(74 if side < 0 else 69) * (t + side * 0.0007 * np.sin(theta))
            layer(0.077 * bloom * pos * (np.sin(h) + 0.14 * np.sin(h * 2)), pan)
            layer(0.009 * bloom * pos * band(rng, N, 2770, 0.67), pan)
    # Bed of rising light and reversed glints.
    for i, note in enumerate([50, 57, 62, 64, 69, 76]):
        ct = hit - 0.04 * i
        v = curve((t - 0.02) / max(0.05, ct)) ** 3 * (1 - curve((t - ct) / 0.175))
        layer(0.044 * v * np.sin(TAU * freq(note) * t), 0.4 * np.cos(i * 2))
    for i in [0, 1]:
        r = hit - 0.054 * i
        u = r - t
        vv = np.exp(-np.maximum(0, u) / 0.284) * (1 - curve((t - r + 0.012) / 0.17))
        vv *= curve(t / 0.12)
        layer(
            0.055 * vv * np.cos(TAU * freq(81 if i else 66) * (u + 0.0029 * (1 - np.cos(u * 7)))),
            (0.62 if i else -0.45) * (1 - p),
        )
    # Warm rounded body. Slow bass imparts physical depth at the resolve.
    u = np.maximum(0, t - hit + 0.017)
    for f, amp, fall, bend in [
        (freq(38), 0.325 if eclipse else 0.28, 0.28, 0.014),
        (freq(50), 0.165, 0.39, 0.004),
        (freq(57), 0.078, 0.48, 0.0015),
    ]:
        x = TAU * f * (u + bend * (1 - np.exp(-u / 0.05)))
        layer(amp * env(hit - 0.017, 0.025, fall) * np.sin(x))
    # Beaten pad. Soft harmonic components persist into the interface reveal.
    for note, amp, pan in [
        (50, 0.065, 0.0),
        (57, 0.063, 0.18),
        (66, 0.071, -0.17),
        (69, 0.052, 0.15),
        (76, 0.038, 0.05),
        (81, 0.018, 0.28),
    ]:
        for side in [-1, 1]:
            f = freq(note)
            v = env(hit - 0.024, 0.110, 0.50)
            x = TAU * f * (u * (1 + side * 0.0012) + side * 0.00034 * np.sin(3.4 * u))
            layer(amp * v * (np.sin(x) + 0.14 * np.sin(2 * x) + 0.044 * np.sin(3 * x)), pan + side * 0.29)

    # Two tuned glass drops, the second shifted to the upper right.
    def bell(at, m, amp, pan, soft=1.0):
        u = np.maximum(0, t - at + 0.012)
        f = freq(m)
        overtones = [
            (1, 0.77, 0.46, 0.016, 0.0),
            (1.002, 0.23, 0.43, 0.022, 0.19),
            (2.004, 0.164, 0.235, 0.012, -0.18),
            (2.72, 0.055, 0.108, 0.009, 0.24),
            (3.013, 0.08, 0.19, 0.011, 0.409),
            (4.29, 0.046, 0.08, 0.014, 0.30),
            (5.42, 0.026, 0.079, 0.014, 0.284),
        ]
        for i, (mult, gain, dec, att, phase) in enumerate(overtones):
            x = TAU * f * mult * (u + 0.000145 * (1 - np.exp(-u / 0.012))) + phase
            v = env(at - 0.012, att * soft, dec)
            layer(amp * v * gain * np.sin(x), pan + 0.03 * (i % 3 - 1))
        layer(0.031 * amp * band(rng, N, 1900, 0.65) * env(at - 0.008, 0.011, 0.059), pan)

    bell(hit, 69, 0.255 if eclipse else 0.30, -0.14)
    bell(hit + 0.016, 62, 0.151 if eclipse else 0.111, 0.13, 2.1)
    bell(hit + 0.047, 78, 0.049, 0.27, 2.3)
    at = 1.414 if eclipse else 1.18
    bell(at, 76, 0.145 if eclipse else 0.187, 0.235)
    bell(at + 0.036, 81, 0.076, -0.21, 1.4)
    if eclipse:
        bell(hit + 0.059, 57, 0.10, 0.03, 3.0)
        bell(1.71, 69, 0.084, -0.12, 3.0)
    # Soft veil across the top / widening sides at reveal.
    drift = 1.68 if eclipse else 1.55
    k = curve((t - drift) / (0.46 if eclipse else 0.392))
    for side in [-1, 1]:
        tap = env(drift - 0.014, 0.15, 0.14) * (0.98 if eclipse else 0.73)
        pan = k * 0.91 * side if eclipse else 0.2 * side - 0.58 * k
        layer(0.011 * tap * band(rng, N, 1080, 0.68), pan)
        layer(0.005 * tap * band(rng, N, 3850, 0.47), pan)
        layer(0.024 * tap * np.sin(TAU * freq(81 if side < 0 else 88) * t), pan)
    # Early reflections and decaying diffuse chambers, independently seeded.
    M = round(SR * 0.98)
    r = np.arange(M) / SR
    mid = np.mean(bus, axis=1)
    for ch in range(2):
        room = band(rng, M, 1020, 1.24) * np.exp(-r / 0.221) + 0.36 * band(rng, M, 3900, 0.8) * np.exp(-r / 0.112)
        room *= curve((r - 0.018) / 0.052)
        room *= 0.135 / np.linalg.norm(room)
        for j, d in enumerate([0.017, 0.029, 0.042, 0.069, 0.113, 0.176, 0.266]):
            room[int((d * (1.091 if ch else 1.0)) * SR)] += (0.115 - 0.011 * j) * (-1 if j % 3 == 1 else 1)
        # IR highpass keeps the chord focused on tiny loudspeakers.
        freqs = np.fft.rfftfreq(M, 1 / SR)
        ir = np.fft.rfft(room)
        ir *= curve((freqs - 55) / 185) * curve((11000 - freqs) / 4900)
        room = np.fft.irfft(ir, n=M)
        k = 2 ** int(np.ceil(np.log2(N + M)))
        wet = np.fft.irfft(np.fft.rfft(mid, n=k) * np.fft.rfft(room, n=k), n=k)[:N]
        bus[:, ch] += wet
    bus *= curve(t / 0.026)[:, None] * curve((end - t) / 0.405)[:, None]
    bus *= 0.49 / np.max(np.abs(bus))
    q = np.rint(bus * 32767 + rng.uniform(-0.5, 0.5, bus.shape) + rng.uniform(-0.5, 0.5, bus.shape)).astype("<i2")
    q[:5] = 0
    q[-5:] = 0
    return q.tobytes()
