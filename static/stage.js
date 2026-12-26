export async function makeStage(canvas, game, players, doc) {
  const sides = ["white", "black"];
  const g = canvas.getContext("2d"),
    imgs = {},
    library = {},
    h = game.h;
  const values = {
    power: 100,
    event: h.Event,
    site: [h.Site, h.Date?.slice(0, 4)]
      .filter((x) => x && !x.includes("?"))
      .join(", "),
    round: h.Round,
  };
  const val = (k) => values[k] || "",
    key = (k) => k;
  async function image(src) {
    let im = new Image();
    im.src = src;
    await im.decode();
    return im;
  }
  await Promise.all(
    [
      ...Array.from("KQRBNPkqrbnp", (s) => "piece" + s.charCodeAt(0)),
    ].map(async (k) => (imgs[k] = await image("motion/" + k + ".png"))),
  );
  imgs.rail = await image("motion/rail.png").catch(() => null);
  await document.fonts.load("500 30px DM");
  for (let k of ["black", "white"]) {
    const name = h[k === "white" ? "White" : "Black"] || k,
      person = players.find((p) => p.id === game[k]);
    values[k] = name
      .split(",")
      .reverse()
      .map((x) => x.trim())
      .join(" ");
    let src = person?.portrait,
      face = 0;
    if (/carlsen/i.test(name)) {
      face = -1;
      src ||= "motion/Magnus.png";
    }
    if (/anand/i.test(name)) {
      face = 1;
      src ||= "motion/Vishy.png";
    }
    if (src && /^(data:image\/(png|webp|jpeg);base64,|motion\/)/.test(src)) {
      try {
        library[k] = { im: await image(src) };
      } catch {}
    }
    values[k + "face"] = Number(localStorage.getItem("look." + name)) || face;
  }
  const ice = "#b9d8ea",
    fg = "#fffef6",
    tau = 2 * Math.PI;
  function box(x, y, w, h, col) {
    g.fillStyle = col;
    g.fillRect(x, y, w, h);
  }
  function dot(x, y, r, col) {
    g.fillStyle = col;
    g.beginPath();
    g.arc(x, y, r, 0, tau);
    g.fill();
  }
  function text(s, x, y, size, w = 500, col = fg, max = 1800) {
    g.fillStyle = col;
    g.font = w + " " + size + "px DM";
    g.textAlign = "center";
    g.textBaseline = "middle";
    g.fillText(s, x, y, max);
  }
  function portrait(k, x, y, r, dir, round) {
    let im = library[key(k)]?.im,
      face = +val(k + "face");
    g.save();
    g.translate(x, y);
    if (!round && !im) r *= 0.8;
    if (round || !im) {
      dot(0, 0, r, "#163858");
      g.clip();
    }
    if (im) {
      if (face && face !== dir) g.scale(-1, 1);
      let scale =
        (r * 2) /
        (round ? Math.min(im.width, im.height) : Math.max(im.width, im.height));
      let w = im.width * scale,
        h = im.height * scale;
      g.drawImage(im, -w / 2, round ? -h * 0.45 : -h / 2, w, h);
    } else
      text(
        val(k)
          .trim()
          .split(/\s+/)
          .map((a) => a[0])
          .join("")
          .slice(0, 2),
        0,
        0,
        r * 0.82,
        600,
        ice,
      );
    g.restore();
  }
  function badge(k, x, y, r) {
    dot(x, y, r + 2, "#66839c");
    dot(x, y, r, k == "white" ? fg : "#020c24");
  }
  let seed = 77,
    R = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  let dust = Array.from({ length: 280 }, (_, i) => [
    R() * 2100 - 100,
    R() * 1250,
    R(),
    R(),
    R(),
    i % 7 === 0,
  ]);
  function particles(t, near) {
    for (let [x, y, p, z, q, f] of dust) {
      if (f !== near) continue;
      let a = (t / 10 + p) % 1,
        r = f ? 3 + q * 4 : 1 + q * 2.3;
      x += a * (60 + z * 180) + 24 * Math.sin(tau * (a + q));
      y = ((y + a * (190 + z * 420)) % 1250) - 80;
      let opacity =
        (Math.min(1, Math.sin(a * Math.PI) * 3) *
          (0.66 + 0.26 * Math.sin(tau * (a * 2 + q))) *
          val("power")) /
        100;
      g.globalAlpha = Math.min(1, opacity * (f ? 0.62 : 0.94));
      let grad = g.createRadialGradient(x, y, 0, x, y, r * 3);
      grad.addColorStop(0, "#ffffff");
      grad.addColorStop(0.25, f ? "#b5e4ff83" : "#def5ffff");
      grad.addColorStop(1, "#62bcff00");
      dot(x, y, r * 3, grad);
    }
    g.globalAlpha = 1;
  }
  const ease = (a) => 1 - Math.pow(1 - Math.min(1, Math.max(0, a)), 3);
  function intro(t) {
    box(0, 0, 1920, 1080, "#0a1e3b");
    particles(t, false);
    let dx = 810 * (1 - ease(t / 1.75));
    for (let k of sides) {
      let w = k == "white",
        x = w ? 398 - dx : 1522 + dx,
        y = w ? 579 : 380;
      portrait(k, x, y, w ? 338 : 323, w ? 1 : -1, false);
      badge(k, x + (w ? -139 : 139), y + (library[key(k)] ? 282 : 220), 37);
      text(val(k), x, y + 408, 53, 750, fg, 710);
    }
    particles(t, true);
    g.globalAlpha = ease((t - 0.65) / 0.88);
    let l = g.globalAlpha * 165;
    box(824 - l, 530, l, 2, ice);
    box(1096, 530, l, 2, ice);
    text("VS", 960, 532, 133, 800, "#30679e");
    g.globalAlpha = ease((t - 1.2) / 0.85);
    text(
      val("event").toUpperCase().split("").join(" "),
      960,
      845,
      21,
      600,
      ice,
      490,
    );
    g.shadowBlur = 32 * Math.exp(-((t - 2.7) ** 2));
    g.shadowColor = "#75ceff";
    text(val("site"), 960, 908, 61, 270, fg, 500);
    g.shadowBlur = 0;
    g.globalAlpha = 1;
  }
  function board(fen, last, changes, title, caption, arrow) {
    box(0, 0, 1920, 1080, "#091e36");
    if (imgs.rail) g.drawImage(imgs.rail, 1546, 0);
    else box(1546, 706, 288, 235, "#10345d");
    for (let k of sides) {
      let y = k == "white" ? 786 : 180;
      portrait(k, 230, y, 128, 1, true);
      badge(k, 322, y + 90, 23);
      text(val(k), 230, y + 180, 34, 700, fg, 378);
    }
    box(110, 457, 240, 1, "#365978");
    box(110, 632, 240, 1, "#365978");
    text(val("event").toUpperCase(), 230, 502, 21, 650, ice, 383);
    text(val("site"), 230, 551, 32, 500, fg, 380);
    if (val("round"))
      text("ROUND " + val("round"), 230, 597, 18, 700, ice, 365);
    const xy = (s) => [
      460 + 125 * (s.charCodeAt(0) - 97),
      40 + 125 * (8 - s[1]),
    ];
    const cells = fen
      .split(" ")[0]
      .replaceAll("/", "")
      .replace(/[1-8]/g, (x) => " ".repeat(+x));
    Array.from(cells).forEach((p, i) => {
      let u = i % 8,
        v = i >> 3,
        x = 460 + 125 * u,
        y = 40 + 125 * v,
        s = "abcdefgh"[u] + (8 - v),
        dark = (u + v) % 2;
      box(
        x,
        y,
        125,
        125,
        last?.includes(s)
          ? dark
            ? "#d9cb83"
            : "#fff2b8"
          : dark
            ? "#66889f"
            : "#e1edf3",
      );
      let hit = changes.find((z) => z.square === s && !z.pinned);
      if (hit)
        box(x, y, 125, 125, hit.kind === "attacks" ? "#ff536882" : "#6ce89794");
      if (!u) text(8 - v, x + 10, y + 13, 17, 700, dark ? fg : "#486980");
      if (v === 7) text(s[0], x + 115, y + 112, 17, 700, dark ? fg : "#486980");
      if (p !== " ")
        g.drawImage(imgs["piece" + p.charCodeAt(0)], x + 7, y + 7, 111, 111);
    });
    if (arrow) {
      let [x, y] = xy(arrow.from),
        [u, v] = xy(arrow.to),
        d = Math.hypot(u - x, v - y);
      g.save();
      g.translate(x + 62, y + 62);
      g.rotate(Math.atan2(v - y, u - x));
      g.globalAlpha = 0.84;
      box(0, -8, d - 37, 16, "#ffb642");
      g.beginPath();
      g.moveTo(d, 0);
      g.lineTo(d - 44, -28);
      g.lineTo(d - 44, 28);
      g.fill();
      g.restore();
    }
    text(title, 1690, 753, 36, 740, fg, 219);
    box(1638, 786, 104, 2, ice);
    let words = (caption || doc.announcement || "").split(/\s+/),
      rows = [""];
    for (let w of words) {
      if ((rows.at(-1) + w).length > 19 && rows.at(-1)) rows.push("");
      rows[rows.length - 1] += w + " ";
    }
    rows
      .slice(0, 4)
      .forEach((s, i) => text(s.trim(), 1690, 811 + 24 * i, 20, 500, fg, 219));
  }
  function flip(k) {
    values[k + "face"] = -(values[k + "face"] || 1);
    localStorage.setItem(
      "look." + h[k === "white" ? "White" : "Black"],
      values[k + "face"],
    );
  }
  return { board, intro, flip };
}
