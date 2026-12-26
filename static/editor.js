import { makeStage } from "./stage.js";
const $ = (id) => document.getElementById(id),
  esc = (x) =>
    String(x ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll('"', "&quot;");
const base =
    "/productions/" + Number(new URLSearchParams(location.search).get("id")),
  dialog = document.querySelector("dialog");
let introNote,
  project,
  doc,
  g,
  line,
  players,
  audio = {},
  settings,
  idx = 0,
  t = 0,
  total,
  scale = 30,
  clock,
  frame,
  start = 0,
  playing = false,
  live = new Audio(),
  lastSound,
  scope,
  busy = false;
let pending = Promise.resolve(),
  dirty = false,
  timeout,
  revision = 0;
const stamp = (v) =>
  Math.floor(v / 60) + ":" + String(Math.floor(v % 60)).padStart(2, "0");
function status(s, bad = false) {
  $("saved").textContent = s;
  $("saved").classList.toggle("warn", bad);
}
window.onunhandledrejection = (e) => status(e.reason.message, true);
function change() {
  dirty = true;
  revision++;
  status("Saving…");
  clearTimeout(timeout);
  timeout = setTimeout(flush, 400);
}
function flush() {
  clearTimeout(timeout);
  if (!dirty) return pending;
  let snap = structuredClone(doc),
    rev = revision;
  dirty = false;
  pending = pending
    .catch(() => {})
    .then(async () => {
      try {
        let r = await call(base, { document: snap, version: project.version });
        project.version = r.version;
        if (rev === revision) status("Saved");
      } catch (e) {
        dirty = true;
        status(e.message, true);
        throw e;
      }
    });
  return pending;
}
window.onbeforeunload = (e) => {
  if (dirty || $("saved").textContent === "Saving…") {
    e.preventDefault();
    e.returnValue = true;
  }
};
$("library").onclick = async (e) => {
  e.preventDefault();
  stop();
  await flush();
  location.href = "/";
};
function person(side) {
  let p = players.find((p) => p.id === g[side.toLowerCase()]),
    pic = p?.portrait;
  return (
    "<div>" +
    (/^data:image\/(png|jpeg|webp);base64,/.test(pic)
      ? '<img src="' + esc(pic) + '">'
      : '<span class="dot" style="background:#28475e;display:grid;place-items:center;font-size:4cqw">♟︎</span>') +
    "<b>" +
    esc(g.h[side].split(", ").reverse().join(" ")) +
    "</b><small>" +
    esc(g.h[side + "Elo"]) +
    "</small></div>"
  );
}
function position(i) {
  let n = line[i],
    fen = i ? n.after_fen : line[1].before_fen;
  let cells = fen
    .split(" ")[0]
    .replaceAll("/", "")
    .replace(/[1-8]/g, (x) => " ".repeat(+x));
  $("screen").innerHTML = Array.from(cells, (p, j) => {
    let r = j >> 3,
      c = j % 8,
      f = "abcdefgh"[c],
      s = f + (8 - r);
    return (
      '<div class="square ' +
      ((r + c) % 2 ? "dark" : "") +
      (n?.uci.includes(s) ? " mark" : "") +
      '">' +
      (p === " " ? "" : '<img alt="' + p + '" src="/pieces/' + p + '">') +
      (c ? "" : "<em>" + (8 - r) + "</em>") +
      (r === 7 ? "<u>" + f + "</u>" : "") +
      "</div>"
    );
  }).join("");
  $("side").textContent = n ? n.geometry.color.toUpperCase() : "INTRO";
  $("san").textContent = n ? n.san : "♞";
  $("move").textContent = n ? "Move " + n.number : "";
  $("end").textContent =
    i === line.length - 1 && g.h.Result !== "*" ? g.h.Result : "";
}
let steps = [],
  activeStep = null,
  soundStart = 0;
function speechRows() {
  return doc.segments.concat(
    (doc.lesson?.frames || []).map((f, i) => ({
      ...f,
      ply: doc.segments.length + i,
    })),
  );
}
function timeline() {
  steps = [];
  activeStep = null;
  const highlights = project.facts.filter((f) => f.highlight).map((f) => f.ply);
  $("moments").textContent = "Highlights · " + highlights.length;
  $("moments").disabled = !highlights.length;
  $("moments").onclick = () =>
    jump(highlights.find((i) => i > idx) || highlights[0]);
  $("speed").value = doc.bookSeconds ?? 1.25;
  $("teach").hidden = !(doc.lesson || project.suggestion);
  $("teach").textContent = doc.lesson ? "Next analysis" : "Preview analysis";
  $("omit").hidden = !doc.lesson;
  $("branch").replaceChildren();
  total = 0;
  clock = doc.segments.map((r, i) => {
    let duration =
      audio[i]?.duration ||
      Math.max(
        2.4,
        ((r.text.trim().match(/\S+/g) || []).length * 60) / doc.pace,
      );
    if (i && project.facts[i - 1]?.book && !r.text.trim())
      duration = doc.bookSeconds ?? 1.25;
    if (!i) duration = Math.max(10, duration);
    let a = { start: total, duration };
    total += duration;
    if (doc.lesson) {
      doc.lesson.frames.forEach((f, k) => {
        if ((f.anchor ?? doc.lesson.anchor) !== i) return;
        const id = doc.segments.length + k,
          duration =
            f.title === "Think"
              ? 10
              : audio[id]?.duration ||
                Math.max(2.4, (f.text.split(/\s+/).length * 60) / doc.pace);
        const step = { ...f, id, start: total, duration };
        steps.push(step);
        let button = document.createElement("button");
        button.textContent =
          f.title === "Think" ? "10 s · Find the move" : f.title;
        button.title = f.text;
        button.style.left = total * scale + "px";
        button.style.width = duration * scale + "px";
        button.onclick = () => {
          stop();
          seek(step.start, true);
        };
        $("branch").append(button);
        total += duration;
        a.duration += duration;
      });
    }
    return a;
  });
  $("estimate").textContent =
    Object.keys(audio).length +
    " / " +
    speechRows().filter((x) => x.text.trim()).length +
    " voiced · " +
    (speechRows().some((r, i) => r.text.trim() && !audio[i])
      ? "Estimated "
      : "") +
    stamp(total);
  $("scrub").max = total;
  $("clips").replaceChildren(
    ...clock.map((c, i) => {
      let b = document.createElement("button"),
        r = doc.segments[i];
      b.className = "clip";
      if (project.facts[i - 1]?.highlight) b.classList.add("pivot");
      b.style.width = c.duration * scale + "px";
      b.title = stamp(c.start) + " · " + r.label + " · " + r.text;
      b.innerHTML =
        "<small>" +
        stamp(c.start) +
        "</small><b>" +
        esc(line[i]?.san || "Intro") +
        " " +
        esc(r.label === line[i]?.san ? "" : r.label) +
        "</b><span>" +
        (audio[i] ? "♪ " : "") +
        esc(r.text || "Pause") +
        "</span>";
      b.onclick = () => jump(i);
      return b;
    }),
  );
}
function update() {
  let r = doc.segments[idx];
  $("origin").textContent = doc.sources[idx];
  $("duration").textContent =
    clock[idx].duration.toFixed(1) +
    " s · " +
    (audio[idx] ? "Audio" : r.text.trim() ? "Estimate" : "Hold");
  $("voice").textContent = audio[idx]
    ? "♪ Audio"
    : r.text.trim()
      ? "Text preview"
      : "Pause";
  $("clips").querySelector(".current")?.classList.remove("current");
  $("clips").children[idx].classList.add("current");
}
function paint() {
  showEvidence();
  position(idx);
  let r = doc.segments[idx],
    f = project.facts[idx - 1],
    n = line[idx];
  $("cue").textContent = n
    ? n.number +
      (n.geometry.color === "white" ? ". " : "… ") +
      n.san +
      " · Ply " +
      idx
    : "Introduction";
  $("label").value = r.label;
  $("words").value = r.text;
  $("facts").textContent = f
    ? [
        f.side + " " + n.geometry.piece,
        n.geometry.origin + " → " + n.geometry.destination,
        ...(f.opening
          ? [
              f.opening.eco +
                " · " +
                f.opening.name +
                (f.opening.transposition ? " (transposition)" : ""),
            ]
          : []),
        ...f.facts,
        ...(f.alternatives.length
          ? ["PGN alternatives: " + f.alternatives.join(", ")]
          : []),
      ].join(" · ")
    : g.h.Event + " · Round " + g.h.Round + " · " + g.h.Date;
  $("source").textContent =
    f?.note || (!idx && introNote)
      ? "PGN note — " + (f?.note || introNote)
      : "No source note for this cue.";
  update();
}
function progress() {
  $("scrub").value = t;
  $("counter").textContent = stamp(t) + " / " + stamp(total);
  let x = t * scale,
    s = $("scroll");
  $("needle").style.left = x + "px";
  if (x < s.scrollLeft || x > s.scrollLeft + s.clientWidth - 5)
    s.scrollLeft = Math.max(0, x - 40);
}
function stop() {
  closeLine();
  cancelAnimationFrame(frame);
  playing = false;
  live.pause();
  lastSound = null;
  $("run").textContent = "▶︎ Play";
}
function seek(value, force = false) {
  t = Math.max(0, Math.min(value, total));
  if (!idx && stage) stage.intro(t);
  let next = clock.findIndex((c) => c.start + c.duration > t);
  if (next < 0) next = clock.length - 1;
  if (next !== idx || force) {
    idx = next;
    paint();
  }
  progress();
  const step = steps.find((s) => t >= s.start && t < s.start + s.duration);
  if (step !== activeStep || force) {
    activeStep = step;
    $("asideLesson").hidden = !step;
    if (step) {
      const countdown = step.title === "Think";
      const label = countdown
        ? "Find the move"
        : step.title === "Game"
          ? "Back to game"
          : step.title === "Your move"
            ? "Your move"
            : "What if?";
      stage.board(
        step.fen,
        step.last,
        [],
        label,
        step.last.length || step.arrow
          ? step.title
          : countdown
            ? "10 seconds"
            : step.title === "Game"
              ? "Play resumes"
              : "Think ahead",
        step.arrow,
      );
      $("asideLesson").textContent =
        label +
        " · " +
        (step.text || step.reason || step.title) +
        (step.arrow
          ? " · candidate #" + step.rank + " before " + line[idx + 1]?.san
          : "");
      $("voice").textContent = "Analysis track";
    } else {
      historical();
      update();
    }
  }
  if (step?.title === "Think")
    $("asideLesson").textContent =
      "Find the move · " + Math.ceil(step.start + step.duration - t) + " s";
  const id = step?.id ?? idx;
  if (playing && lastSound !== id) {
    live.pause();
    lastSound = id;
    soundStart = step?.start ?? clock[idx].start;
    if (audio[id] && t - soundStart < audio[id].duration) {
      live.src = "/speech/" + audio[id].hash;
      live.currentTime = Math.max(0, t - soundStart);
      live.play().catch((e) => {
        if (e.name !== "AbortError") {
          stop();
          status("Audio playback failed", true);
        }
      });
    }
  }
}
function jump(i) {
  stop();
  seek(clock[Math.max(0, Math.min(i, clock.length - 1))].start, true);
}
function tick() {
  if (!playing) return;
  let now = (performance.now() - start) / 1000;
  if (lastSound != null && audio[lastSound] && !live.ended && !live.paused) {
    now =
      soundStart +
      Math.min(live.currentTime, audio[lastSound].duration - 0.001);
    start = performance.now() - now * 1000;
  }
  seek(now);
  if (t >= total) stop();
  else frame = requestAnimationFrame(tick);
}
$("run").onclick = () => {
  closeLine();
  if (playing) return stop();
  if (t >= total) t = 0;
  playing = true;
  $("run").textContent = "Ⅱ Pause";
  start = performance.now() - t * 1000;
  seek(t);
  frame = requestAnimationFrame(tick);
};
$("prev").onclick = () => jump(idx - 1);
$("forward").onclick = () => jump(idx + 1);
$("scrub").oninput = (e) => {
  stop();
  seek(+e.target.value);
};
for (let [k, factor] of [
  ["minus", 0.7],
  ["plus", 1.4],
])
  $(k).onclick = () => {
    scale = Math.max(5, Math.min(90, scale * factor));
    timeline();
    update();
    progress();
  };
function retime() {
  timeline();
  t = clock[idx].start;
  update();
  progress();
  change();
}
$("words").oninput = () => {
  stop();
  doc.segments[idx].text = $("words").value;
  doc.sources[idx] = "Edited";
  delete audio[idx];
  retime();
};
$("label").oninput = () => {
  stop();
  doc.segments[idx].label = $("label").value.trim() || "Scene";
  retime();
};
$("pace").onchange = () => {
  stop();
  doc.pace = Math.min(240, Math.max(80, +$("pace").value));
  $("pace").value = doc.pace;
  retime();
};
$("announcement").oninput = () => {
  $("notice").textContent = doc.announcement = $("announcement").value;
  showEvidence();
  change();
};
$("export").onclick = () => {
  let a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob(
      [
        JSON.stringify(
          {
            title: project.title,
            game: project.game,
            analysisTrack: steps,
            segments: doc.segments.map((r, i) => ({
              ...r,
              ...clock[i],
              node_id: line[i]?.node_id || null,
              source: doc.sources[i],
              timing: audio[i] ? "measured" : r.text ? "estimated" : "hold",
            })),
          },
          null,
          2,
        ),
      ],
      { type: "application/json" },
    ),
  );
  a.download = project.title + ".json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
};
async function refresh() {
  await flush();
  settings = await call("/preferences");
  audio = await call(base + "/audio");
  timeline();
  jump(idx);
}
window.addEventListener("preferencesChanged", refresh);
function resetModal() {
  $("config").hidden = false;
  $("review").hidden = true;
  $("error").textContent = "";
  $("send").disabled = false;
  $("draft").disabled = false;
  $("cancel").disabled = false;
}
async function offer(kind) {
  stop();
  await refresh();
  resetModal();
  scope = kind;
  let p = settings.settings,
    sound = kind === "audio",
    provider = sound ? p.engine : p.provider;
  let needKey = provider !== "Mac" && !settings.configured.includes(provider);
  let count = speechRows().filter((r, i) => r.text.trim() && !audio[i]).length;
  $("heading").textContent = sound
    ? "Create audio"
    : kind === "one"
      ? "Narrate this cue"
      : "Create narration";
  $("who").textContent = sound
    ? provider +
      " · " +
      (provider === "Mac" ? p.macVoice + " · " + p.rate + " wpm" : p.openVoice)
    : provider +
      " · " +
      p[provider.toLowerCase()] +
      " · Temperature " +
      p.temperature;
  $("disclosure").textContent = sound
    ? count +
      " clips need audio. " +
      (provider === "Mac"
        ? "Speech runs on your Mac."
        : "Spoken text will be sent to OpenAI. Charges may apply.")
    : (project.facts[0]?.engine
        ? "Includes Stockfish analysis. "
        : "Board facts only. Analyze first for engine commentary. ") +
      "Uses your global prompt. The selected game, move facts, and available notes" +
      " will be sent to " +
      provider +
      ". Charges may apply. Review before replacing text.";
  if (kind === "all" && project.suggestion && !doc.noTrack)
    $("disclosure").textContent +=
      " Applying this draft includes the timed analysis track.";
  $("send").textContent = sound ? "Generate audio" : "Generate draft";
  if (needKey)
    $("error").textContent =
      "Enter your " + provider + " key once in global settings.";
  if (sound && !count)
    $("error").textContent = "All nonempty cues already have audio.";
  $("send").disabled = needKey || (sound && !count);
  dialog.showModal();
}
$("generate").onclick = () => offer("all");
$("one").onclick = () => offer("one");
$("audio").onclick = () => offer("audio");
$("draft").onclick = () => {
  dialog.close();
  $("settings").click();
};
$("settings").addEventListener("click", stop);
$("cancel").onclick = $("discard").onclick = () => dialog.close();
dialog.oncancel = (e) => {
  if (busy) e.preventDefault();
};
$("config").onsubmit = async (e) => {
  e.preventDefault();
  busy = true;
  $("send").disabled = $("draft").disabled = $("cancel").disabled = true;
  $("error").textContent = "Generating…";
  try {
    if (scope === "audio") {
      for (let r of speechRows()) {
        if (!r.text.trim() || audio[r.ply]) continue;
        $("error").textContent =
          "Creating audio · cue " + (r.ply + 1) + " of " + speechRows().length;
        audio[r.ply] = await call(base + "/audio/" + r.ply, {
          version: project.version,
          settings: settings.settings,
        });
      }
      dialog.close();
      status("Audio ready");
    } else {
      const { segments, lesson } = await call(base + "/generate", {
        ply: scope === "one" ? idx : null,
        settings: settings.settings,
      });
      $("config").hidden = true;
      $("review").hidden = false;
      $("changes").replaceChildren(
        ...segments
          .flatMap((r) => [
            r,
            ...(lesson?.frames || []).filter((f) => f.anchor === r.ply),
          ])
          .map((r) => {
            let p = document.createElement("p");
            p.textContent =
              (r.kind ? "Analysis" : line[r.ply]?.san || "Intro") +
              " · " +
              (r.label || r.title) +
              " — " +
              (r.text || "Pause");
            return p;
          }),
      );
      $("apply").onclick = async () => {
        for (let r of segments) {
          doc.segments[r.ply] = r;
          doc.sources[r.ply] = settings.settings.provider;
        }
        if (scope === "all") {
          if (lesson) doc.lesson = lesson;
          else delete doc.lesson;
        }
        dialog.close();
        change();
        await refresh();
      };
    }
  } catch (e) {
    $("error").textContent = e.message;
  } finally {
    busy = false;
    $("send").disabled = $("draft").disabled = $("cancel").disabled = false;
    if (scope === "audio") {
      timeline();
      jump(idx);
    }
  }
};
async function init() {
  project = await call(base);
  doc = project.document;
  let [catalog, game] = await Promise.all([
    call("/catalog"),
    call("/game/" + project.game + ".json"),
  ]);
  g = catalog.games.find((x) => x.id === project.game);
  players = catalog.players;
  introNote = game.comment;
  line = [null, ...game.nodes.filter((n) => n.mainline)];
  $("name").textContent = project.title;
  $("cast").innerHTML =
    person("Black") +
    "<div>" +
    esc(g.h.Event) +
    "<br><small>" +
    esc(g.h.Date.slice(0, 4)) +
    " · R" +
    esc(g.h.Round) +
    "</small></div>" +
    person("White");
  $("pace").value = doc.pace;
  $("notice").textContent = $("announcement").value = doc.announcement;
  stage = await makeStage($("output"), g, players, doc);
  await refresh();
  status("Saved");
  checkEngine();
}
import { Chess } from "./motion/chess.js";
let stage,
  variationTimer,
  pollTimer,
  engineRunning = false;
