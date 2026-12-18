// Offline renderer. SteamOS reads the finished, independently seekable frames.
const { createCanvas, Path2D } = require("@napi-rs/canvas");
const { writeFileSync } = require("node:fs");
const { join } = require("node:path");
function vDeckFrame(g, mode, t, light = 1) {
  const { PI, cos, sin, pow, exp, abs, max, min } = Math,
    TAU = 2 * PI,
    W = 1280,
    H = 800;
  const sat = (x) => max(0, min(1, x)),
    f = (x, a, b) => sat((x - a) / (b - a)),
    sm = (x) => x * x * (3 - 2 * x);
  const u = (a, b) => f(t, a, b),
    e = (a, b) => sm(u(a, b)),
    q = (a, b) => 1 - (1 - u(a, b)) ** 3;
  const bell = (a, w) => exp(-(((t - a) / w) ** 2)),
    mix = (a, b, x) => a + (b - a) * x,
    sq = (x) => x * x;
  const air = "#ddfbff",
    teal = "#51fbd5",
    blue = "#36bfff",
    ice = "#a6eeff";
  const black = "#020610",
    paper = "#eefaff",
    base = "#0d1b2b";
  function layer(a, draw, op) {
    if (a < 0.0001) return;
    g.save();
    g.globalAlpha *= sat(a);
    if (op) g.globalCompositeOperation = op;
    draw();
    g.restore();
  }
  function stops(gr, cs) {
    for (let j = 0; j < cs.length; j++) {
      const d = cs[j];
      if (typeof d === "string") gr.addColorStop(j / (cs.length - 1), d);
      else gr.addColorStop(d[0], d[1]);
    }
    return gr;
  }
  function grad(x0, y0, x1, y1, ...cs) {
    return stops(g.createLinearGradient(x0, y0, x1, y1), cs);
  }
  function disc(x, y, r, color) {
    if (r <= 0) return;
    g.fillStyle = color;
    g.beginPath();
    g.arc(x, y, r, 0, TAU);
    g.fill();
  }
  function ink(p, w, col, a = 1) {
    if (a <= 0) return;
    let prev = g.globalAlpha;
    g.globalAlpha *= sat(a);
    g.lineWidth = w;
    g.strokeStyle = col;
    g.stroke(p);
    g.globalAlpha = prev;
  }
  function fill(p, col) {
    g.fillStyle = col;
    g.fill(p);
  }
  function flood(col) {
    g.fillStyle = col;
    g.fillRect(0, 0, W, H);
  }
  function fog(x, y, rx, ry, c, a, angle = 0) {
    if (a * light < 0.0001 || rx <= 0 || ry <= 0) return;
    g.save();
    g.translate(x, y);
    if (angle) g.rotate(angle);
    g.scale(rx, ry);
    g.globalAlpha *= sat(a * light);
    const r = g.createRadialGradient(0, 0, 0, 0, 0, 1);
    stops(r, [
      [0, c],
      [0.185, c + "b0"],
      [0.46, c + "49"],
      [0.75, c + "0d"],
      [1, c + "00"],
    ]);
    g.fillStyle = r;
    g.fillRect(-1, -1, 2, 2);
    g.restore();
  }
  function glint(x, y, k, col = ice, angle = 0) {
    if (k < 0.002) return;
    layer(
      min(1, k),
      () => {
        fog(x, y, 108 * k, 90 * k, col, 0.45);
        fog(x, y, 225 * k, 6 * k, col, 0.58, angle);
        fog(x, y, 39 * k, 38 * k, col, 0.74);
        fog(x, y, 7 * k, 50 * k, col, 0.38, angle);
        fog(x, y, 15 * k, 15 * k, air, 0.99);
        fog(x, y, 61 * k, 1.9 * k, air, 0.9, angle);
        disc(x, y, 2.2 * k, paper);
      },
      "lighter",
    );
  }
  function points(n, fn, closed = false) {
    const p = new Path2D();
    for (let j = 0; j <= n; j++) {
      const [x, y] = fn(j / n);
      j ? p.lineTo(x, y) : p.moveTo(x, y);
    }
    if (closed) p.closePath();
    return p;
  }
  let seed = 2624;
  function rand() {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  }
  function motes(strength, zoom) {
    layer(
      strength,
      () => {
        for (let k = 0; k < 158; k++) {
          const theta = rand() * TAU,
            depth = rand(),
            r = (rand() ** 0.64 * 765 + 125) * (1 + zoom * depth),
            rad = 0.15 + depth ** 3 * 1.55;
          const y = (mode ? 400 : 347) + sin(theta) * r * 0.69 - 36 * t * depth,
            x = 640 + cos(theta) * r + sin(t * 3 + theta * 4) * 11,
            bright =
              (0.24 + 0.7 * rand()) * (0.56 + 0.44 * sin(11 * t + theta * 18));
          g.globalAlpha =
            sat(bright * strength) * (mode ? 1 : 1 - e(0.55, 0.77));
          const col = k % 3 ? ice : teal;
          if (rad > 1.27) fog(x, y, 9 * rad, 9 * rad, col, 0.45);
          if (k % 11 === 0) fog(x, y, 3 * rad, 3 * rad, col, 0.69);
          else disc(x, y, rad, col);
        }
      },
      "lighter",
    );
  }
  function word(y, start, end) {
    const alpha = e(start, start + 0.112) * (1 - e(end, end + 0.079));
    layer(alpha, () => {
      const spacing =
        7 * (1 - q(start, start + 0.2)) + 2.8 * e(end, end + 0.079);
      const forms = [
        "M1 1 L16 31 L31 1",
        "M1 17 H16",
        "M1 1 H13 C35 1 35 31 13 31 H1 Z",
        "M26 1 H1 V31 H26 M1 16 H22",
        "M28 6 C19 -4 1 0 1 16 C1 32 19 36 28 26",
        "M1 1 V31 M27 1 L1 20 M12 12 L28 31",
      ];
      const shine = u(start + 0.033, start + 0.311) * 414 - 192;
      const metal = grad(
        -137,
        0,
        137,
        0,
        "#e9faff",
        "#9fbfd5",
        "#e5f8ff",
        "#b1cfe1",
        "#e2f6ff",
      );
      for (let j = 0; j < 6; j++) {
        const h = q(start + j * 0.008, start + 0.09 + j * 0.008),
          x = [-132, -89, -58, -11, 34, 80][j] + (j - 2.5) * spacing;
        layer(h, () => {
          g.translate(640 + (x + 11), y + 13 * (1 - h));
          g.lineJoin = "round";
          g.lineCap = "square";
          const p = new Path2D(forms[j]);
          ink(p, 3.7, metal);
          ink(
            p,
            3.75,
            grad(
              shine - x - 52,
              0,
              shine - x + 52,
              0,
              "#ffffff00",
              "#ffffffee",
              "#ffffff00",
            ),
          );
        });
      }
    });
  }
  const hull = new Path2D(
    "M-41 -28 L0 -45 L41 -28 V-6 C41 19 21 35 0 46 C-21 35 -41 19 -41 -6 Z",
  );
  const chevron = new Path2D("M-21 -16 L0 17 L21 -16");

  function prismBody(
    cx,
    cy,
    scale,
    az,
    el,
    roll,
    zap,
    drawV,
    shine,
    power,
    reveal,
    silver,
  ) {
    const co = cos(roll),
      si = sin(roll),
      ax = cos(az),
      ay = sin(el) * sin(az),
      by = cos(el),
      zx = sin(az),
      zy = -sin(el) * cos(az);
    const pt = (x, y, z = 0) => [
      cx + scale * ((ax * x + zx * z) * co - (ay * x + by * y + zy * z) * si),
      cy + scale * ((ax * x + zx * z) * si + (ay * x + by * y + zy * z) * co),
    ];
    const a = pt(1, 0),
      b = pt(0, 1);
    const at = (z, fn) => {
      const p = pt(0, 0, z);
      g.save();
      g.transform(a[0] - cx, a[1] - cy, b[0] - cx, b[1] - cy, ...p);
      fn();
      g.restore();
    };
    const k = 10 * sin(t * 6 + az * 2) + 8 * az,
      dx = shine * 212 - 108;
    const l = silver ? "#78bcff" : "#25bcff",
      r = silver ? "#99eeff" : "#3bf5c3";
    const sweep = (x, w, c1, c2) =>
      grad(x - w, -w * 0.37, x + w, w * 0.37, c1, c2, c1);
    g.lineCap = "round";
    g.lineJoin = "round";

    layer(reveal, () => {
      at(-9, () => {
        fill(hull, black);
        ink(hull, 7, "#01050d");
        ink(
          hull,
          6.4,
          grad(
            -32,
            -40,
            34,
            41,
            "#81cffe",
            "#142338",
            "#255475",
            "#60cde5",
            "#091122",
          ),
        );
      });
      const levels = Math.ceil(6 + 13 * abs(sin(az)));
      for (let m = 0; m <= levels; m++) {
        const d = m / levels;
        at(-8.35 + 8.35 * d, () => {
          const edge = grad(
            -10,
            -42 + k,
            22,
            41 + k,
            "#020d1d",
            "#40739a",
            "#b3f6ff",
            "#12618c",
            "#092845",
            "#18546c",
            "#072030",
            "#7ed2dc",
            "#13263b",
            "#030e20",
          );
          ink(hull, 6.25, edge);
          ink(hull, 6.3, "#020718", 0.36 + 0.25 * cos(d * 2 * PI));
          if (m === levels || m === 0)
            ink(
              hull,
              6.45,
              grad(
                -26,
                -41,
                35,
                25,
                "#dbfaff",
                "#13496d",
                "#203254",
                "#1b706b",
                "#8dd1d8",
              ),
              0.68,
            );
        });
      }
      at(0, () => {
        fill(hull, "#050d1c");
        ink(
          hull,
          6.7,
          grad(
            -37,
            -32,
            28,
            38,
            "#b7f3ff",
            "#335674",
            "#aef6ff",
            "#0b374d",
            "#dafeff",
            "#2a6071",
          ),
        );
        ink(
          hull,
          6.1,
          grad(
            -24,
            -32,
            27,
            32,
            "#426388",
            "#041222",
            "#165074",
            "#4c979d",
            "#0b1e30",
          ),
        );
        ink(
          hull,
          5.85,
          grad(
            -40,
            -16 + k,
            37,
            25 + k,
            "#081930",
            "#182b3d",
            "#0a1524",
            "#041a2b",
            "#386076",
            "#020b17",
          ),
        );
        ink(hull, 5.75, grad(-36, -24, 31, 21, l, "#85efff", r), 0.22 * power);
        for (const s of [-1, 1]) {
          const h = new Path2D();
          h.moveTo(0, -45);
          h.lineTo(s * 41, -28);
          h.lineTo(s * 41, -6);
          h.bezierCurveTo(s * 41, 19, s * 21, 35, 0, 46);
          const lead = sat(zap * 1.13 - (s < 0 ? 0 : 0.105));
          if (lead > 0.001) {
            g.setLineDash([lead * 134, 180]);
            const tint = s < 0 ? l : r;
            ink(
              h,
              5.15,
              grad(-4, -42, k, 46, ice, tint, "#073754", tint, ice),
              0.91 * power,
            );
            ink(
              h,
              4.2,
              grad(
                k - 8,
                -46,
                k + 10,
                48,
                "#c5faff",
                tint,
                tint,
                "#0e647e",
                tint,
                "#acffff",
              ),
              0.74 * power,
            );
            ink(
              h,
              2.35,
              grad(
                k - 18,
                -45,
                k + 2,
                40,
                "#ffffff",
                ice,
                tint,
                "#beffff",
                tint,
              ),
              0.91 * power,
            );
            ink(
              h,
              1.05,
              grad(k, -45, k + 12, 33, "#ffffff", tint, "#ffffff", tint),
              0.96 * power,
            );
            ink(h, 5.85, sweep(dx, 13, "#ffffff00", "#ffffff"), power);
            g.setLineDash([]);
          }
        }
        if (zap > 0.84) {
          const polish = grad(
            -36,
            -35,
            38,
            39,
            l,
            silver ? "#d3fbff" : "#9dffff",
            r,
          );
          ink(hull, 4.27, polish, 0.54 * power * sm(f(zap, 0.84, 1)));
          ink(
            hull,
            2.28,
            grad(-18, -41, 26, 35, air, l, ice, r, air),
            power * sm(f(zap, 0.84, 1)),
          );
          ink(
            hull,
            5.45,
            sweep(dx, 13, "#ffffff00", "#ffffff"),
            power * sm(f(zap, 0.84, 1)),
          );
        }
        g.save();
        g.scale(0.922, 0.922);
        fill(
          hull,
          grad(
            -36,
            -47,
            24,
            51,
            "#285875",
            "#0a2740",
            "#031125",
            "#051628",
            "#0c2a38",
          ),
        );
        ink(
          hull,
          1.45,
          grad(
            -9,
            -48,
            12,
            45,
            "#050b1a",
            "#6cbedc",
            "#002539",
            "#061d2c",
            "#9af1eb",
          ),
        );
        g.clip(hull);
        fog(-32, -11, 57, 78, l, 0.21 * power);
        fog(19, 42, 69, 45, r, 0.17 * power);
        const gradPos = 58 * az + dx * 0.27;
        floodLocal(
          grad(
            gradPos - 62,
            -39,
            gradPos + 63,
            46,
            [0, "#699de05c"],
            [0.18, "#90cbff2c"],
            [0.46, "#a8e7ff00"],
            [0.475, "#01071435"],
            [0.61, "#02091910"],
            [0.98, "#41f1fe10"],
          ),
        );
        function floodLocal(c) {
          g.fillStyle = c;
          g.fillRect(-59, -55, 118, 110);
        }
        floodLocal(sweep(dx, 35, "#cbf6ff00", "#bfeaff35"));
        floodLocal(sweep(dx - 24, 3, "#cbf6ff00", "#bfeaff0f"));
        g.save();
        g.scale(0.961, 0.96);
        ink(
          hull,
          0.32,
          grad(-32, -40, 42, 40, "#d2f4ff", "#0078cf", "#56f5f7"),
          0.42,
        );
        g.restore();
        g.restore();
      });
      at(1, () => {
        g.translate(0.6, 2.6);
        ink(chevron, 13, "#01060f", 0.63);
        ink(chevron, 11, "#010612", 0.9);
      });
      for (const depth of [1.5, 2.9, 4.3, 5.4]) {
        at(depth, () =>
          ink(
            chevron,
            11,
            grad(
              -20,
              -19,
              18,
              10,
              "#a3f7ff",
              "#347896",
              "#0b3553",
              "#06293a",
              "#378d91",
            ),
          ),
        );
      }
      at(5.72, () => {
        const metal = grad(
          -22,
          -17 + k * 0.3,
          18,
          6,
          "#98eaff",
          "#54778c",
          "#366078",
          "#6c9daf",
          "#27566b",
          "#a9e8f8",
        );
        ink(chevron, 11.22, metal);
        ink(chevron, 10.25, "#071e2f");
        ink(
          chevron,
          9.22,
          grad(
            -14,
            -21,
            10,
            21,
            "#204766",
            "#285777",
            "#0b2a49",
            "#28a7a8",
            "#0b455b",
          ),
        );
        if (drawV > 0.001) {
          for (const s of [-1, 1]) {
            const p = new Path2D();
            p.moveTo(21 * s, -16);
            p.lineTo(21 * s * (1 - drawV), -16 + 33 * drawV);
            const body = grad(-23, -17, 22, 8, l, "#44ddff", r);
            ink(p, 10.52, body, 0.84 * power);
            ink(
              p,
              9.33,
              grad(-22, -18, 19, 8, "#76dfff", l, "#56faee", r, "#a7ffea"),
              power,
            );
            ink(
              p,
              8.3,
              grad(-23, -17, 21, 5, "#dafbff", l, "#74ffe9", r, "#b9fff2"),
              0.75 * power,
            );
            g.save();
            g.translate(0, -0.68);
            ink(p, 7, body, power);
            g.restore();
            ink(p, 10.48, sweep(dx, 19, "#edffff00", "#ffffff"), power);
          }
        }
        if (drawV > 0.88) {
          layer(sm(f(drawV, 0.88, 1)) * power, () => {
            ink(
              chevron,
              8.73,
              grad(-21, -16, 24, 8, "#54cbff", l, "#36e0e7", r, "#a7ffdc"),
            );
            ink(
              chevron,
              8.42,
              grad(
                -12,
                -18,
                1,
                22,
                "#eafeff75",
                "#a5ffff06",
                "#062a5d29",
                "#c3ffed60",
              ),
            );
            ink(chevron, 10.4, sweep(dx, 19, "#edffff00", "#ffffff"));
          });
        }
        for (const side of [-1, 1]) {
          const x = side * 21,
            y = -16;
          const col = side < 0 ? l : r;
          disc(
            x,
            y,
            7.42,
            grad(
              x - 4,
              y - 6,
              x + 6,
              y + 6,
              "#e3ffff",
              "#13406e",
              "#195c76",
              "#ddffff",
            ),
          );
          disc(x, y, 6.85, "#092038");
          layer(0.33 + 0.67 * power, () => {
            const sphere = g.createRadialGradient(x - 2, y - 2, 0, x, y, 6.44);
            disc(
              x,
              y,
              6.46,
              stops(sphere, [
                "#ffffff",
                "#f4feff",
                "#e1faff",
                "#a7e7f7",
                "#70bdce",
              ]),
            );
            disc(x - 1, y - 1, 4.5, "#ffffff61");
            fog(x, y, 18, 18, col, 0.47 * power);
            disc(x - 1.4, y - 1.6, 3.68, air);
          });
        }
      });
    });
    if (reveal > 0.25) {
      const pos = pt(-40, -27),
        pos2 = pt(40, 2);
      glint(...pos, 0.92 * bell(0.325, 0.06) * power, l, -0.31);
      glint(...pos2, 0.72 * bell(0.617, 0.036) * power, r, -0.15);
      if (shine > 0 && shine < 1) {
        const px = pt(0, -44);
        glint(...px, bell(0.57, 0.035) * 0.92 * power, ice, -0.16);
      }
    }
  }
  function shield(
    cx,
    cy,
    scale,
    az,
    el,
    roll,
    zap,
    drawV,
    shine,
    power,
    reveal,
    silver,
  ) {
    const alpha = reveal;
    if (alpha < 0.001) return;
    const out = g;
    if (alpha < 0.999) {
      const m = out.canvas.width / 1280;
      let s = vDeckFrame.surface;
      if (!s || s.width !== out.canvas.width) {
        s = createCanvas(out.canvas.width, out.canvas.height);
        vDeckFrame.surface = s;
      }
      g = s.getContext("2d");
      g.setTransform(m, 0, 0, m, 0, 0);
      g.clearRect(0, 0, W, H);
    }
    prismBody(cx, cy, scale, az, el, roll, zap, drawV, shine, power, 1, silver);
    if (out !== g) {
      const frame = g.canvas;
      g = out;
      layer(alpha, () => g.drawImage(frame, 0, 0, W, H));
    }
  }
  function veil(s, ampl, intensity, phase, front) {
    const ocean = s < 0 ? "#166aff" : "#06e5bd",
      edge = s < 0 ? "#56cfff" : "#53ffdc",
      mid = s < 0 ? "#224afa" : "#0992a8";
    const offset = phase * 1.8 + front * 0.788 + (s < 0 ? 0.18 : 0);
    const tip = f(phase, 0.04, 0.975),
      distance = 1 - sm(tip);
    const x0 = 640 + s * (54 + distance * 610);
    const endY =
      307 + s * (distance * 118 + 46 * sin(PI * tip * 1.57) * (1 - tip));
    const a = ampl * (front ? 0.53 : 1);
    const dir = s < 0 ? -1 : 1;
    const lines = front ? 22 : 42;
    const G = grad(
      638,
      0,
      640 + s * 738,
      0,
      [0, ocean + "00"],
      [0.16, edge],
      [0.38, edge],
      [0.6, ocean],
      [0.84, mid],
      [1, ocean + "45"],
    );
    const S = grad(
      640,
      0,
      640 + s * 750,
      0,
      [0, air],
      [0.2, edge],
      [0.4, air],
      [0.67, edge],
      [0.92, ocean],
      [1, edge + "30"],
    );
    const travel = u(0, 0.81);
    const angle = offset + travel * 1.3;
    function loc(j, bias) {
      const dist = j * 735;
      const h = sin(PI * j * 0.64);
      const twist = j * 6.9 - angle - 0.4;
      const m = (bias - 0.5) * 2;
      const y =
        a *
        (h *
          (sin(j * 4.98 - angle * 0.93) * 139 +
            56 * sin(6.52 * j - angle * 1.65 + 0.3)) +
          h * m * (sin(twist) * 61 + 30 * cos(twist * 0.76)) +
          m * m * 48 * h * cos(twist * 1.58) +
          16 * m * h);
      const x = x0 + s * (dist + 18 * h * m * cos(twist));
      return [
        x,
        endY +
          dir * y +
          (front ? 110 * j * h * dir : 0) +
          q(0.37, 0.88) * j * 55,
      ];
    }
    layer(
      intensity,
      () => {
        const strip = new Path2D();
        const fin = loc(0, 0);
        strip.moveTo(...fin);
        for (let i = 1; i <= 59; i++) strip.lineTo(...loc(i / 59, 0));
        for (let i = 59; i >= 0; i--) strip.lineTo(...loc(i / 59, 1));
        strip.closePath();
        layer(0.061, () => fill(strip, G));
        for (let i = 0; i <= lines; i++) {
          const b = i / lines;
          const p = points(48, (j) => loc(j, b));
          const strength =
            0.38 * (1 - b) ** 7 +
            0.14 * b ** 5 +
            0.017 +
            0.029 * sq(sin(i * 19.21));
          ink(p, 0.6 + 0.23 * cos(b * TAU), G, strength);
          if (i % 4 === 0) ink(p, 8 + 6 * b, G, 0.017);
        }
        const crest = points(72, (j) => loc(j, 0)),
          tail = points(64, (j) => loc(j, 1));
        for (const [w, aa] of [
          [31, 0.047],
          [12, 0.08],
          [5, 0.14],
          [1.6, 0.51],
          [0.7, 0.53],
        ])
          ink(crest, w, w > 2 ? G : S, aa);
        ink(tail, 1, G, 0.26);
        for (let j = 0; j < 10; j++) {
          const k = j * 0.095 + 0.04;
          const p = loc(k, 0.14);
          fog(
            ...p,
            117,
            72,
            edge,
            (0.11 + 0.08 * cos(j * 1.32)) * (j < 3 ? 0.7 : 1),
            s * 0.32,
          );
        }
        if (!front) {
          for (let j = 0; j < 63; j++) {
            const k = (((j * 0.618034 + 0.15 - travel * 0.4) % 1) + 1) % 1;
            const p = loc(k, (cos(50.21347 * j) + 1) * 0.489);
            layer(0.17 + 0.08 * cos(j * 17 + travel * 4), () =>
              disc(...p, 0.89 + 0.58 * cos(j * 6.11), ice),
            );
          }
        }
      },
      "lighter",
    );
    if (!front && phase < 1.01) {
      glint(x0, endY, 1.15 * intensity, edge, s * 0.1);
      layer(
        intensity,
        () => {
          fog(x0, endY, 62, 56, edge, 0.83);
          disc(x0, endY, 3.2 + tip * 3.8, paper);
        },
        "lighter",
      );
    }
  }
  function ripple(x, y, r, alpha, col) {
    if (alpha < 0.001) return;
    layer(
      alpha,
      () => {
        const grad1 = g.createRadialGradient(x, y, 0, x, y, r);
        stops(grad1, [
          [0, col + "00"],
          [0.67, col + "00"],
          [0.88, col + "12"],
          [0.96, col + "26"],
          [0.988, col + "80"],
          [0.993, col + "dc"],
          [1, col + "00"],
        ]);
        disc(x, y, r, grad1);
        const rad = g.createRadialGradient(x, y, r * 0.9, x, y, r * 1.09);
        stops(rad, [
          [0, col + "00"],
          [0.52, col + "39"],
          [0.6, col + "0e"],
          [1, col + "00"],
        ]);
        disc(x, y, r * 1.09, rad);
      },
      "lighter",
    );
  }
  function ring(x, y, R, flat, rot, front, intensity, spin) {
    if (intensity < 0.001) return;
    const f1 = max(0.01, flat);
    function at(angle, r, drop = 0) {
      const xx = r * cos(angle),
        yy = r * sin(angle) * f1 + drop;
      return [
        x + xx * cos(rot) - yy * sin(rot),
        y + xx * sin(rot) + yy * cos(rot),
      ];
    }
    layer(
      intensity,
      () => {
        const c = grad(
          ...at(PI, R * 1.08),
          ...at(0, R * 1.08),
          [0, "#427bff"],
          [0.17, "#b7f7ff"],
          [0.32, "#548eff"],
          [0.52, "#3985ef"],
          [0.71, "#42d6ed"],
          [0.9, "#c9fbff"],
          [1, "#28f5cb"],
        );
        const path = (ratio, i = 0) =>
          points(122, (j) => at((front ? 0 : PI) + PI * j, R * ratio, i));
        for (const [radius, w, strength] of [
          [1, 112, 0.019],
          [1, 71, 0.03],
          [1, 33, 0.055],
          [1, 15, 0.075],
          [1, 7, 0.19],
          [1, 4, 0.31],
          [1, 1.8, 0.98],
          [0.98, 1, 0.29],
          [1.034, 0.95, 0.58],
          [1.121, 0.68, 0.33],
          [0.85, 0.72, 0.29],
          [0.936, 1.25, 0.34],
        ]) {
          ink(
            path(radius),
            w > 6 ? w * (front ? 0.8 : 1) * max(0.31, f1) : w,
            c,
            strength,
          );
        }
        for (let i = 0; i < 43; i++) {
          const h = (i / 42) ** 2;
          const ratio = 1 + h * 0.35;
          ink(
            path(ratio),
            0.6 + 0.48 * sq(cos(i * 17)),
            c,
            (1 - h) * (0.027 + 0.094 * sq(sin(i * 0.62))) * (1.19 - 0.58 * f1),
          );
        }
        for (let i = 0; i < 17; i++)
          ink(
            path(0.999 - 0.22 * (i / 17) ** 1.72),
            0.86,
            c,
            0.085 * (1 - i / 17) + 0.04,
          );
        let seed2 = 55;
        for (let i = 0; i < 210; i++) {
          seed2 = (seed2 * 9923 + 6151) % 86743;
          const frac = seed2 / 86743;
          let theta = TAU * frac + spin * 0.6;
          if (sin(theta) > 0 !== front) continue;
          const p = at(
            theta,
            R * (1 + cos(i * 3.71) * 0.26 * (0.5 + 0.47 * sin(25 * i))),
          );
          layer(
            (0.17 + 0.28 * sq(cos(i * 17.82))) *
              (0.56 + 0.43 * cos(15 * theta)),
            () => disc(...p, 0.43 + sq(sin(i * 3.27)) * 0.94, ice),
          );
        }
        for (let j = 0; j < 2; j++) {
          const angle = spin + j * PI;
          for (let i = 0; i < 45; i++) {
            const theta = angle - i * 0.021;
            if (sin(theta) > 0 !== front) continue;
            const p = at(theta, R);
            fog(
              ...p,
              R * 0.17,
              R * 0.135,
              j ? blue : "#24fcd6",
              0.094 * (1 - i / 45),
            );
            const strand = points(3, (a) => at(theta - 0.022 * a, R));
            ink(strand, 1.36, air, 1 - i / 45);
          }
        }
      },
      "lighter",
    );
  }
  // A variable alpha mask exposes the live application behind the logo.
  // Delay the title until the shield is clear of its landing position.
  function screenFade(progress, logoA) {
    const alpha = (a, b) => sm(f(progress, a, b));
    const show = (x, y, w, h, amount) =>
      layer(amount, () => g.fillRect(x, y, w, h), "destination-out");
    g.fillStyle = "#000";
    if (mode) {
      show(0, 0, W, H, alpha(0.008, 1));
      return;
    }
    layer(alpha(0, 0.72), () => {
      g.fillStyle = "#14283d";
      g.fillRect(0, 0, 432, 92);
      g.fillStyle = "#314960";
      g.fillRect(0, 91, 432, 1);
    });
    show(0, 0, 112, 92, logoA);
    show(112, 0, 320, 92, e(0.938, 1));
    show(432, 0, W - 432, 92, alpha(0, 0.72));
    show(0, 92, 664, 66, alpha(0.577, 0.935));
    for (let i = 0; i < 5; i++)
      show(
        0,
        158 + i * 101,
        664,
        101,
        alpha(0.45 + i * 0.052, 0.78 + i * 0.052),
      );
    show(664, 92, W - 664, 571, alpha(0.18, 0.81));
    show(0, 663, W, H - 663, alpha(0.26, 1));
  }
  function prism() {
    flood(base);
    const zoom = 1 - q(0.018, 0.403),
      on = e(0.01, 0.15),
      land = e(0.757, 0.971),
      opacity = 1 - e(0.68, 0.898);
    const w = (0.93 + 0.56 * bell(0.405, 0.073)) * (1 - e(0.52, 0.79));
    const scale = mix(
      2.58 +
        3.75 * zoom +
        0.29 * (1 - e(0.33, 0.749)) +
        0.059 * bell(0.431, 0.048),
      0.505,
      1 - (1 - land) ** 2,
    );
    const x = mix(640, 76, 1 - (1 - land) ** 1.51),
      y =
        mix(341 + 52 * zoom - 6 * e(0.41, 0.753), 45, land) +
        7 * sin(PI * land);
    const yaw = -1.13 * (1 - q(0.045, 0.49)) + 0.071 * sin(u(0.32, 0.806) * PI);
    const pitch = 0.31 * zoom - 0.12 * (1 - e(0.23, 0.666)),
      tilt = -0.24 * zoom - 0.038 * sin(PI * u(0.1, 0.59));
    const current = e(0.15, 0.408),
      v = e(0.312, 0.414);
    const lightup = 0.15 + 0.85 * e(0.09, 0.375);
    layer(opacity, () => {
      flood(grad(0, 50, 120, 830, "#040915", "#051225", "#030913", "#02060e"));
      layer(
        on,
        () => {
          fog(365, 325, 720, 578, "#1542ac", 0.38 * w);
          fog(950, 364, 553, 516, "#01a69b", 0.24 * w);
          fog(629, 341, 339, 350, "#0c6580", 0.33 + 0.19 * bell(0.405, 0.052));
          fog(622, 634, 449, 82, "#103c69", 0.31);
          fog(640, 642, 311, 20, "#236794", 0.13);
        },
        "lighter",
      );
      const phase = u(0.006, 0.335);
      veil(-1, 1.08, 1.0 * w * on, phase, false);
      veil(1, 0.9, 0.955 * w * on, phase, false);
      veil(-1, 0.97, 0.42 * w * on, phase, true);
      veil(1, 1.25, 0.47 * w * on, phase, true);
      motes(
        0.67 * on * (1 - e(0.55, 0.79)),
        0.42 * (1 - zoom) + 0.7 * u(0.4, 0.8),
      );
      for (let i = 0; i < 3; i++) {
        const step = 0.382 + i * 0.029,
          a = q(step, step + 0.383);
        ripple(
          640,
          345,
          78 + 531 * a,
          (0.38 - i * 0.09) * sin(PI * pow(a, 0.67)),
          i === 1 ? teal : blue,
        );
      }
      glowMark();
      function glowMark() {
        layer(
          on,
          () => {
            fog(527, 304, 159, 190, blue, 0.32 * w);
            fog(749, 392, 155, 193, teal, 0.31 * w);
            fog(640, 341, 240, 240, ice, 0.23 * bell(0.421, 0.047));
          },
          "lighter",
        );
      }
      word(509, 0.402, 0.7);
    });
    layer(e(0.723, 0.888), () => flood(base));
    if (t > 0.752) screenFade(u(0.752, 1), e(0.938, 0.991));
    shield(
      x,
      y,
      scale,
      yaw,
      pitch,
      tilt,
      current,
      v,
      u(0.424, 0.733),
      lightup,
      e(0.03, 0.176) * (1 - e(0.938, 0.991)),
      false,
    );
    const hit = bell(0.411, 0.027);
    glint(640, 389, 1.45 * hit, teal, 0.0);
    if (t < 0.42) {
      const att = bell(0.321, 0.047);
      for (const side of [-1, 1])
        glint(
          640 + side * 21 * scale,
          341 - 16 * scale,
          0.74 * att,
          side < 0 ? blue : teal,
          0,
        );
    }
  }
  function eclipse() {
    const rise = e(0.012, 0.457),
      ignite = bell(0.451, 0.065),
      enfold = q(0.028, 0.555);
    const fall = e(0.718, 0.995),
      pos = u(0.723, 1);
    const cx = 640,
      cy = 400 + 197 * (1 - enfold);
    const flat = 0.105 + 0.895 * rise,
      tilt = -0.225 * (1 - rise) - 0.022 * enfold;
    const radius =
      202 + 621 * pow(1 - enfold, 1.08) + 0.74 * (1 - rise) + 718 * pos ** 2.07;
    const angle = -3.02 + enfold * 2.31 + 0.86 * (t - 0.429);
    const dx = radius * cos(angle),
      dy = radius * sin(angle) * flat;
    const X = cx + dx * cos(tilt) - dy * sin(tilt),
      Y = cy + dx * sin(tilt) + dy * cos(tilt);
    const power = e(0.008, 0.152) * (1 - e(0.811, 0.999));
    const fillAmount = e(0.022, 0.181);
    flood(grad(0, 0, 300, H, "#020511", "#050f20", "#01040b"));
    layer(
      power,
      () => {
        fog(446, 511, 645, 520, "#253988", 0.46);
        fog(784, 268, 495, 454, "#137d8d", 0.32);
        fog(cx, cy, 625, 436, "#1955a7", 0.22 + 0.26 * ignite);
        fog(X, Y, 437, 344, "#11dcca", 0.34);
        fog(2 * cx - X, 2 * cy - Y, 395, 321, "#3450ff", 0.41);
      },
      "lighter",
    );
    motes(0.79 * power, 0.76 * rise + 0.67 * fall);
    ring(cx, cy, radius, flat, tilt, false, power, angle);
    layer(fillAmount, () => {
      g.save();
      g.translate(cx, cy);
      g.rotate(tilt);
      g.scale(1, flat);
      const disk = g.createRadialGradient(0, 0, 0, 0, 0, radius);
      stops(disk, [
        [0, "#070f1f"],
        [0.61, "#061122"],
        [0.862, "#08152b"],
        [0.96, "#0d2542"],
        [1, "#3785a9"],
      ]);
      disc(0, 0, radius * 0.998, disk);
      const dark = g.createRadialGradient(0, 0, 0, 0, 0, radius * 0.983);
      stops(dark, [
        [0, "#00041100"],
        [0.67, "#00041104"],
        [0.96, "#02091bcb"],
        [1, "#03112b9d"],
      ]);
      disc(0, 0, radius * 0.983, dark);
      g.restore();
    });
    layer(
      power,
      () => {
        fog(cx, cy, 245, 239, blue, 0.17 * rise);
        fog(cx - 86, cy + 73, 144, 152, "#3260ec", 0.21 * rise);
        fog(cx + 92, cy - 86, 171, 171, "#39dec8", 0.17 * rise);
        fog(X, Y, 231, 164, teal, 0.31);
        fog(2 * cx - X, 2 * cy - Y, 185, 153, blue, 0.45);
      },
      "lighter",
    );
    const stretch = 1 + 2.45 * (1 - enfold);
    const sc =
      (2.59 + 0.185 * (1 - e(0.32, 0.746)) + 0.13 * ignite) *
      stretch *
      (1 + fall * 0.45);
    shield(
      cx,
      cy - 4 * rise,
      sc,
      0.064 * sin(t * 9),
      -Math.acos(flat) * 0.957 - 0.035,
      tilt,
      e(0.206, 0.465),
      e(0.354, 0.454),
      u(0.329, 0.755),
      0.24 + 0.76 * e(0.18, 0.46),
      e(0.107, 0.269) * (1 - e(0.729, 0.84)),
      true,
    );
    ring(cx, cy, radius, flat, tilt, true, power, angle);
    glint(X, Y, (1.18 + ignite * 0.21) * power, ice, tilt);
    glint(2 * cx - X, 2 * cy - Y, 0.96 * power, blue, tilt);
    if (t < 0.733) {
      glint(cx, cy + sc * 17, 1.78 * bell(0.455, 0.031), ice, 0.023);
      const k = q(0.43, 0.745);
      ripple(cx, cy, 138 + 461 * k, 0.37 * sin(k * PI), ice);
      const d = q(0.466, 0.755);
      ripple(cx, cy, 164 + 319 * d, 0.31 * sin(d * PI), blue);
    }
    if (pos > 0) {
      const r = 27 + 875 * pos ** 1.42;
      layer(e(0.756, 0.935), () => flood(base));
      screenFade(u(0.761, 1), e(0.79, 0.93));
      layer((1 - e(0.817, 0.996)) * e(0.77, 0.84), () => {
        ripple(cx, cy, r, 0.72, ice);
        ripple(cx, cy, r + 23, 0.43, blue);
        fog(cx, cy, 332, 327, ice, 0.21 * (1 - pos));
      });
    }
  }
  g.save();
  g.lineJoin = "round";
  g.lineCap = "round";
  if (mode === 0) prism();
  else eclipse();
  g.restore();
}

const [name, output] = process.argv.slice(2);
const total = { prism: 120, eclipse: 132 }[name];
if (!total || !output)
  throw Error("Expected prism or eclipse and a frame directory");
const stage = createCanvas(1280, 800);
const frame = createCanvas(960, 600);
const brush = stage.getContext("2d"),
  ctx = frame.getContext("2d");
ctx.imageSmoothingQuality = "high";
for (let i = 0; i < total; i++) {
  brush.clearRect(0, 0, 1280, 800);
  vDeckFrame(brush, name === "prism" ? 0 : 1, i / total);
  ctx.clearRect(0, 0, 960, 600);
  ctx.drawImage(stage, 0, 0, 960, 600);
  writeFileSync(
    join(output, String(i) + ".webp"),
    frame.toBuffer("image/webp", 90),
  );
}
