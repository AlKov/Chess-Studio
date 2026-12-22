const $ = (id) => document.getElementById(id),
  esc = (x) =>
    String(x ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll('"', "&quot;");
const dialog = document.querySelector("dialog");
function show(html) {
  $("modal").innerHTML = html;
  dialog.showModal();
}
$("close").onclick = () => dialog.close();
window.onunhandledrejection = (e) => show("<pre>" + esc(e.reason) + "</pre>");
async function api(url, opt) {
  let r = await fetch(url, opt);
  if (!r.ok) throw Error("Request failed " + r.status);
  return r.json();
}
let catalog,
  g,
  data,
  line = [],
  node,
  tab = "Moves",
  timer,
  flipped = false,
  serial = 0;
let project = JSON.parse(localStorage.libraryCursor || "{}");
let savedProductions = [];
async function refreshProjects() {
  let saved = await api("/productions");
  savedProductions = saved;
  options(
    "projects",
    saved.map((p) => [p.id, p.title + " · #" + p.id]),
    "Open project…",
  );
  $("projects").value = "";
}
function createProject() {
  stop();
  let games = catalog.games.filter((x) => !x.error);
  if (!games.length) return show("<h2>Import a valid game first</h2>");
  show(
    '<h2>New video project</h2><form id="create"><label>Game<select id="pick"></select></label><label>Project title<input id="title" required maxlength="140"></label><p>Start with a 16:9 preview and an editable timeline built from the moves and annotations. No API call yet.</p><button class="primary">Create project & open timeline →</button></form>',
  );
  options(
    "pick",
    games.map((x) => [
      x.id,
      x.h.White + " vs " + x.h.Black + " · " + x.h.Event + " · R" + x.h.Round,
    ]),
  );
  if (g && !g.error) $("pick").value = g.id;
  $("pick").onchange = () => {
    let h = games.find((x) => x.id === $("pick").value).h;
    $("title").value =
      h.White.split(",")[0] +
      " – " +
      h.Black.split(",")[0] +
      " · Round " +
      h.Round;
  };
  $("pick").onchange();
  $("create").onsubmit = async (e) => {
    e.preventDefault();
    let title = $("title").value.trim();
    if (!title) return;
    e.target.querySelector("button").disabled = true;
    let r = await api("/productions", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Studio": "1" },
      body: JSON.stringify({ title, game: $("pick").value }),
    });
    location.href = "/static/editor.html?id=" + r.id;
  };
}
function options(id, items, label) {
  let el = $(id),
    old = el.value;
  el.replaceChildren();
  if (label) el.add(new Option(label, ""));
  items.forEach(([v, l]) => el.add(new Option(l, v)));
  if ([...el.options].some((o) => o.value === old)) el.value = old;
}
function remember() {
  project.id = g?.id;
  project.move = node?.node_id;
  localStorage.libraryCursor = JSON.stringify(project);
}
async function load() {
  catalog = await api("/catalog");
  $("stats").textContent =
    catalog.games.length + " games  ·  " + catalog.players.length + " players";
  await refreshProjects();
  for (let [k, label] of [
    ["year", "All years"],
    ["event", "All events"],
  ]) {
    let values = new Set(
      catalog.games.map((x) =>
        k === "year" ? x.h.Date.slice(0, 4) : x.h.Event,
      ),
    );
    options(
      k,
      [...values].sort().map((v) => [v, v]),
      label,
    );
  }
  options(
    "person",
    catalog.players.map((p) => [p.id, p.name]),
    "All players",
  );
  list();
  let current =
    catalog.games.find((x) => x.id === project.id) || catalog.games[0];
  if (current) await openGame(current, project.move);
  else {
    $("summary").textContent = "Import a PGN to start";
    draw();
  }
}
$("projects").onchange = () => {
  if ($("projects").value)
    location.href = "/static/editor.html?id=" + $("projects").value;
};
$("newProject").onclick = createProject;
function list() {
  let games = catalog.games.filter(
    (x) =>
      (!$("year").value || x.h.Date.startsWith($("year").value)) &&
      (!$("event").value || x.h.Event === $("event").value) &&
      (!$("person").value || [x.black, x.white].includes(+$("person").value)) &&
      JSON.stringify([x.h, x.source, x.error])
        .toLowerCase()
        .includes($("search").value.toLowerCase()),
  );
  $("total").textContent = games.length;
  $("games").replaceChildren(
    ...games.map((x) => {
      let b = document.createElement("button"),
        h = x.h;
      b.className = "game" + (x.id === g?.id ? " active" : "");
      b.innerHTML =
        '<span class="result">' +
        esc(h.Result) +
        "</span><small>ROUND " +
        esc(h.Round) +
        " · " +
        esc(h.ECO || "—") +
        "</small><b>" +
        esc(h.White.split(",")[0]) +
        "  –  " +
        esc(h.Black.split(",")[0]) +
        "</b><small>" +
        esc(h.Date) +
        " · " +
        (x.error ? "Parse error" : x.count + " plies") +
        "</small>";
      b.title = h.Event + " · " + x.source;
      b.onclick = () => openGame(x);
      return b;
    }),
  );
}
for (let k of ["year", "event", "person", "search"]) $(k).oninput = list;
async function openGame(x, id) {
  stop();
  $("startVideo")?.remove();
  let ticket = ++serial,
    record = await api("/game/" + x.id + ".json");
  if (ticket !== serial) return;
  data = record;
  g = x;
  line = data.nodes.filter((n) => n.mainline);
  node = data.nodes.find((n) => n.node_id === id);
  tab = g.error ? "Validation" : node && !node.mainline ? "Branches" : "Moves";
  $("seek").max = line.length;
  list();
  $("summary").innerHTML =
    "<h2>" +
    esc(g.h.Event) +
    "</h2><small>Round " +
    esc(g.h.Round) +
    " &nbsp; · &nbsp; " +
    esc(g.h.Site) +
    " &nbsp; · &nbsp; " +
    esc(g.h.ECO) +
    '</small><p class="ok">' +
    (g.error ? "Parse error" : "✓ Parsed · " + line.length + " plies") +
    "</p>";
  if (!g.error) {
    let b = document.createElement("button");
    b.className = "primary";
    b.id = "startVideo";
    const previous = savedProductions.find((v) => v.game === x.id);
    b.textContent = previous
      ? "Resume video project →"
      : "Start video production →";
    b.onclick = async () => {
      stop();
      if (previous) {
        location.href = "/static/editor.html?id=" + previous.id;
        return;
      }
      b.disabled = true;
      let h = x.h;
      let r = await api("/productions", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Studio": "1" },
        body: JSON.stringify({
          title:
            h.White.split(",")[0] +
            " – " +
            h.Black.split(",")[0] +
            " · Round " +
            h.Round,
          game: x.id,
        }),
      });
      location.href = "/static/editor.html?id=" + r.id;
    };
    $("summary").append(b);
  }
  $("exports").innerHTML = ["json", "csv", "pgn"]
    .map(
      (ext) =>
        '<a download="round-' +
        esc(g.h.Round) +
        "." +
        ext +
        '" href="/game/' +
        g.id +
        "." +
        ext +
        '">↓ ' +
        ext.toUpperCase() +
        "</a>",
    )
    .join("");
  inspect();
  draw();
}
function player(side) {
  let p = catalog.players.find((p) => p.id === g[side.toLowerCase()]),
    pic = p?.portrait;
  return (
    (/^data:image\/(png|jpeg|webp);base64,/.test(pic)
      ? '<img src="' + esc(pic) + '">'
      : '<span class="dot" style="background:' +
        (side === "White" ? "ivory" : "#101215") +
        '"></span>') +
    "<b>" +
    esc(g.h[side].split(", ").reverse().join(" ")) +
    "</b><small>" +
    esc(g.h[side + "Elo"]) +
    "</small>"
  );
}
function draw() {
  let fen = node?.after_fen || data?.initial_fen || "8/8/8/8/8/8/8/8";
  let squares = fen
    .split(" ")[0]
    .replaceAll("/", "")
    .replace(/[1-8]/g, (n) => " ".repeat(+n));
  $("board").innerHTML = Array.from({ length: 64 }, (_, i) => {
    let j = flipped ? 63 - i : i,
      r = Math.floor(j / 8),
      c = j % 8,
      f = "abcdefgh"[c],
      s = f + (8 - r),
      p = squares[j];
    return (
      '<div title="' +
      s +
      '" class="square ' +
      ((r + c) % 2 ? "dark" : "") +
      (node?.uci.includes(s) ? " mark" : "") +
      '">' +
      (p === " " ? "" : '<img alt="' + p + '" src="/pieces/' + p + '">') +
      (i % 8 ? "" : "<em>" + (8 - r) + "</em>") +
      (i < 56 ? "" : "<u>" + f + "</u>") +
      "</div>"
    );
  }).join("");
  if (!g) return;
  for (let k of ["top", "bottom"]) {
    $(k).className = "player";
    $(k).innerHTML = player((k === "top") !== flipped ? "Black" : "White");
  }
  $("seek").value = node?.ply || 0;
  $("progress").textContent =
    node && !node.mainline
      ? "Variation"
      : (node?.ply || 0) + " / " + line.length;
  let m = node?.geometry;
  $("details").innerHTML = node
    ? "<b>" +
      esc(node.san) +
      " &nbsp; " +
      m.origin +
      " → " +
      m.destination +
      "</b> · " +
      m.color +
      " " +
      m.piece +
      (m.capture ? " × " + m.capture : "") +
      (node.clock != null ? " · " + node.clock + "s" : "") +
      "<p>" +
      esc([node.starting_comment, node.comment].join(" ")) +
      "</p>"
    : esc(data.comment || "Starting position");
  document
    .querySelectorAll("[data-node]")
    .forEach((b) =>
      b.classList.toggle("active", b.dataset.node === node?.node_id),
    );
  $("inspector").querySelector(".active")?.scrollIntoView({ block: "nearest" });
  remember();
}
function select(n) {
  stop();
  node = n;
  draw();
}
function button(n) {
  let b = document.createElement("button");
  b.dataset.node = n.node_id;
  b.innerHTML =
    esc(n.san) +
    (n.comment ? " ·" : "") +
    n.nags.map((x) => " $" + x).join("") +
    " <small>" +
    n.uci.slice(0, 2) +
    "–" +
    n.uci.slice(2, 4) +
    "</small>";
  b.onclick = () => select(n);
  return b;
}
async function inspect() {
  $("tabs").replaceChildren(
    ...["Moves", "Branches", "Source", "Validation"].map((k) => {
      let b = document.createElement("button");
      b.textContent = k;
      b.className = k === tab ? "active" : "";
      b.onclick = () => {
        tab = k;
        inspect();
        draw();
      };
      return b;
    }),
  );
  let panel = $("inspector");
  panel.replaceChildren();
  if (tab === "Moves") {
    let row;
    for (let n of line) {
      if (!row || n.geometry.color === "white") {
        row = document.createElement("div");
        row.className = "row";
        row.innerHTML = "<small>" + n.number + ".</small>";
        panel.append(row);
        if (n.geometry.color === "black")
          row.append(document.createElement("span"));
      }
      row.append(button(n));
    }
  }
  if (tab === "Branches") {
    let levels = new Map();
    for (let n of data.nodes) {
      let siblings = data.nodes.filter((x) => x.parent_id === n.parent_id),
        alt = siblings[0] !== n,
        level = (levels.get(n.parent_id) || 0) + Number(alt);
      levels.set(n.node_id, level);
      if (!level) continue;
      if (alt) {
        let p = document.createElement("p");
        p.textContent =
          "↳ " +
          n.number +
          (n.geometry.color === "black" ? "…" : ".") +
          " Instead of " +
          siblings[0].san +
          " · level " +
          level;
        p.style.marginLeft = 10 * level + "px";
        panel.append(p);
      }
      panel.append(button(n));
    }
    if (!panel.children.length) panel.textContent = "No variations";
  }
  if (tab === "Source" || tab === "Validation") {
    let pre = document.createElement("pre");
    panel.append(pre);
    pre.textContent =
      g.source +
      "\n\n" +
      (tab === "Source"
        ? await (await fetch("/game/" + g.id + ".pgn")).text()
        : g.error ||
          "Legal moves checked · " +
            data.nodes.length +
            " nodes\nResult: " +
            (g.h.Result === "*" ? "Unknown" : g.h.Result) +
            "\n" +
            (!g.white || !g.black ? "Unresolved player\n" : "") +
            "Final FEN\n" +
            line.at(-1)?.after_fen);
  }
}
function stop() {
  clearInterval(timer);
  timer = null;
  $("play").textContent = "▶︎";
}
function advance() {
  let n = data?.nodes.find((x) => x.parent_id === (node?.node_id || null));
  if (n) {
    node = n;
    draw();
  } else stop();
}
$("next").onclick = () => {
  stop();
  advance();
};
$("back").onclick = () =>
  select(data?.nodes.find((n) => n.node_id === node?.parent_id));
