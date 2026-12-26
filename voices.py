import hashlib, io, json, http.client, ssl, subprocess, sys, tempfile, wave, re
from pathlib import Path
from contextlib import closing
from functools import lru_cache
from flask import request, abort, Response
import certifi

OLD_BRIEF = "Open with a question about the players’ plans. Introduce the event and round. Explain key decisions for club players. Draw on the annotator’s observations, attribute their opinions, and distinguish alternatives from moves actually played. Use conversational English. Let quiet moves breathe. Avoid spoilers."
DEFAULTS = dict(
    provider="DeepSeek",
    deepseek="deepseek-v4-flash",
    gemini="gemini-2.5-flash",
    temperature=0.6,
    brief=Path(__file__).with_name("narrator.txt").read_text(),
    engine="Mac",
    macVoice="Default",
    rate=150,
    openVoice="coral",
    direction="Speak clearly, warmly and naturally, like a chess coach.",
)


def preferences(db):
    with closing(db()) as c:
        r = c.execute("select body from preferences where id=1").fetchone()
        saved = json.loads(r[0]) if r else {}
        if saved.get("brief") == OLD_BRIEF:
            saved.pop("brief")
        return DEFAULTS | saved


@lru_cache
def installed():
    if sys.platform != "darwin":
        return []
    try:
        lines = subprocess.check_output(
            ["/usr/bin/say", "-v", "?"], text=True, timeout=10
        ).splitlines()
        return [
            m[1].strip()
            for line in lines
            if (m := re.match(r"^(.+?)\s+[a-zA-Z]{2,3}[-_]\w+\s+#", line))
        ]
    except (OSError, subprocess.SubprocessError):
        return []


def sound_id(p, text):
    selection = (
        [p["macVoice"], p["rate"]]
        if p["engine"] == "Mac"
        else ["gpt-4o-mini-tts", p["openVoice"], p["direction"]]
    )
    return hashlib.sha256(
        json.dumps([p["engine"], selection, text]).encode()
    ).hexdigest()


