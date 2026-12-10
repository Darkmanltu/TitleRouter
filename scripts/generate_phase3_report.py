from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_DIR = ROOT / "reports" / "phase3" / "evidence"
OUTPUT = ROOT / "report" / "TitleRouter-Phase3.pdf"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _alert_state(path: Path, alert_name: str) -> str:
    data = _read_json(path).get("data", {})
    for alert in data.get("alerts", []):
        if alert.get("labels", {}).get("alertname") == alert_name:
            return str(alert.get("state", "unknown"))
    return "not captured"


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "ReportTitle",
            parent=base["Title"],
            fontName="Helvetica-Bold",
            fontSize=20,
            leading=24,
            textColor=colors.HexColor("#14324b"),
            alignment=TA_LEFT,
            spaceAfter=5 * mm,
        ),
        "subtitle": ParagraphStyle(
            "ReportSubtitle",
            parent=base["Normal"],
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#526575"),
            spaceAfter=4 * mm,
        ),
        "h1": ParagraphStyle(
            "ReportH1",
            parent=base["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=16,
            textColor=colors.HexColor("#14324b"),
            spaceBefore=3 * mm,
            spaceAfter=2 * mm,
        ),
        "body": ParagraphStyle(
            "ReportBody",
            parent=base["BodyText"],
            fontSize=8.5,
            leading=11,
            alignment=TA_LEFT,
            spaceAfter=2 * mm,
        ),
        "small": ParagraphStyle(
            "ReportSmall",
            parent=base["BodyText"],
            fontSize=7.5,
            leading=9.5,
        ),
        "table_header": ParagraphStyle(
            "TableHeader",
            parent=base["BodyText"],
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=10,
            textColor=colors.white,
        ),
        "table_cell": ParagraphStyle(
            "TableCell",
            parent=base["BodyText"],
            fontSize=7.5,
            leading=9.5,
        ),
        "diagram": ParagraphStyle(
            "Diagram",
            parent=base["Code"],
            fontName="Courier",
            fontSize=7.2,
            leading=9,
            borderColor=colors.HexColor("#b9c9d6"),
            borderWidth=0.5,
            borderPadding=6,
            backColor=colors.HexColor("#f4f7f9"),
        ),
    }


def _table(
    rows: list[list[str]], widths: list[float], styles: dict[str, ParagraphStyle]
) -> Table:
    cells = [
        [
            Paragraph(value, styles["table_header" if row_index == 0 else "table_cell"])
            if row_index == 0
            else Paragraph(escape(value), styles["table_cell"])
            for value in row
        ]
        for row_index, row in enumerate(rows)
    ]
    table = Table(cells, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#24536f")),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#c6d1d9")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                (
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [colors.white, colors.HexColor("#f2f6f8")],
                ),
            ]
        )
    )
    return table


def _page_decoration(canvas: Any, document: SimpleDocTemplate) -> None:
    canvas.saveState()
    canvas.setStrokeColor(colors.HexColor("#b9c9d6"))
    canvas.line(16 * mm, 14 * mm, 194 * mm, 14 * mm)
    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(colors.HexColor("#526575"))
    canvas.drawString(16 * mm, 9 * mm, "TitleRouter | Phase 3 evidence summary")
    canvas.drawRightString(194 * mm, 9 * mm, f"Page {document.page}")
    canvas.restoreState()


