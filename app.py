from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, request, send_file

from main import run_research

app = Flask(__name__)
jobs: dict[str, dict[str, Any]] = {}
jobs_lock = threading.Lock()


def update_job(job_id: str, message: str, percent: int) -> None:
    with jobs_lock:
        job = jobs.get(job_id)
        if job is not None:
            job["message"] = message
            job["percent"] = percent


def research_job(job_id: str, company: str) -> None:
    try:
        report_path, brief, sources = run_research(
            company,
            progress=lambda message, percent: update_job(job_id, message, percent),
        )
        with jobs_lock:
            jobs[job_id].update(
                status="complete",
                message="Research complete",
                percent=100,
                completed_at=datetime.now(timezone.utc).isoformat(),
                brief=brief,
                sources=[
                    {
                        "source_id": source.source_id,
                        "title": source.title,
                        "url": source.url,
                        "snippet": source.snippet,
                        "retrieval_status": source.retrieval_status,
                    }
                    for source in sources
                ],
                report_path=str(report_path.resolve()),
            )
    except Exception as exc:
        with jobs_lock:
            jobs[job_id].update(
                status="failed",
                message="We couldn't finish this research",
                error=str(exc),
                completed_at=datetime.now(timezone.utc).isoformat(),
            )


@app.get("/")
def home():
    return send_file(Path(__file__).with_name("index.html"))


@app.post("/api/research")
def start_research():
    payload = request.get_json(silent=True) or {}
    company = str(payload.get("company", "")).strip()
    if not company:
        return jsonify(error="Enter a company or organization name to get started."), 400
    if len(company) > 120:
        return jsonify(error="Please keep the name under 120 characters."), 400

    job_id = uuid.uuid4().hex
    with jobs_lock:
        jobs[job_id] = {
            "id": job_id,
            "company": company,
            "status": "running",
            "message": "Getting research ready",
            "percent": 2,
            "started_at": datetime.now(timezone.utc).isoformat(),
        }
    threading.Thread(target=research_job, args=(job_id, company), daemon=True).start()
    return jsonify(id=job_id), 202


@app.get("/api/research/<job_id>")
def get_research(job_id: str):
    with jobs_lock:
        job = jobs.get(job_id)
        if job is None:
            return jsonify(error="This research session could not be found."), 404
        response = {key: value for key, value in job.items() if key != "report_path"}
    return jsonify(response)


@app.get("/api/research/<job_id>/download")
def download_report(job_id: str):
    with jobs_lock:
        job = jobs.get(job_id)
        report_path = job.get("report_path") if job else None
        company = job.get("company", "business-research") if job else "business-research"
    if not report_path or not Path(report_path).is_file():
        return jsonify(error="The report is not ready to download."), 404
    return send_file(
        report_path,
        as_attachment=True,
        download_name=f"{company} business brief.md",
        mimetype="text/markdown",
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