def synth(p, text, token):
    if p["engine"] == "Mac":
        if sys.platform != "darwin":
            raise ValueError(
                "Choose OpenAI audio or open this project in Chess Studio on your Mac."
            )
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "speech.wav"
            cmd = [
                "/usr/bin/say",
                "-r",
                str(p["rate"]),
                "-o",
                str(out),
                "--file-format=WAVE",
                "--data-format=LEI16@22050",
            ]
            if p["macVoice"] != "Default":
                cmd += ["-v", p["macVoice"]]
            subprocess.run(
                cmd,
                input=text.replace("[[", "").encode(),
                capture_output=True,
                check=True,
                timeout=90,
            )
            return out.read_bytes()
    if not token:
        raise ValueError("Add your OpenAI audio key in Settings.")
    body = dict(
        model="gpt-4o-mini-tts",
        voice=p["openVoice"],
        input=text,
        response_format="wav",
        instructions=p["direction"],
    )
    with closing(
        http.client.HTTPSConnection(
            "api.openai.com",
            timeout=120,
            context=ssl.create_default_context(cafile=certifi.where()),
        )
    ) as conn:
        conn.request(
            "POST",
            "/v1/audio/speech",
            json.dumps(body).encode(),
            {"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        )
        res = conn.getresponse()
        if res.status != 200:
            raise ValueError(
                f"Audio provider returned HTTP {res.status}. Check key, quota or segment length."
            )
        return res.read(32000000)


def speech_rows(project):
    doc = json.loads(project["document"])
    rows = list(doc["segments"])
    for frame in doc.get("lesson", {}).get("frames", []):
        rows.append(dict(ply=len(rows), text=frame["text"]))
    return rows


def setup(app, db, fetch):
    tokens = {}

    @app.post("/preferences/test")
    def test_access():
        provider = request.json.get("provider")
        routes = {
            "DeepSeek": ("api.deepseek.com", "/models"),
            "Gemini": ("generativelanguage.googleapis.com", "/v1beta/models"),
            "OpenAI": ("api.openai.com", "/v1/models"),
        }
        if provider not in routes:
            abort(400)
        key = request.json.get("key") or tokens.get(provider, "")
        if not re.fullmatch(r"[!-~]{1,500}", key):
            return dict(error="Enter a valid key first."), 400
        host, path = routes[provider]
        headers = (
            {"x-goog-api-key": key}
            if provider == "Gemini"
            else {"Authorization": "Bearer " + key}
        )
        try:
            with closing(
                http.client.HTTPSConnection(
                    host,
                    timeout=15,
                    context=ssl.create_default_context(cafile=certifi.where()),
                )
            ) as conn:
                conn.request("GET", path, headers=headers)
                r = conn.getresponse()
                if r.status != 200:
                    return (
                        dict(
                            error=f"{provider} returned HTTP {r.status}. Check key and permissions."
                        ),
                        502,
                    )
                payload = json.loads(r.read(3000000))
                if not isinstance(payload, dict) or not (
                    payload.get("models") or payload.get("data")
                ):
                    return dict(error="No accessible models returned."), 502
                return dict(
                    message=provider
                    + " returned its model list. Generation has not been tested."
                )
        except (OSError, http.client.HTTPException, ValueError):
            return dict(error="Could not retrieve provider models."), 502

    @app.get("/preferences")
    def get_settings():
        return dict(
            settings=preferences(db),
            configured=list(tokens),
            voices=installed(),
            mac=sys.platform == "darwin",
        )

    @app.post("/preferences")
    def update():
        body = request.json
        p = {k: body["settings"][k] for k in DEFAULTS}
        if (
            p["engine"] not in ("Mac", "OpenAI")
            or p["provider"] not in ("DeepSeek", "Gemini")
            or not 0 <= p["temperature"] <= 2
            or not 80 <= p["rate"] <= 240
            or not p["brief"].strip()
        ):
            abort(400)
        if p["macVoice"] not in ["Default", *installed()]:
            abort(400)
        for k, v in body.get("keys", {}).items():
            if k not in ("DeepSeek", "Gemini", "OpenAI") or (
                v and not re.fullmatch(r"[!-~]{1,500}", v)
            ):
                abort(400)
        with closing(db()) as c, c:
            c.execute(
                "insert or replace into preferences values(1,?)", (json.dumps(p),)
            )
        for k, v in body.get("keys", {}).items():
            if v:
                tokens[k] = v
            else:
                tokens.pop(k, None)
        return get_settings()

    @app.get("/productions/<int:pid>/audio")
    def manifest(pid):
        p = preferences(db)
        result = {}
        with closing(db()) as c:
            for row in speech_rows(fetch(pid)):
                key = sound_id(p, row["text"])
                a = c.execute(
                    "select duration from speech where hash=?", (key,)
                ).fetchone()
                if a:
                    result[row["ply"]] = dict(hash=key, duration=a[0])
        return result

    @app.post("/productions/<int:pid>/audio/<int:ply>")
    def make(pid, ply):
        project = fetch(pid)
        p = preferences(db)
        if request.json.get("version") != project["version"] or p != request.json.get(
            "settings"
        ):
            return (
                dict(error="Project or settings changed. Reload before generating."),
                409,
            )
        rows = speech_rows(project)
        if ply >= len(rows) or not rows[ply]["text"].strip():
            abort(400)
        text = rows[ply]["text"]
        key = sound_id(p, text)
        with closing(db()) as c:
            a = c.execute("select duration from speech where hash=?", (key,)).fetchone()
            if a:
                return dict(hash=key, duration=a[0])
        try:
            wav = synth(p, text, tokens.get("OpenAI"))
            with wave.open(io.BytesIO(wav)) as w:
                duration = len(w.readframes(w.getnframes())) / (
                    w.getsampwidth() * w.getnchannels() * w.getframerate()
                )
            if duration <= 0:
                raise wave.Error()
        except ValueError as e:
            return dict(error=str(e)), 422
        except (
            OSError,
            http.client.HTTPException,
            subprocess.SubprocessError,
            wave.Error,
            EOFError,
        ):
            return (
                dict(
                    error="Could not create playable audio. Check voice settings and retry."
                ),
                502,
            )
        with closing(db()) as c, c:
            c.execute(
                "insert or ignore into speech values(?,?,?)", (key, duration, wav)
            )
        return dict(hash=key, duration=duration)

    @app.get("/speech/<key>")
    def audio(key):
        with closing(db()) as c:
            r = c.execute("select wav from speech where hash=?", (key,)).fetchone()
            if not r:
                abort(404)
            return Response(r[0], mimetype="audio/wav")

    return tokens