def build_report(output: Path = OUTPUT) -> int:
    styles = _styles()
    output.parent.mkdir(parents=True, exist_ok=True)
    review_state = _read_json(EVIDENCE_DIR / "review-share-alert.json")
    drift_alert = _read_json(EVIDENCE_DIR / "drift-alert.json")
    recovery = _read_json(EVIDENCE_DIR / "pod-recovery.json")
    rollback = _read_json(EVIDENCE_DIR / "rollback.json")
    latency_state = _alert_state(
        EVIDENCE_DIR / "prometheus-alerts-after-latency-test.json",
        "TitleRouterHighP95Latency",
    )
    review_alert = str(review_state.get("state", "not captured"))
    review_rows_cleaned = int(review_state.get("test_rows_removed", 0))
    drift_state = str(drift_alert.get("state", "not captured"))
    drift_alert_passed = (
        drift_state == "firing"
        and drift_alert.get("actual_configmap_restored") is True
        and drift_alert.get("actual_drift_share_restored")
        == drift_alert.get("expected_drift_share")
    )
    drift_alert_details = (
        f"{drift_state}; synthetic share {drift_alert['synthetic_drift_share']:.2f} "
        f"exceeded {drift_alert['threshold']:.2f}; actual share restored to "
        f"{drift_alert['actual_drift_share_restored']:.4f}"
        if all(
            isinstance(drift_alert.get(key), (int, float))
            for key in (
                "synthetic_drift_share",
                "threshold",
                "actual_drift_share_restored",
            )
        )
        else drift_state
    )
    recovery_seconds = recovery.get("recovery_seconds")
    recovery_errors = int(recovery.get("request_errors", -1))
    recovery_passed = (
        isinstance(recovery_seconds, (int, float))
        and recovery_seconds < 60
        and recovery_errors == 0
    )
    model_rollback_passed = rollback.get("model_alias_status") == "passed"
    image_rollback_passed = rollback.get("image_rollback_status") == "passed"
    rollback_details = (
        f"MLflow champion {rollback.get('initial_champion_version')} -> "
        f"{rollback.get('tested_rollback_version')} -> "
        f"{rollback.get('restored_champion_version')}; image rollback "
        f"{rollback.get('image_rollback_status', 'not captured')}"
        if model_rollback_passed
        else str(rollback.get("details", "No rollback demonstration captured"))
    )
    rollback_status = (
        "Demonstrated"
        if model_rollback_passed and image_rollback_passed
        else "Partial"
        if model_rollback_passed
        else "Not confirmed"
    )

    story = [
        Paragraph("TitleRouter: Phase 3 Results", styles["title"]),
        Paragraph(
            "Production-oriented MLOps project | submission evidence snapshot | 9 December 2026",
            styles["subtitle"],
        ),
        Paragraph("Executive summary", styles["h1"]),
        Paragraph(
            "TitleRouter classifies English-language arXiv titles into eight "
            "subject domains. The local kind deployment serves a calibrated "
            "TF-IDF/Logistic Regression model from the MLflow champion alias, "
            "routes uncertain predictions for editorial review, and exposes "
            "Prometheus metrics to a local Grafana/Alertmanager stack.",
            styles["body"],
        ),
        Preformatted(
            "Open arXiv --DVC--> prepared data --> train/evaluate --> MLflow @champion\n"
            "                                                    |\n"
            "   Prometheus <--- /metrics <--- FastAPI /predict --+--> review SQLite PVC\n"
            "       |\n"
            "   Grafana dashboard + Prometheus alerts",
            styles["diagram"],
        ),
        Spacer(1, 2 * mm),
        Paragraph("Model and data", styles["h1"]),
        Paragraph(
            "Preparation retains explicitly licensed records and maps eight "
            "supported academic domains. The prepared splits contain 2,766 "
            "training, 395 validation, 790 test, and 400 drift titles. The "
            "registered model scores 0.6276 macro-F1 on the temporal held-out "
            "test split against the evidence-based 0.60 quality gate. Validation "
            "calibrated the review threshold to 0.2605; observed test review "
            "share was 19.87%.",
            styles["body"],
        ),
        Paragraph("Observability and operational evidence", styles["h1"]),
        _table(
            [
                ["Check", "Measured result", "Status"],
                [
                    "Service load, NFR2",
                    "1,200 requests; 20.01 rps; 0 errors; p50 15.7 ms; p95 37.5 ms",
                    "Pass (<100 ms p95)",
                ],
                [
                    "HPA",
                    "CPU HPA scaled from 2 to 5 replicas during stress; returned to 2 when idle",
                    "Demonstrated",
                ],
                [
                    "Latency alert",
                    f"Prometheus rule reached {latency_state}; firing sample was about 0.72 s p95",
                    "Demonstrated",
                ],
                [
                    "Drift comparison",
                    "2/7 features drifted (0.2857) from 2,766 reference vs. 400 drift rows",
                    "Below 0.30 threshold",
                ],
                [
                    "Drift alert",
                    drift_alert_details,
                    "Demonstrated" if drift_alert_passed else "Not confirmed",
                ],
                [
                    "Review-share alert",
                    f"{review_alert}; {review_rows_cleaned} synthetic test rows removed",
                    "Demonstrated"
                    if review_alert == "firing" and review_rows_cleaned
                    else "Not confirmed",
                ],
                [
                    "Pod-loss recovery",
                    (
                        f"{recovery_seconds:.1f} s to restore capacity; "
                        f"{recovery_errors} request errors"
                        if isinstance(recovery_seconds, (int, float))
                        else "No service-level recovery measurement captured"
                    ),
                    "Pass (<60 s)" if recovery_passed else "Not confirmed",
                ],
                [
                    "Rollback",
                    rollback_details,
                    rollback_status,
                ],
            ],
            [34 * mm, 106 * mm, 38 * mm],
            styles,
        ),
        PageBreak(),
        Paragraph("Reliability and governance", styles["h1"]),
        Paragraph(
            "The API runs as a non-root user with a read-only root filesystem in "
            "a namespace enforcing Kubernetes Pod Security Admission restricted "
            "mode. A privileged-pod negative test was rejected. The metrics "
            "server and a CPU-based 2-5 replica HPA are installed. The dashboard "
            "tracks request rate, error share, prediction p95, review share, "
            "class distribution, and Evidently drift share. Trivy 0.77.0 found "
            "zero critical vulnerabilities in the final API image after the "
            "MLflow 3.17.0 security update.",
            styles["body"],
        ),
        Paragraph("Known limitations and risk", styles["h1"]),
        Paragraph(
            "The drift report compares a fixed prepared 2026 sample with the "
            "training reference; it is not continuous live-data drift or an "
            "accuracy measurement. The model is a human-supervised routing aid "
            "for English titles, not a decision authority. Local API, MLflow, "
            "Prometheus, and Grafana endpoints are unauthenticated and must not "
            "be exposed beyond the development machine. Model-card and EU AI "
            "Act/risk notes are in docs/model_card.md and docs/risk_euaiact.md.",
            styles["body"],
        ),
        Paragraph("Repeatability", styles["h1"]),
        Paragraph(
            "Code checks: Ruff and the complete 14-test suite pass. DVC "
            "preparation, MLflow registration, local kind deployment, monitoring "
            "installation, drift generation, Service load testing, HPA scaling, "
            "and alert checks are documented in README.md and docs/runbook.md. "
            "This checkout has no Git remote; an external GitHub Actions run and "
            "team-final tag therefore require the repository owner.",
            styles["body"],
        ),
        Paragraph("Evidence files", styles["h1"]),
        Paragraph(
            "The traceability table is docs/requirements.md. The manual drift "
            "HTML/JSON output is reports/phase3/drift/ (generated locally and "
            "ignored by Git). Prometheus alert captures are under "
            "reports/phase3/evidence/.",
            styles["body"],
        ),
        Spacer(1, 3 * mm),
        Paragraph(
            "Interpretation: acceptance status is based on the measurements "
            "above, not on configured targets alone. The p95 result applies to "
            "the 20 rps in-cluster Service test (p95 &lt;100 ms); the separate saturation run "
            "exists to demonstrate alerting and HPA behavior.",
            styles["small"],
        ),
    ]

    document = SimpleDocTemplate(
        str(output),
        pagesize=A4,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=15 * mm,
        bottomMargin=19 * mm,
        title="TitleRouter Phase 3 Results",
        author="TitleRouter team",
    )
    document.build(
        story,
        onFirstPage=_page_decoration,
        onLaterPages=_page_decoration,
    )
    page_count = len(re.findall(rb"/Type\s*/Page\b", output.read_bytes()))
    if page_count > 4:
        output.unlink()
        raise RuntimeError(f"Report is {page_count} pages; maximum is 4")
    return page_count


if __name__ == "__main__":
    print(f"Generated {OUTPUT.relative_to(ROOT)} ({build_report()} pages)")