function score(x) {
  return x.mate != null
    ? "M" + x.mate
    : (x.cp >= 0 ? "+" : "") + (x.cp / 100).toFixed(2);
}
function historical() {
  if (!idx) return stage.intro(t || 4);
  const n = line[idx],
    f = project.facts[idx - 1];
  const caption = f.caption;
  stage.board(
    f.position,
    [n.geometry.origin, n.geometry.destination],
    f.focus,
    n.number + (f.side === "white" ? ". " : "...") + n.san,
    doc.announcement || caption,
  );
}
function closeLine() {
  if (variationTimer != null) {
    clearTimeout(variationTimer);
    variationTimer = null;
    historical();
    $("returnLine").hidden = true;
  }
}
function playLine(option) {
  stop();
  const board = new Chess(line[idx].before_fen);
  const sequence = option.line
    .replace(/\d+\.+/g, " ")
    .trim()
    .split(/\s+/);
  let k = 0;
  function step() {
    if (k === sequence.length) return closeLine();
    const m = board.move(sequence[k++]);
    stage.board(
      board.fen(),
      [m.from, m.to],
      [],
      "Analysis",
      "If " + m.san + " · " + k + " / " + sequence.length,
    );
    variationTimer = setTimeout(step, 1150);
  }
  stage.board(board.fen(), [], [], "Analysis", "Possible line", {
    from: option.uci.slice(0, 2),
    to: option.uci.slice(2, 4),
  });
  $("returnLine").hidden = false;
  variationTimer = setTimeout(step, 1300);
}
function showEvidence() {
  closeLine();
  historical();
  const f = project.facts[idx - 1],
    e = f?.engine,
    box = $("analysisBox"),
    v = $("variations");
  v.replaceChildren();
  $("inspector").hidden = !f;
  if (f) {
    $("choice").value = doc.choices?.[idx] || "auto";
    $("choice").querySelector("[value=line]").disabled = !e || idx === 1;
    $("choice").querySelector("[value=arrow]").disabled =
      !e || idx === 1 || !e.options.some((o) => o.uci !== f.uci);
    const h = f.history;
    $("decision").textContent = [
      f.phase,
      f.treatment,
      "Priority " + f.priority,
      ...f.reasons,
    ].join(" · ");
    $("reason").textContent = [
      f.reference
        ? "Opening reference matched"
        : "No exact named or reference match",
      h
        ? "Earlier library games here: " +
          h.earlier_local_games +
          " · played " +
          h.played +
          " times " +
          h.common.map(([m, n]) => m + " (" + n + ")").join(", ")
        : "Date or history unavailable",
      f.note ? "PGN · " + f.note : "",
      f.balance,
      f.tempo,
      f.offer ? "Exchange · " + f.offer.response : "",
      f.precision,
      ...f.signals,
      f.arithmetic
        ? "Conditional exchange · " + f.arithmetic.attacker + " ≈ 3, rook ≈ 5"
        : "",
      e?.gap_cp != null
        ? "First to second · " +
          (e.gap_cp >= 9000 ? "mate involved" : e.gap_cp + " cp") +
          " · " +
          (e.rechecked ? "rechecked" : "initial search")
        : "",
      e ? "Estimated points lost · " + e.expected_points_lost_pct + "%" : "",
      f.strategy
        ? Object.entries(f.strategy)
            .map(
              ([color, items]) =>
                color +
                "\n" +
                Object.entries(items)
                  .filter(([k, v]) => v?.length)
                  .map(
                    ([k, v]) =>
                      k.replaceAll("_", " ") +
                      " · " +
                      (Array.isArray(v) ? v.join(", ") : v),
                  )
                  .join("\n"),
            )
            .join("\n\n")
        : "",
      ...(project.suggestion?.frames || [])
        .filter((s) => s.anchor === idx)
        .map((s) => "↳ " + s.title + " " + (s.reason || "")),
    ]
      .filter(Boolean)
      .join("\n");
  }
  let notes = (f?.focus || []).map(
    (x) =>
      x.piece +
      " " +
      x.origin +
      " " +
      x.kind +
      " " +
      x.target +
      " " +
      x.square +
      (x.pinned ? " (pinned)" : ""),
  );
  if (e) {
    notes.unshift(
      (e.pivot ? "◆ Turning point · " : "") +
        e.assessment +
        " · " +
        score(e.played) +
        " (White)\nPlayed " +
        (e.rank ? "#" + e.rank : "outside top " + e.options.length) +
        " · depth " +
        e.played.depth,
    );
    for (const [i, o] of e.options.entries()) {
      let b = document.createElement("button");
      b.textContent = "▷ " + (i + 1) + "   " + score(o) + "   " + o.line;
      b.onclick = () => playLine(o);
      v.append(b);
    }
  }
  box.textContent = notes.join("\n");
}
async function checkEngine(body) {
  clearTimeout(pollTimer);
  try {
    let r = await call(base + "/analysis", body);
    engineRunning = r.state === "running";
    $("generate").disabled = $("one").disabled = engineRunning;
    $("analyse").textContent = engineRunning
      ? "Cancel"
      : r.state === "missing"
        ? "Setup"
        : r.state === "ready"
          ? "Next pivot"
          : "Analyze game";
    $("engineState").textContent = {
      missing: "Stockfish unavailable",
      idle: "Local Stockfish",
      ready: r.name,
      running: "Analyzing " + r.done + " / " + project.facts.length,
      busy: "Analyzing another game",
      cancelled: "Cancelled",
      failed: "Search failed",
    }[r.state];
    $("analyse").disabled = r.state === "busy";
    if (r.state === "busy" || engineRunning)
      pollTimer = setTimeout(() => checkEngine(), 900);
    if (r.state === "missing")
      $("analyse").onclick = () =>
        alert(
          "Install Stockfish with Homebrew using brew install stockfish, then reload. Chess Studio checks /opt/homebrew/bin and /usr/local/bin. Without it, only board evidence is available.",
        );
    else if (r.state === "ready") {
      if (!project.facts[0]?.engine) {
        const current = await call(base);
        project.facts = current.facts;
        project.suggestion = current.suggestion;
        timeline();
        paint();
        progress();
      }
      let pivots = project.facts
        .filter((x) => x.engine?.pivot)
        .map((x) => x.ply);
      $("analyse").disabled = !pivots.length;
      $("analyse").textContent = pivots.length
        ? "Next pivot · " + pivots.length
        : "Analyzed";
      $("analyse").onclick = () =>
        jump(pivots.find((i) => i > idx) || pivots[0]);
    } else $("analyse").onclick = () => checkEngine({ cancel: engineRunning });
  } catch (e) {
    status(e.message, true);
  }
}
$("returnLine").onclick = closeLine;
for (let k of ["white", "black"])
  $("flip" + k).onclick = () => {
    stage.flip(k);
    showEvidence();
  };