$("first").onclick = () => select();
$("last").onclick = () => select(line.at(-1));
$("seek").oninput = (e) => select(line[e.target.value - 1]);
$("home").onclick = () => {
  while (node && !node.mainline)
    node = data.nodes.find((n) => n.node_id === node.parent_id);
  tab = "Moves";
  if (g) inspect();
  select(node);
};
$("flip").onclick = () => {
  flipped = !flipped;
  draw();
};
$("play").onclick = () => {
  if (timer) return stop();
  if (!line.length) return;
  if (node === line.at(-1)) node = null;
  timer = setInterval(advance, Number(localStorage.speed || 900));
  $("play").textContent = "Ⅱ";
  advance();
};
document.onkeydown = (e) => {
  if (dialog.open || e.target.matches("input,select")) return;
  if (e.key === "ArrowRight") $("next").click();
  if (e.key === "ArrowLeft") $("back").click();
};
$("upload").onclick = () => $("files").click();
$("files").onchange = async (e) => {
  let form = new FormData();
  for (let f of e.target.files) form.append("files", f);
  e.target.value = "";
  let report = await api("/import", {
    method: "POST",
    headers: { "X-Studio": "1" },
    body: form,
  });
  await load();
  show("<h2>Import report</h2><pre>" + esc(report.join("\n")) + "</pre>");
};
$("players").onclick = () => {
  let keys = ["name", "title", "aliases", "bio", "style", "openings"];
  show(
    '<h2>Player profiles</h2><select id="profile"></select><form id="edit">' +
      keys
        .map(
          (k) =>
            "<label>" +
            k +
            (k === "aliases" ? " (separate with ;)" : "") +
            '<input name="' +
            k +
            '"></label>',
        )
        .join("") +
      '<label>Portrait<input id="portrait" type="file" accept="image/png,image/jpeg,image/webp"></label><button class="primary">Save profile</button></form>',
  );
  options(
    "profile",
    catalog.players.map((p) => [p.id, p.name]),
    "New player",
  );
  let p;
  $("profile").onchange = () => {
    p = catalog.players.find((x) => x.id === +$("profile").value) || {};
    keys.forEach((k) => ($("edit").elements[k].value = p[k] || ""));
    $("portrait").value = "";
  };
  $("profile").selectedIndex = catalog.players.length ? 1 : 0;
  $("profile").onchange();
  $("edit").onsubmit = async (e) => {
    e.preventDefault();
    let values = { ...p, ...Object.fromEntries(new FormData(e.target)) },
      f = $("portrait").files[0];
    if (f)
      values.portrait = await new Promise((resolve) => {
        let r = new FileReader();
        r.onload = () => resolve(r.result);
        r.readAsDataURL(f);
      });
    await api("/profile", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Studio": "1" },
      body: JSON.stringify(values),
    });
    dialog.close();
    load();
  };
};
load();
