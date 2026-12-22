async function call(url, body) {
  const r = await fetch(
    url,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "X-Studio": "1", "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  if (!r.ok)
    throw Error(
      (await r.json().catch(() => ({}))).error ||
        (r.status === 409
          ? "Newer changes exist. Reload this project."
          : "Request failed. Check your settings."),
    );
  return r.json();
}
const prefs = document.createElement("dialog");
prefs.id = "preferences";
prefs.innerHTML = `<form><button type="button" id="dismiss" style="float:right">✕</button><h2>Studio settings</h2>
<p>Used for all new narration and audio. Existing scripts stay unchanged.</p>
<nav><button type="button" class="primary">Narrator</button><button type="button">Text to speech</button><button type="button">Playback</button></nav>
<div class="pane"><label>Narrator AI<select id="provider"><option>DeepSeek</option><option>Gemini</option></select></label>
<small id="address"></small>
<div class="pair"><label>Model<input id="model" maxlength="100" required></label><label>Temperature <output id="heat"></output><input type="range" id="temperature" min="0" max="2" step=".1"></label></div>
<label>API key<input type="password" autocomplete="off" id="apiKey"></label><button id="testAI" type="button">Test connection</button><small id="aiResult"></small>
<label>Global commentary prompt<textarea id="brief" required rows="6" maxlength="12000"></textarea></label>
<p>Every request includes the selected game, move facts, annotator and available PGN comments, including notes on alternative lines.</p></div>
<div class="pane" hidden><label>Speech provider<select id="engine"><option value="Mac">macOS · Offline</option><option value="OpenAI">OpenAI · gpt-4o-mini-tts</option></select></label>
<div id="localVoice"><label>Installed voice<select id="macVoice"></select></label><label>Words per minute<input type="number" id="rate" min="80" max="240"></label><p id="localHint"></p></div>
<div id="cloudVoice"><small>api.openai.com/v1/audio/speech</small><label>Voice<select id="openVoice"></select></label><label>Voice instructions<textarea id="direction" rows="3"></textarea></label><label>OpenAI API key<input type="password" autocomplete="off" id="voiceKey"></label><button id="testVoice" type="button">Test connection</button><small id="voiceResult"></small></div>
<p>Changing voice settings requires regenerating audio. Unchanged clips are reused.</p></div>
<div class="pane" hidden><label>Dashboard board playback<select id="speed"><option value="450">Fast</option><option value="900">Normal</option><option value="1800">Slow</option></select></label></div>
<p>Keys stay in memory until you quit Chess Studio. No API requests are made when saving.</p><p id="prefError"></p><div class="pair"><button id="forget" type="button">Clear session keys</button><button class="primary">Save settings</button></div></form>`;
document.body.append(prefs);
const pref = (k) => prefs.querySelector("#" + k);
const settingsButton = document.getElementById("settings");
function summaryOf(p) {
  return (
    p.provider +
    " · " +
    (p.engine === "Mac" ? "Mac / " + p.macVoice : "OpenAI / " + p.openVoice)
  );
}
function describe(p) {
  if (document.getElementById("defaults"))
    document.getElementById("defaults").textContent = summaryOf(p) + "  ›";
}
settingsButton.onclick = async () => {
  const { settings: p, configured, voices, mac } = await call("/preferences");
  let keys = {},
    provider = p.provider;
  const tabs = [...prefs.querySelectorAll("nav button")];
  tabs.forEach(
    (b, i) =>
      (b.onclick = () => {
        tabs.forEach((t) => t.classList.toggle("primary", t === b));
        prefs.querySelectorAll(".pane").forEach((v, j) => (v.hidden = i !== j));
      }),
  );
  tabs[0].click();
  pref("macVoice").replaceChildren(
    ...["Default", ...voices].map((v) => new Option(v, v)),
  );
  pref("openVoice").replaceChildren(
    ..."coral alloy ash ballad echo fable nova onyx sage shimmer verse marin cedar"
      .split(" ")
      .map((v) => new Option(v, v)),
  );
  const fields = [
    "temperature",
    "brief",
    "engine",
    "macVoice",
    "rate",
    "direction",
    "openVoice",
  ];
  for (let k of fields) pref(k).value = p[k];
  pref("speed").value = localStorage.speed || 900;
  pref("localHint").textContent = mac
    ? "Uses installed Mac voices. No prompt or key needed."
    : "Mac voices require the Mac app.";
  pref("engine").onchange = () => {
    pref("localVoice").hidden = pref("engine").value !== "Mac";
    pref("cloudVoice").hidden = !pref("localVoice").hidden;
  };
  pref("engine").onchange();
  pref("temperature").oninput = () =>
    (pref("heat").textContent = pref("temperature").value);
  pref("temperature").oninput();
  pref("provider").value = provider;
  const placeholder = (k) =>
    configured.includes(k) ? "Key saved for this session" : "Enter key";
  for (const [btn, field, out] of [
    ["testAI", "apiKey", "aiResult"],
    ["testVoice", "voiceKey", "voiceResult"],
  ]) {
    pref(out).textContent = "";
    pref(btn).onclick = async () => {
      pref(btn).disabled = true;
      pref(out).textContent = " Checking…";
      try {
        const r = await call("/preferences/test", {
          provider: btn === "testAI" ? provider : "OpenAI",
          key: pref(field).value.trim(),
        });
        pref(out).textContent = " " + r.message;
      } catch (e) {
        pref(out).textContent = " " + e.message;
      } finally {
        pref(btn).disabled = false;
      }
    };
  }
  function display() {
    pref("aiResult").textContent = "";
    pref("address").textContent =
      provider === "DeepSeek"
        ? "api.deepseek.com/chat/completions"
        : "generativelanguage.googleapis.com/v1beta/models";
    pref("model").value = p[provider.toLowerCase()];
    pref("apiKey").value = keys[provider] || "";
    pref("apiKey").placeholder = placeholder(provider);
  }
  function collect() {
    p[provider.toLowerCase()] = pref("model").value.trim();
    if (pref("apiKey").value.trim())
      keys[provider] = pref("apiKey").value.trim();
  }
  pref("provider").onchange = () => {
    collect();
    provider = pref("provider").value;
    display();
  };
  pref("voiceKey").placeholder = placeholder("OpenAI");
  display();
  pref("dismiss").onclick = () => prefs.close();
  pref("prefError").textContent = "";
  pref("forget").onclick = () => {
    keys = { OpenAI: "", Gemini: "", DeepSeek: "" };
    pref("apiKey").value = pref("voiceKey").value = "";
    pref("prefError").textContent = "Save settings to clear all session keys.";
  };
  prefs.onclose = () => {
    keys = {};
    pref("voiceKey").value = pref("apiKey").value = "";
  };
  prefs.querySelector("form").onsubmit = async (e) => {
    e.preventDefault();
    collect();
    p.provider = provider;
    for (let k of fields)
      p[k] = ["temperature", "rate"].includes(k)
        ? Number(pref(k).value)
        : pref(k).value;
    if (pref("voiceKey").value.trim())
      keys.OpenAI = pref("voiceKey").value.trim();
    try {
      await call("/preferences", { settings: p, keys });
      localStorage.speed = pref("speed").value;
      describe(p);
      prefs.close();
      window.dispatchEvent(new Event("preferencesChanged"));
    } catch (err) {
      pref("prefError").textContent = err.message;
    }
  };
  prefs.showModal();
};
if (document.getElementById("defaults")) {
  document.getElementById("defaults").onclick = () => settingsButton.click();
  call("/preferences").then((x) => describe(x.settings));
}