init().catch((e) => status(e.message, true));

$("teach").onclick = async () => {
  stop();
  if (!doc.lesson) {
    delete doc.noTrack;
    doc.lesson = project.suggestion;
    change();
    await refresh();
  }
  const next = steps.find((s) => s.anchor !== idx && s.start > t) || steps[0];
  seek(next.start, true);
};
$("omit").onclick = async () => {
  stop();
  delete doc.lesson;
  doc.noTrack = true;
  change();
  await refresh();
};

$("choice").onchange = async () => {
  stop();
  doc.choices ??= {};
  if ($("choice").value === "auto") delete doc.choices[idx];
  else doc.choices[idx] = $("choice").value;
  if (doc.choices[idx] === "line")
    for (const k in doc.choices)
      if (+k !== idx && doc.choices[k] === "line") delete doc.choices[k];
  if (["arrow", "line"].includes(doc.choices[idx])) delete doc.noTrack;
  change();
  try {
    await flush();
    let current = await call(base);
    project.facts = current.facts;
    project.suggestion = current.suggestion;
    timeline();
    jump(idx);
  } catch (e) {
    status(e.message, true);
  }
};
$("speed").onchange = () => {
  stop();
  doc.bookSeconds = Math.max(0.5, Math.min(4, +$("speed").value || 1.25));
  retime();
  jump(idx);
};
