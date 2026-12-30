"""Local Flask page for FinRAG (no external network calls when model is cached)."""

from __future__ import annotations

import argparse
import json
import mimetypes
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from finrag.paths import CHUNKS, EXTRACTION, PDFS, PROCESSED, ROOT, WEB  # noqa: E402
    from finrag.retrieval import HybridIndex, load_chunks  # noqa: E402
    from finrag.answer import answer_question  # noqa: E402
else:
    from .paths import CHUNKS, EXTRACTION, PDFS, PROCESSED, ROOT, WEB
    from .retrieval import HybridIndex, load_chunks
    from .answer import answer_question

_state: dict[str, Any] = {}


def get_index() -> HybridIndex:
    if "index" not in _state:
        import numpy as np
        chunks = load_chunks(CHUNKS)
        emb = np.load(PROCESSED / "embeddings.npy")
        meta = json.loads((PROCESSED / "index_meta.json").read_text(encoding="utf-8"))
        _state["index"] = HybridIndex(chunks, emb, cache_dir=ROOT / ".models", model_name=meta["model"])
        _state["chunks"] = chunks
    return _state["index"]


def create_app():
    from flask import Flask, jsonify, render_template, request, send_from_directory
    app = Flask(__name__, template_folder=str(WEB / "templates"), static_folder=str(WEB / "static"))
    app.config["JSON_AS_ASCII"] = False

    @app.get("/")
    def home():
        return render_template("index.html")

    @app.get("/api/status")
    def status():
        return jsonify(_status_payload())

    @app.post("/api/ask")
    def ask():
        data = request.get_json(silent=True) or {}
        q = str(data.get("question", "")).strip()
        retriever = str(data.get("retriever", "hybrid"))
        company = data.get("company") or None
        if not q:
            return jsonify({"error": "请输入问题"}), 400
        if len(q) > 180:
            return jsonify({"error": "问题请控制在 180 字内"}), 400
        try:
            out = answer_question(get_index(), q, retriever=retriever, scope=company)
            return jsonify(out)
        except Exception as exc:  # local teaching app: show the cause, but do not expose env or keys
            app.logger.exception("ask failed")
            return jsonify({"error": f"{type(exc).__name__}: {exc}"}), 500

    @app.get("/source/<code>.pdf")
    def source(code: str):
        # Sourced only from the fixed manifest directory. Browser honours #page=N.
        match = list(PDFS.glob(f"{code}_*.pdf"))
        if not match:
            return "PDF not present locally. Run python src/finrag/download_reports.py first.", 404
        return send_from_directory(str(PDFS), match[0].name, mimetype="application/pdf")

    @app.get("/health")
    def health():
        return jsonify({"ok": True})

    return app


def _status_payload() -> dict[str, Any]:
    ex = json.loads(EXTRACTION.read_text(encoding="utf-8")) if EXTRACTION.exists() else {}
    try:
        import importlib.metadata as md
        fastembed_version = md.version("fastembed")
    except Exception:
        fastembed_version = "not installed"
    meta = {}
    if (PROCESSED / "index_meta.json").exists():
        meta = json.loads((PROCESSED / "index_meta.json").read_text(encoding="utf-8"))
    return {"ok": True, "companies": [x["company"] for x in ex.get("per_report", [])],
            "stats": {"companies": len(ex.get("per_report", [])), "pdf_pages": ex.get("pdf_pages", 0),
                      "chunks": ex.get("total", 0), "text_chunks": ex.get("text_chunks", 0),
                      "table_chunks": ex.get("table_chunks", 0), "tables": ex.get("tables", 0),
                      "table_rows": ex.get("table_rows", 0)},
            "retrievers": ["hybrid", "bm25", "dense"], "llm_used": False,
            "embedding_model": meta.get("model", "BAAI/bge-small-zh-v1.5"),
            "embedding_backend": meta.get("backend", "fastembed"),
            "fastembed": fastembed_version}


def serve_stdlib(host: str = "127.0.0.1", port: int = 8765) -> None:
    """Zero-dependency fallback when Flask is not installed.

    It exposes the exact same JSON API and static assets as the Flask adapter.
    This is useful on locked-down teaching laptops and keeps the demo portable.
    """
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        server_version = "FinRAG/1.0"

        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send(self, code: int, payload: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)

        def _json(self, code: int, obj: Any) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def do_GET(self) -> None:  # noqa: N802
            path = unquote(urlsplit(self.path).path)
            try:
                if path in ("/", "/index.html"):
                    self._send(200, (WEB / "templates" / "index.html").read_bytes(), "text/html; charset=utf-8")
                elif path == "/api/status":
                    self._json(200, _status_payload())
                elif path == "/health":
                    self._json(200, {"ok": True})
                elif path.startswith("/static/"):
                    target = (WEB / "static" / path[len("/static/"):]).resolve()
                    if not target.is_relative_to((WEB / "static").resolve()) or not target.is_file():
                        self._json(404, {"error": "not found"})
                        return
                    mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
                    if mime.startswith("text/") or mime in ("application/javascript", "application/json"):
                        mime += "; charset=utf-8"
                    self._send(200, target.read_bytes(), mime)
                elif re.fullmatch(r"/source/\d{6}\.pdf", path):
                    code = path.split("/")[-1].split(".")[0]
                    match = list(PDFS.glob(f"{code}_*.pdf"))
                    if not match:
                        self._send(404, "PDF not present locally. Run the download script first.".encode("utf-8"), "text/plain; charset=utf-8")
                        return
                    self._send(200, match[0].read_bytes(), "application/pdf")
                else:
                    self._json(404, {"error": "not found"})
            except Exception as exc:
                self._json(500, {"error": f"{type(exc).__name__}: {exc}"})

        def do_POST(self) -> None:  # noqa: N802
            path = urlsplit(self.path).path
            if path != "/api/ask":
                self._json(404, {"error": "not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length > 20000:
                    self._json(413, {"error": "请求过大"})
                    return
                data = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                q = str(data.get("question", "")).strip()
                if not q:
                    self._json(400, {"error": "请输入问题"})
                    return
                if len(q) > 180:
                    self._json(400, {"error": "问题请控制在 180 字内"})
                    return
                out = answer_question(get_index(), q, retriever=str(data.get("retriever", "hybrid")),
                                      scope=data.get("company") or None)
                self._json(200, out)
            except Exception as exc:
                self._json(500, {"error": f"{type(exc).__name__}: {exc}"})

        do_HEAD = do_GET

    srv = ThreadingHTTPServer((host, port), Handler)
    print(f"FinRAG (stdlib server) listening at http://{host}:{port}", flush=True)
    srv.serve_forever()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    try:
        app = create_app()
    except ImportError as exc:
        if "flask" not in str(exc).lower():
            raise
        print("Flask not installed; using the bundled stdlib HTTP adapter.", flush=True)
        serve_stdlib(host=args.host, port=args.port)
    else:
        app.run(host=args.host, port=args.port, debug=False, use_reloader=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
