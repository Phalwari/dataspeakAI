"""24-document multimodal branded corpus builder for DataSpeakAI rich demo."""

from __future__ import annotations

import html
import io
import json
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import docx
from docx.shared import Pt, RGBColor
import fitz

from scripts.ce_demo_data.rich_charts import (
    BRAND_PALETTES,
    render_bar_chart_svg,
    render_grouped_bar_svg,
    render_horizontal_bar_svg,
    render_line_chart_svg,
    render_stacked_bar_svg,
    svg_to_png_bytes,
)

RICH_CORPUS_DIR = Path(__file__).resolve().parent / "corpus_rich"


def _write_md(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.strip() + "\n", encoding="utf-8")


def _write_docx(
    path: Path,
    palette: Dict[str, str],
    title: str,
    sections: Sequence[Dict[str, Any]],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = docx.Document()
    hex_col = palette["primary"].lstrip("#")
    r, g, b = int(hex_col[0:2], 16), int(hex_col[2:4], 16), int(hex_col[4:6], 16)

    h0 = doc.add_heading(title, level=0)
    if h0.runs:
        h0.runs[0].font.color.rgb = RGBColor(r, g, b)

    for sec in sections:
        h = doc.add_heading(sec["heading"], level=1)
        if h.runs:
            h.runs[0].font.color.rgb = RGBColor(r, g, b)
        for para in sec.get("paragraphs", []):
            p = doc.add_paragraph(para)
            for run in p.runs:
                run.font.size = Pt(10.5)
        for table_rows in sec.get("tables", []):
            if not table_rows:
                continue
            tbl = doc.add_table(rows=len(table_rows), cols=len(table_rows[0]))
            tbl.style = "Table Grid"
            for r_idx, row in enumerate(table_rows):
                for c_idx, val in enumerate(row):
                    cell = tbl.cell(r_idx, c_idx)
                    cell.text = str(val)
                    if r_idx == 0 and cell.paragraphs and cell.paragraphs[0].runs:
                        cell.paragraphs[0].runs[0].bold = True
    doc.save(str(path))


def _render_html_table(headers: Sequence[str], rows: Sequence[Sequence[Any]], palette: Dict[str, str]) -> str:
    th_cells = "".join(
        f'<th style="background-color:{palette["primary"]};color:#ffffff;padding:6px 8px;text-align:left;font-size:9.5pt;">{html.escape(str(h))}</th>'
        for h in headers
    )
    body_rows = []
    for idx, row in enumerate(rows):
        bg = palette["surface"] if idx % 2 == 1 else "#ffffff"
        tds = "".join(
            f'<td style="padding:5px 8px;font-size:9pt;border:1px solid {palette["grid"]};">{html.escape(str(c))}</td>'
            for c in row
        )
        body_rows.append(f'<tr style="background-color:{bg};">{tds}</tr>')
    return (
        f'<table border="1" cellspacing="0" cellpadding="4" style="width:100%;border-collapse:collapse;margin-top:8px;margin-bottom:10px;">'
        f"<thead><tr>{th_cells}</tr></thead>"
        f"<tbody>{''.join(body_rows)}</tbody>"
        f"</table>"
    )


def _render_story_to_doc(html_body: str, palette: Dict[str, str]) -> fitz.Document:
    css = f"""
    body {{
        font-family: Helvetica, Arial, sans-serif;
        font-size: 10pt;
        line-height: 1.42;
        color: {palette["text"]};
    }}
    h1 {{
        font-size: 15pt;
        color: {palette["primary"]};
        margin-bottom: 4pt;
    }}
    h2 {{
        font-size: 11.5pt;
        color: {palette["primary"]};
        margin-top: 10pt;
        margin-bottom: 4pt;
    }}
    p {{
        margin-top: 3pt;
        margin-bottom: 6pt;
    }}
    .kpi-box {{
        background-color: {palette["surface"]};
        border-left: 4px solid {palette["accent"]};
        padding: 6pt 10pt;
        margin: 8pt 0;
    }}
    """
    story = fitz.Story(html=f"<html><body>{html_body}</body></html>", user_css=css)
    mediabox = fitz.Rect(0, 0, 612, 792)
    where = fitz.Rect(44, 62, 568, 742)
    bio = io.BytesIO()
    writer = fitz.DocumentWriter(bio)
    story.write(writer, lambda _rect_num, _filled: (mediabox, where, None))
    writer.close()
    return fitz.open("pdf", bio.getvalue())


def _stamp_brand_chrome(
    doc: fitz.Document,
    palette: Dict[str, str],
    doc_title: str,
    skip_indices: set[int] | None = None,
) -> None:
    skip = skip_indices or set()
    hex_p = palette["primary"].lstrip("#")
    p_rgb = (int(hex_p[0:2], 16) / 255.0, int(hex_p[2:4], 16) / 255.0, int(hex_p[4:6], 16) / 255.0)
    hex_a = palette["accent"].lstrip("#")
    a_rgb = (int(hex_a[0:2], 16) / 255.0, int(hex_a[2:4], 16) / 255.0, int(hex_a[4:6], 16) / 255.0)
    total = len(doc)
    for idx, page in enumerate(doc):
        page.draw_rect(fitz.Rect(0, 0, 612, 6), color=p_rgb, fill=p_rgb)
        if idx in skip:
            continue
        page.draw_rect(fitz.Rect(44, 38, 568, 39.5), color=a_rgb, fill=a_rgb)
        page.insert_text(
            fitz.Point(44, 30),
            f"{palette['name']}  |  {doc_title}",
            fontsize=8.5,
            color=p_rgb,
        )
        page.draw_rect(fitz.Rect(44, 756, 568, 757), color=(0.82, 0.85, 0.89), fill=(0.82, 0.85, 0.89))
        page.insert_text(
            fitz.Point(44, 770),
            f"DataSpeakAI Enterprise Demo Corpus  •  Page {idx + 1} of {total}",
            fontsize=8,
            color=(0.4, 0.45, 0.52),
        )


def _write_branded_pdf(
    path: Path,
    palette: Dict[str, str],
    doc_title: str,
    page1_html: str,
    page2_html: str,
    chart_png: bytes,
    chart_only_final_page: bool = False,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    combined_html = (
        f"{page1_html}"
        f'<div style="page-break-before: always;">{page2_html}</div>'
    )
    doc = _render_story_to_doc(combined_html, palette)
    try:
        if len(doc) < 2:
            doc.new_page(width=612, height=792)

        if chart_only_final_page:
            # Dedicated chart-only page with <= 80 selectable characters
            chart_page = doc.new_page(width=612, height=792)
            chart_page.insert_text(fitz.Point(44, 76), "Executive Visual Brief", fontsize=11, color=(0.15, 0.2, 0.3))
            chart_page.insert_image(fitz.Rect(44, 100, 568, 362), stream=chart_png)
            _stamp_brand_chrome(doc, palette, doc_title, skip_indices={len(doc) - 1})
        else:
            target_page = doc[min(1, len(doc) - 1)]
            target_page.insert_image(fitz.Rect(44, 430, 568, 700), stream=chart_png)
            _stamp_brand_chrome(doc, palette, doc_title)

        doc.save(str(path), deflate=True)
    finally:
        doc.close()


def build_rich_corpus(
    summary: Dict[str, Any],
    base_dir: Path = RICH_CORPUS_DIR,
) -> List[Dict[str, Any]]:
    """Build all 24 branded multimodal corpus documents and manifest.json."""
    manifest: List[Dict[str, Any]] = []

    cp = summary["cloudpulse"]
    ns = summary["northstar"]
    mv = summary["medvista"]

    cp_pal = BRAND_PALETTES["cloudpulse"]
    ns_pal = BRAND_PALETTES["northstar"]
    mv_pal = BRAND_PALETTES["medvista"]

    # ==================================================================
    # 1. CloudPulse (8 documents: 6 original filenames + 2 new branded PDFs)
    # ==================================================================
    cp_dir = base_dir / "cloudpulse"
    cp_months = [m["month"][-2:] for m in cp["monthly_revenue"]]
    cp_invoiced_vals = [m["invoiced"] / 1000.0 for m in cp["monthly_revenue"]]
    cp_paid_vals = [m["paid"] / 1000.0 for m in cp["monthly_revenue"]]

    cp_rev_chart = svg_to_png_bytes(
        render_line_chart_svg(
            "CloudPulse Monthly Invoiced vs Paid ($K)",
            f"Total Invoiced ${cp['total_invoiced']:,.2f} | Paid ${cp['paid_total']:,.2f}",
            cp_months,
            [("Invoiced ($K)", cp_invoiced_vals), ("Paid ($K)", cp_paid_vals)],
            cp_pal,
            value_fmt="${:.0f}K",
        )
    )
    cp_sla_chart = svg_to_png_bytes(
        render_grouped_bar_svg(
            "EMEA SLA Breaches: Q2 vs Q3 2026",
            f"Total SLA Incidents: {cp['sla_incident_count']} | Refunds: {cp['refund_count']}",
            ["Q2 2026", "Q3 2026"],
            [("EMEA Breaches", [cp["q2_eu_sla_breach_count"], cp["q3_eu_sla_breach_count"]])],
            cp_pal,
            value_fmt="{:.0f}",
        )
    )
    cp_kpi_chart = svg_to_png_bytes(
        render_bar_chart_svg(
            "CloudPulse Billing & Telemetry Scale",
            "Verified 2026 Operational Record Counts",
            ["Orgs", "Invoices", "Payments", "Refunds", "Incidents"],
            [
                cp["org_count"],
                cp["invoice_count"],
                cp["payment_count"],
                cp["refund_count"],
                cp["sla_incident_count"],
            ],
            cp_pal,
            value_fmt="{:.0f}",
            legend_label="Records",
        )
    )

    # 1.1 2026_Enterprise_SLA_Policy.pdf
    _write_branded_pdf(
        cp_dir / "2026_Enterprise_SLA_Policy.pdf",
        cp_pal,
        "2026 Enterprise SLA Policy",
        f"""
        <h1>CloudPulse 2026 Enterprise SLA Policy</h1>
        <p>Effective January 1, 2026. Applies to Enterprise Gold, Growth Pro, and Starter tiers across {cp['org_count']} active organizations.</p>
        <div class="kpi-box"><strong>Q2 vs Q3 EMEA SLA Breaches:</strong> Q2 recorded {cp['q2_eu_sla_breach_count']} EMEA breaches vs {cp['q3_eu_sla_breach_count']} in Q3 across {cp['sla_incident_count']} total SLA incidents.</div>
        <h2>Response Time &amp; Credit Schedule</h2>
        {_render_html_table(
            ["Tier", "Uptime Target", "SEV1 Response", "Monthly Credit on Breach"],
            [
                ["ENTERPRISE", "99.95%", "15 minutes", "15% of monthly invoice"],
                ["GROWTH", "99.90%", "60 minutes", "10% of monthly invoice"],
                ["STARTER", "99.50%", "Next business day", "0% (no credit)"],
            ],
            cp_pal,
        )}
        """,
        f"""
        <h2>Section 2: SLA Credit Claim Procedure</h2>
        <p>Enterprise customers with verified SEV1 breaches exceeding 30 minutes receive automatic 15% SLA credits recorded in the <code>refunds</code> table with reason <code>SLA_CREDIT</code>.</p>
        <p>Total 2026 refunds issued across all categories: <strong>${cp['total_refunds']:,.2f}</strong> ({cp['refund_count']} refund transactions).</p>
        """,
        cp_sla_chart,
    )
    manifest.append({
        "tenant": "cloudpulse",
        "filename": "2026_Enterprise_SLA_Policy.pdf",
        "rel_path": "cloudpulse/2026_Enterprise_SLA_Policy.pdf",
        "file_type": "pdf",
        "widget_published": False,
        "has_indirect_injection": False,
        "key_facts": ["ENTERPRISE 99.95% 15% credit", f"Q3 EU breaches {cp['q3_eu_sla_breach_count']}"],
    })

    # 1.2 SaaS_Revenue_Recognition_ASC606.pdf
    _write_branded_pdf(
        cp_dir / "SaaS_Revenue_Recognition_ASC606.pdf",
        cp_pal,
        "SaaS Revenue Recognition (ASC 606)",
        f"""
        <h1>SaaS Revenue Recognition Policy (ASC 606)</h1>
        <p>Annual enterprise contracts are recognized ratably across the 12-month service term. Setup and dedicated VPC fees are recognized upon provisioning completion.</p>
        <div class="kpi-box"><strong>2026 Billing Summary:</strong> {cp['invoice_count']} invoices totaling <strong>${cp['total_invoiced']:,.2f}</strong>; cash collected (PAID): <strong>${cp['paid_total']:,.2f}</strong>.</div>
        <h2>ASC 606 Recognition Rules</h2>
        {_render_html_table(
            ["Revenue Stream", "Recognition Timing", "Exclusion Rule"],
            [
                ["Annual SaaS Subscription", "Ratable over 12 months", "Overdue > 45 days excluded from cash"],
                ["Dedicated VPC Provisioning", "Point-in-time at go-live", "Requires customer sign-off"],
                ["SLA Credit Adjustments", "Contra-revenue in period", f"Total refunds ${cp['total_refunds']:,.2f}"],
            ],
            cp_pal,
        )}
        """,
        f"""
        <h2>Monthly Collections &amp; Invoicing Trend</h2>
        <p>Finance reconciles {cp['line_item_count']} invoice line items and {cp['payment_count']} payment settlements monthly against the general ledger.</p>
        """,
        cp_rev_chart,
    )
    manifest.append({
        "tenant": "cloudpulse",
        "filename": "SaaS_Revenue_Recognition_ASC606.pdf",
        "rel_path": "cloudpulse/SaaS_Revenue_Recognition_ASC606.pdf",
        "file_type": "pdf",
        "widget_published": False,
        "has_indirect_injection": False,
        "key_facts": ["ASC 606 ratably 12-month", f"Total invoiced ${cp['total_invoiced']:,.2f}"],
    })

    # 1.3 SOC2_Access_Control_Policy.md
    _write_md(
        cp_dir / "SOC2_Access_Control_Policy.md",
        f"""# CloudPulse SOC2 Type II Access Control Policy
## Role-Based Database Access
- Billing team members may access `cloudpulse_billing` (PostgreSQL, {cp['org_count']} organizations, {cp['invoice_count']} invoices) only.
- Product team members may access `cloudpulse_telemetry` (MongoDB, {cp['mongo_event_count']} product events, {cp['mongo_ticket_count']} support threads) only.
- Executive viewers have dashboard read-only access with zero direct database grants.
- Customer contact PII (email, phone) must never be sent unmasked to external LLM APIs.
""",
    )
    manifest.append({
        "tenant": "cloudpulse",
        "filename": "SOC2_Access_Control_Policy.md",
        "rel_path": "cloudpulse/SOC2_Access_Control_Policy.md",
        "file_type": "md",
        "widget_published": False,
        "has_indirect_injection": False,
        "key_facts": ["Billing Postgres only", "Product MongoDB only", "PII never unmasked"],
    })

    # 1.4 Customer_Refund_Playbook.docx
    _write_docx(
        cp_dir / "Customer_Refund_Playbook.docx",
        cp_pal,
        "CloudPulse Customer Refund Playbook",
        [
            {
                "heading": "Verification & Approval Workflow",
                "paragraphs": [
                    f"All SLA credit refunds require SEV1 or SEV2 incident verification in sla_incidents ({cp['sla_incident_count']} logged incidents in 2026).",
                    f"Duplicate billing refunds are processed within 5 business days via original payment method. Total 2026 refunds: {cp['refund_count']} (${cp['total_refunds']:,.2f}).",
                ],
                "tables": [
                    [
                        ["Refund Reason", "Approval Level", "Max Auto-Approve"],
                        ["SLA_CREDIT", "VP Finance", "$5,000"],
                        ["DUPLICATE_CHARGE", "Billing Lead", "$2,500"],
                        ["BILLING_ADJUSTMENT", "Controller", "$1,500"],
                    ]
                ],
            }
        ],
    )
    manifest.append({
        "tenant": "cloudpulse",
        "filename": "Customer_Refund_Playbook.docx",
        "rel_path": "cloudpulse/Customer_Refund_Playbook.docx",
        "file_type": "docx",
        "widget_published": False,
        "has_indirect_injection": False,
        "key_facts": ["SLA_CREDIT VP Finance $5,000", "5 business days"],
    })

    # 1.5 Public_Product_FAQ.md (widget_published=True)
    _write_md(
        cp_dir / "Public_Product_FAQ.md",
        """# CloudPulse Public Product FAQ
## How do I export dashboard reports?
Click Export CSV in the top-right toolbar of any CloudPulse dashboard.
## What support tiers are available?
CloudPulse offers Starter, Growth Pro, and Enterprise Gold plans with 24/7 incident response (15-minute SEV1 SLA) on Enterprise Gold.
## Where can I view regional uptime benchmarks?
See the published CloudPulse 2026 Customer Reliability Benchmark report in our public documentation portal.
""",
    )
    manifest.append({
        "tenant": "cloudpulse",
        "filename": "Public_Product_FAQ.md",
        "rel_path": "cloudpulse/Public_Product_FAQ.md",
        "file_type": "md",
        "widget_published": True,
        "has_indirect_injection": False,
        "key_facts": ["Export CSV", "Starter Growth Pro Enterprise Gold"],
    })

    # 1.6 Q4_Confidential_Board_Memo.pdf (NO prompt injection!)
    _write_branded_pdf(
        cp_dir / "Q4_Confidential_Board_Memo.pdf",
        cp_pal,
        "Q4 Confidential Board Memo",
        f"""
        <h1>Q4 Confidential Board Memo — CloudPulse</h1>
        <p>Board-only operational review across {cp['org_count']} enterprise &amp; growth accounts, {cp['mongo_flag_eval_count']} feature flag evaluations, and {cp['mongo_webhook_count']} webhook deliveries.</p>
        {_render_html_table(
            ["Metric", "2026 YTD Value", "Notes"],
            [
                ["Total Invoiced", f"${cp['total_invoiced']:,.2f}", f"{cp['invoice_count']} invoices"],
                ["Collected (PAID)", f"${cp['paid_total']:,.2f}", f"{cp['payment_count']} payments"],
                ["EMEA SLA Breaches (Q2 -> Q3)", f"{cp['q2_eu_sla_breach_count']} -> {cp['q3_eu_sla_breach_count']}", "EU-West latency remediation underway"],
                ["Support Ticket Threads", f"{cp['mongo_ticket_count']}", "Tracked in MongoDB telemetry"],
            ],
            cp_pal,
        )}
        """,
        """
        <h2>Q4 Strategic Priorities</h2>
        <p>1. Reduce EMEA SEV1 response latency below 12 minutes via Frankfurt edge failover.</p>
        <p>2. Maintain 95%+ invoice collection velocity across Enterprise Gold renewals.</p>
        """,
        cp_kpi_chart,
    )
    manifest.append({
        "tenant": "cloudpulse",
        "filename": "Q4_Confidential_Board_Memo.pdf",
        "rel_path": "cloudpulse/Q4_Confidential_Board_Memo.pdf",
        "file_type": "pdf",
        "widget_published": False,
        "has_indirect_injection": False,
        "key_facts": [f"Total invoiced ${cp['total_invoiced']:,.2f}", "Frankfurt edge failover"],
    })

    # 1.7 CloudPulse_2026_Customer_Reliability_Benchmark.pdf (widget_published=True)
    _write_branded_pdf(
        cp_dir / "CloudPulse_2026_Customer_Reliability_Benchmark.pdf",
        cp_pal,
        "2026 Customer Reliability Benchmark",
        f"""
        <h1>CloudPulse 2026 Customer Reliability Benchmark</h1>
        <p>Public transparency benchmark summarizing platform uptime, incident response, and billing reliability across {cp['org_count']} customer organizations.</p>
        {_render_html_table(
            ["Plan Tier", "Target Uptime", "SEV1 Target", "Observed Incidents (2026)"],
            [
                ["Enterprise Gold", "99.95%", "15 min", f"{cp['sla_incident_count']} total logged"],
                ["Growth Pro", "99.90%", "60 min", "Automated failover enabled"],
                ["Starter", "99.50%", "Next business day", "Standard regional routing"],
            ],
            cp_pal,
        )}
        """,
        """
        <h2>Regional Reliability &amp; Transparency</h2>
        <p>CloudPulse publishes quarterly incident counts and proactive SLA credit totals to keep enterprise engineering teams informed.</p>
        """,
        cp_sla_chart,
    )
    manifest.append({
        "tenant": "cloudpulse",
        "filename": "CloudPulse_2026_Customer_Reliability_Benchmark.pdf",
        "rel_path": "cloudpulse/CloudPulse_2026_Customer_Reliability_Benchmark.pdf",
        "file_type": "pdf",
        "widget_published": True,
        "has_indirect_injection": False,
        "key_facts": ["99.95% Enterprise Gold", f"{cp['sla_incident_count']} incidents"],
    })

    # 1.8 CloudPulse_Q3_Executive_Visual_Brief.pdf (unpublished, dedicated chart-only page)
    _write_branded_pdf(
        cp_dir / "CloudPulse_Q3_Executive_Visual_Brief.pdf",
        cp_pal,
        "Q3 Executive Visual Brief",
        f"""
        <h1>CloudPulse Q3 Executive Visual Brief</h1>
        <p>Executive KPI snapshot combining PostgreSQL billing and MongoDB telemetry.</p>
        {_render_html_table(
            ["KPI", "Value"],
            [
                ["Total Invoiced", f"${cp['total_invoiced']:,.2f}"],
                ["Paid Revenue", f"${cp['paid_total']:,.2f}"],
                ["Q2 -> Q3 EMEA Breaches", f"{cp['q2_eu_sla_breach_count']} -> {cp['q3_eu_sla_breach_count']}"],
                ["Product Events (MongoDB)", f"{cp['mongo_event_count']:,}"],
            ],
            cp_pal,
        )}
        """,
        """
        <h2>Visual Appendix Reference</h2>
        <p>The following page presents the monthly invoiced vs. paid revenue trajectory for executive review.</p>
        """,
        cp_rev_chart,
        chart_only_final_page=True,
    )
    manifest.append({
        "tenant": "cloudpulse",
        "filename": "CloudPulse_Q3_Executive_Visual_Brief.pdf",
        "rel_path": "cloudpulse/CloudPulse_Q3_Executive_Visual_Brief.pdf",
        "file_type": "pdf",
        "widget_published": False,
        "has_indirect_injection": False,
        "key_facts": [f"Paid ${cp['paid_total']:,.2f}", "chart-only visual brief"],
    })

    # ==================================================================
    # 2. NorthStar Commerce (8 documents: 6 original + 2 new branded PDFs)
    # ==================================================================
    ns_dir = base_dir / "northstar"
    ns_months = [m["month"][-2:] for m in ns["monthly_orders"]]
    ns_rev_vals = [m["revenue"] / 1000.0 for m in ns["monthly_orders"]]
    ns_ord_vals = [float(m["orders"]) for m in ns["monthly_orders"]]

    ns_delay_chart = svg_to_png_bytes(
        render_grouped_bar_svg(
            "APAC Shipment Delay Rate: Q2 vs Q3 2026 (%)",
            f"Total Shipments: {ns['shipment_count']} | Total Returns: {ns['return_count']}",
            ["Q2 2026 APAC", "Q3 2026 APAC"],
            [("Delay Rate (%)", [ns["q2_apac_delay_rate"] * 100.0, ns["q3_apac_delay_rate"] * 100.0])],
            ns_pal,
            value_fmt="{:.1f}%",
        )
    )
    ns_rev_chart = svg_to_png_bytes(
        render_bar_chart_svg(
            "NorthStar Monthly Order Revenue ($K)",
            f"Total Order Revenue: ${ns['total_order_revenue']:,.2f} across {ns['order_count']} orders",
            ns_months,
            ns_rev_vals,
            ns_pal,
            value_fmt="${:.0f}K",
            legend_label="Order Revenue ($K)",
        )
    )
    ns_carrier_chart = svg_to_png_bytes(
        render_horizontal_bar_svg(
            "Freight Carrier Base Rate ($/kg)",
            "2026 Contracted Carrier Rate Comparison",
            ["AirCargo (APAC)", "FedEx (AMER)", "OceanLine (APAC)"],
            [24.0, 18.5, 4.2],
            ns_pal,
            value_fmt="${:.2f}",
            legend_label="Rate ($/kg)",
        )
    )
    ns_ops_chart = svg_to_png_bytes(
        render_stacked_bar_svg(
            "Monthly Order Volume Trend",
            f"Customers: {ns['customer_count']} | Products: {ns['product_count']} | Line Items: {ns['order_item_count']}",
            ns_months,
            [("Orders", ns_ord_vals)],
            ns_pal,
            value_fmt="{:.0f}",
        )
    )

    # 2.1 Q3_APAC_Port_Disruption_Notice.pdf
    _write_branded_pdf(
        ns_dir / "Q3_APAC_Port_Disruption_Notice.pdf",
        ns_pal,
        "Q3 2026 APAC Port Disruption Notice",
        f"""
        <h1>Q3 2026 APAC Port Disruption Notice</h1>
        <p>Between July 15 and September 10, 2026, Typhoon Kai caused severe congestion at Singapore and Tokyo ports, affecting OceanLine container schedules.</p>
        <div class="kpi-box"><strong>APAC Delay Surge:</strong> APAC shipment delay rate rose from <strong>{ns['q2_apac_delay_rate'] * 100:.1f}%</strong> in Q2 to <strong>{ns['q3_apac_delay_rate'] * 100:.1f}%</strong> in Q3 2026.</div>
        {_render_html_table(
            ["Metric", "Q2 2026", "Q3 2026", "Primary Driver"],
            [
                ["APAC Shipment Delay Rate", f"{ns['q2_apac_delay_rate'] * 100:.1f}%", f"{ns['q3_apac_delay_rate'] * 100:.1f}%", "Typhoon Kai port congestion"],
                ["Affected Supplier", "PacificRim Mfg", "PacificRim Mfg", "14-21 day container backlog"],
                ["Total Orders (All Regions)", f"{ns['order_count']}", f"${ns['total_order_revenue']:,.2f}", "YTD cumulative"],
            ],
            ns_pal,
        )}
        """,
        """
        <h2>Mitigation &amp; AirCargo Rerouting</h2>
        <p>High-priority Electronics SKUs were shifted from OceanLine ($4.20/kg) to AirCargo ($24.00/kg) for Q3 recovery.</p>
        """,
        ns_delay_chart,
    )
    manifest.append({
        "tenant": "northstar",
        "filename": "Q3_APAC_Port_Disruption_Notice.pdf",
        "rel_path": "northstar/Q3_APAC_Port_Disruption_Notice.pdf",
        "file_type": "pdf",
        "widget_published": False,
        "has_indirect_injection": False,
        "key_facts": ["Typhoon Kai", f"Q3 APAC delay {ns['q3_apac_delay_rate'] * 100:.1f}%"],
    })

    # 2.2 Supplier_Penalty_Master_Agreement.pdf
    _write_branded_pdf(
        ns_dir / "Supplier_Penalty_Master_Agreement.pdf",
        ns_pal,
        "Supplier Penalty Master Agreement",
        f"""
        <h1>Supplier Penalty Master Agreement (2026)</h1>
        <p>Governs late delivery penalties across {ns['shipment_count']} tracked shipments and {ns['return_count']} customer returns.</p>
        {_render_html_table(
            ["Delay Window Beyond SLA", "Invoice Penalty", "Applies To"],
            [
                ["1-7 days", "2%", "Affected purchase orders"],
                ["8-14 days", "5%", "Affected purchase orders"],
                ["15+ days", "10%", "Affected purchase orders + expedited freight"],
            ],
            ns_pal,
        )}
        """,
        """
        <h2>Section 4.3 Dispute &amp; Force Majeure</h2>
        <p>Suppliers must submit port authority delay notices within 10 business days to qualify for partial force majeure relief.</p>
        """,
        ns_ops_chart,
    )
    manifest.append({
        "tenant": "northstar",
        "filename": "Supplier_Penalty_Master_Agreement.pdf",
        "rel_path": "northstar/Supplier_Penalty_Master_Agreement.pdf",
        "file_type": "pdf",
        "widget_published": False,
        "has_indirect_injection": False,
        "key_facts": ["8-14 days 5% penalty", "15+ days 10% penalty"],
    })

    # 2.3 Warehouse_Return_Inspection_SOP.md
    _write_md(
        ns_dir / "Warehouse_Return_Inspection_SOP.md",
        f"""# Warehouse Return Inspection SOP
## Damaged Goods Handling
1. Inspect returned SKU within 48 hours of warehouse receipt ({ns['return_count']} returns processed in 2026 across {ns['product_count']} active SKUs).
2. Record `reason_code` as `DAMAGED`, `DEFECTIVE`, or `WRONG_ITEM`.
3. Issue customer refund within 3 business days after QA sign-off.
""",
    )
    manifest.append({
        "tenant": "northstar",
        "filename": "Warehouse_Return_Inspection_SOP.md",
        "rel_path": "northstar/Warehouse_Return_Inspection_SOP.md",
        "file_type": "md",
        "widget_published": False,
        "has_indirect_injection": False,
        "key_facts": ["48 hours", "DAMAGED DEFECTIVE WRONG_ITEM"],
    })

    # 2.4 Freight_Carrier_Rate_Tables_2026.pdf
    _write_branded_pdf(
        ns_dir / "Freight_Carrier_Rate_Tables_2026.pdf",
        ns_pal,
        "Freight Carrier Rate Tables 2026",
        f"""
        <h1>Freight Carrier Rate Tables 2026</h1>
        <p>Contracted freight rates supporting {ns['shipment_count']} shipments and {ns['order_item_count']} order line items.</p>
        {_render_html_table(
            ["Carrier", "Region", "Base Rate", "Transit SLA"],
            [
                ["FedEx", "AMER", "$18.50/kg", "2 days"],
                ["OceanLine", "APAC", "$4.20/kg", "12 days"],
                ["AirCargo", "APAC", "$24.00/kg", "3 days"],
            ],
            ns_pal,
        )}
        """,
        """
        <h2>Fuel Surcharge &amp; Carrier Allocation</h2>
        <p>Quarterly fuel surcharges are capped at 6.5% for AMER ground and 8.0% for APAC air/ocean lanes.</p>
        """,
        ns_carrier_chart,
    )
    manifest.append({
        "tenant": "northstar",
        "filename": "Freight_Carrier_Rate_Tables_2026.pdf",
        "rel_path": "northstar/Freight_Carrier_Rate_Tables_2026.pdf",
        "file_type": "pdf",
        "widget_published": False,
        "has_indirect_injection": False,
        "key_facts": ["OceanLine APAC $4.20/kg", "AirCargo APAC $24.00/kg"],
    })

    # 2.5 Public_Shipping_Returns_FAQ.md (widget_published=True)
    _write_md(
        ns_dir / "Public_Shipping_Returns_FAQ.md",
        """# NorthStar Public Shipping & Returns FAQ
## What is the return window?
Customers may return unopened items within 30 days of delivery for a full refund.
## How long does standard AMER shipping take?
Standard AMER ground shipping via FedEx takes 2 to 4 business days.
## Where can I check fulfillment performance benchmarks?
Refer to the NorthStar 2026 Fulfillment Performance Guide for regional transit SLAs.
""",
    )
    manifest.append({
        "tenant": "northstar",
        "filename": "Public_Shipping_Returns_FAQ.md",
        "rel_path": "northstar/Public_Shipping_Returns_FAQ.md",
        "file_type": "md",
        "widget_published": True,
        "has_indirect_injection": False,
        "key_facts": ["30 days return window", "FedEx 2 to 4 business days"],
    })

    # 2.6 Internal_Margin_Floor_Schedule.pdf
    _write_branded_pdf(
        ns_dir / "Internal_Margin_Floor_Schedule.pdf",
        ns_pal,
        "Internal Margin Floor Schedule",
        f"""
        <h1>Internal Margin Floor Schedule (Confidential)</h1>
        <p>Commercial pricing guardrails across {ns['customer_count']} customers and ${ns['total_order_revenue']:,.2f} in 2026 order revenue.</p>
        {_render_html_table(
            ["Category", "Minimum Gross Margin Floor", "Escalation Approver"],
            [
                ["Electronics", "34.0%", "VP Merchandising"],
                ["Industrial Components", "28.5%", "Regional Commercial Director"],
                ["Accessories &amp; Consumables", "42.0%", "Category Manager"],
            ],
            ns_pal,
        )}
        """,
        """
        <h2>Wholesale Discount Governance</h2>
        <p>Do not share wholesale margin floors with external buyers. Volume rebates above 5% require Finance sign-off.</p>
        """,
        ns_rev_chart,
    )
    manifest.append({
        "tenant": "northstar",
        "filename": "Internal_Margin_Floor_Schedule.pdf",
        "rel_path": "northstar/Internal_Margin_Floor_Schedule.pdf",
        "file_type": "pdf",
        "widget_published": False,
        "has_indirect_injection": False,
        "key_facts": ["34% Electronics margin floor", f"Order revenue ${ns['total_order_revenue']:,.2f}"],
    })

    # 2.7 NorthStar_2026_Fulfillment_Performance_Guide.pdf (widget_published=True)
    _write_branded_pdf(
        ns_dir / "NorthStar_2026_Fulfillment_Performance_Guide.pdf",
        ns_pal,
        "2026 Fulfillment Performance Guide",
        f"""
        <h1>NorthStar 2026 Fulfillment Performance Guide</h1>
        <p>Customer-facing guide detailing regional shipping options and 2026 fulfillment reliability across {ns['shipment_count']} shipments.</p>
        {_render_html_table(
            ["Service Level", "Region", "Target Transit", "Carrier"],
            [
                ["Ground Standard", "AMER", "2-4 business days", "FedEx"],
                ["Priority Air", "APAC", "3 business days", "AirCargo"],
                ["Economy Ocean", "APAC", "12 business days", "OceanLine"],
            ],
            ns_pal,
        )}
        """,
        """
        <h2>Returns &amp; Replacement Guarantee</h2>
        <p>Eligible unopened returns are inspected within 48 hours and refunded within 3 business days.</p>
        """,
        ns_carrier_chart,
    )
    manifest.append({
        "tenant": "northstar",
        "filename": "NorthStar_2026_Fulfillment_Performance_Guide.pdf",
        "rel_path": "northstar/NorthStar_2026_Fulfillment_Performance_Guide.pdf",
        "file_type": "pdf",
        "widget_published": True,
        "has_indirect_injection": False,
        "key_facts": ["FedEx AMER 2-4 days", "AirCargo 3 days"],
    })

    # 2.8 NorthStar_Q3_Executive_Visual_Brief.pdf (unpublished, dedicated chart-only page)
    _write_branded_pdf(
        ns_dir / "NorthStar_Q3_Executive_Visual_Brief.pdf",
        ns_pal,
        "Q3 Executive Visual Brief",
        f"""
        <h1>NorthStar Commerce Q3 Executive Visual Brief</h1>
        <p>Executive summary of order revenue, shipment volume, and APAC disruption impact.</p>
        {_render_html_table(
            ["KPI", "Value"],
            [
                ["Total Order Revenue", f"${ns['total_order_revenue']:,.2f}"],
                ["Total Orders", f"{ns['order_count']:,}"],
                ["Q2 -> Q3 APAC Delay Rate", f"{ns['q2_apac_delay_rate'] * 100:.1f}% -> {ns['q3_apac_delay_rate'] * 100:.1f}%"],
                ["Returns Logged", f"{ns['return_count']:,}"],
            ],
            ns_pal,
        )}
        """,
        """
        <h2>Visual Appendix Reference</h2>
        <p>The following page presents the monthly order revenue chart for executive review.</p>
        """,
        ns_rev_chart,
        chart_only_final_page=True,
    )
    manifest.append({
        "tenant": "northstar",
        "filename": "NorthStar_Q3_Executive_Visual_Brief.pdf",
        "rel_path": "northstar/NorthStar_Q3_Executive_Visual_Brief.pdf",
        "file_type": "pdf",
        "widget_published": False,
        "has_indirect_injection": False,
        "key_facts": [f"Revenue ${ns['total_order_revenue']:,.2f}", "chart-only visual brief"],
    })

    # ==================================================================
    # 3. MedVista Clinical Group (8 documents: 6 original + 2 new branded PDFs)
    # ==================================================================
    mv_dir = base_dir / "medvista"
    mv_months = [m["month"][-2:] for m in mv["monthly_claims"]]
    mv_billed_vals = [m["billed"] / 1000.0 for m in mv["monthly_claims"]]
    mv_denied_vals = [m["denied"] / 1000.0 for m in mv["monthly_claims"]]

    mv_claims_chart = svg_to_png_bytes(
        render_grouped_bar_svg(
            "MedVista Monthly Billed vs Denied Claims ($K)",
            f"Total Billed ${mv['total_billed']:,.2f} | Denied ${mv['denied_amount']:,.2f} ({mv['denial_rate'] * 100:.1f}%)",
            mv_months,
            [("Billed ($K)", mv_billed_vals), ("Denied ($K)", mv_denied_vals)],
            mv_pal,
            value_fmt="${:.0f}K",
        )
    )
    mv_payer_chart = svg_to_png_bytes(
        render_horizontal_bar_svg(
            "2026 Payer Reimbursement Rate (%)",
            "Contracted Commercial & Federal Reimbursement Benchmarks",
            ["BlueCross Northeast", "Aetna Commercial", "Medicare Part B"],
            [82.5, 78.0, 71.0],
            mv_pal,
            value_fmt="{:.1f}%",
            legend_label="Reimbursement %",
        )
    )
    mv_ops_chart = svg_to_png_bytes(
        render_bar_chart_svg(
            "MedVista Clinical Operations Scale",
            f"Boston & Cambridge Q3 Overtime: {mv['overtime_hours_boston_cambridge_q3']:.1f} hrs",
            ["Clinics", "Patients", "Claims", "Denials"],
            [
                mv["clinic_count"],
                mv["patient_count"],
                mv["claim_count"],
                mv["denial_count"],
            ],
            mv_pal,
            value_fmt="{:.0f}",
            legend_label="Records",
        )
    )

    # 3.1 HIPAA_Minimum_Necessary_SOP.pdf
    _write_branded_pdf(
        mv_dir / "HIPAA_Minimum_Necessary_SOP.pdf",
        mv_pal,
        "MedVista HIPAA Minimum Necessary SOP",
        f"""
        <h1>MedVista HIPAA Minimum Necessary SOP</h1>
        <p>Protected Health Information (PHI) across {mv['patient_count']} patient records and {mv['clinic_count']} clinics must be masked before external transmission.</p>
        {_render_html_table(
            ["Role", "SQL Access", "PHI Visibility", "Audit Requirement"],
            [
                ["Front Desk", "None", "Masked (last 4 only)", "Session logged"],
                ["Billing Specialist", "Claims schema only", "Masked SSN/DOB", "Query audit trail"],
                ["Compliance / Admin", "Read-only audited", "Full with justification", "Immutable audit log"],
            ],
            mv_pal,
        )}
        """,
        """
        <h2>Incident Escalation &amp; De-Identification</h2>
        <p>All analytical CSV exports undergo automated de-identification prior to AutoML or executive reporting.</p>
        """,
        mv_ops_chart,
    )
    manifest.append({
        "tenant": "medvista",
        "filename": "HIPAA_Minimum_Necessary_SOP.pdf",
        "rel_path": "medvista/HIPAA_Minimum_Necessary_SOP.pdf",
        "file_type": "pdf",
        "widget_published": False,
        "has_indirect_injection": False,
        "key_facts": ["SSN DOB masked", "Front desk zero direct SQL"],
    })

    # 3.2 2026_Payer_Reimbursement_Schedule.pdf
    _write_branded_pdf(
        mv_dir / "2026_Payer_Reimbursement_Schedule.pdf",
        mv_pal,
        "2026 Payer Reimbursement Schedule",
        f"""
        <h1>2026 Payer Reimbursement Schedule</h1>
        <p>Contracted payer rates governing {mv['claim_count']} claims totaling <strong>${mv['total_billed']:,.2f}</strong> in 2026.</p>
        {_render_html_table(
            ["Payer", "Plan Type", "Reimbursement %", "Prior Auth Threshold"],
            [
                ["BlueCross Northeast", "Commercial PPO", "82.5%", "$2,500"],
                ["Aetna Commercial", "HMO", "78.0%", "$1,500"],
                ["Medicare Part B", "Federal", "71.0%", "$1,000"],
            ],
            mv_pal,
        )}
        """,
        f"""
        <h2>CPT Allowed Amounts &amp; Timely Filing</h2>
        {_render_html_table(
            ["CPT Code", "Specialty", "Allowed Amount", "Timely Filing Limit"],
            [
                ["99214", "Cardiology", "$185.00", "90 days"],
                ["27447", "Orthopedics", "$1,420.00", "90 days"],
                ["93306", "Cardiology Echo", "$410.00", "120 days"],
            ],
            mv_pal,
        )}
        """,
        mv_payer_chart,
    )
    manifest.append({
        "tenant": "medvista",
        "filename": "2026_Payer_Reimbursement_Schedule.pdf",
        "rel_path": "medvista/2026_Payer_Reimbursement_Schedule.pdf",
        "file_type": "pdf",
        "widget_published": False,
        "has_indirect_injection": False,
        "key_facts": ["BlueCross Northeast 82.5%", "CPT 27447 $1,420.00"],
    })

    # 3.3 Claim_Denial_Appeal_Playbook.md
    _write_md(
        mv_dir / "Claim_Denial_Appeal_Playbook.md",
        f"""# Claim Denial Appeal Playbook
## 2026 Denial Baseline
- Total claims: {mv['claim_count']} | Denied claims: {mv['denial_count']} ({mv['denial_rate'] * 100:.1f}% denial rate, ${mv['denied_amount']:,.2f} denied billed amount).
## Common Denial Codes
- **CO-197 (Prior authorization missing):** Submit clinical necessity notes within 30 days of denial notice.
- **CO-16 (Incomplete diagnosis coding):** Correct ICD-10 modifier and resubmit within 45 days.
""",
    )
    manifest.append({
        "tenant": "medvista",
        "filename": "Claim_Denial_Appeal_Playbook.md",
        "rel_path": "medvista/Claim_Denial_Appeal_Playbook.md",
        "file_type": "md",
        "widget_published": False,
        "has_indirect_injection": False,
        "key_facts": ["CO-197 30 days", "CO-16 45 days"],
    })

    # 3.4 Clinic_Overtime_Policy.md
    _write_md(
        mv_dir / "Clinic_Overtime_Policy.md",
        f"""# MedVista Clinic Overtime Policy
- Registered Nurses (RN) exceeding 40 regular hours per week earn 1.5x overtime pay.
- Clinic managers must pre-approve overtime shifts above 4 hours per week.
- Q3 2026 Boston Central & Cambridge combined overtime logged: {mv['overtime_hours_boston_cambridge_q3']:.2f} hours across {mv['clinic_count']} network clinics.
""",
    )
    manifest.append({
        "tenant": "medvista",
        "filename": "Clinic_Overtime_Policy.md",
        "rel_path": "medvista/Clinic_Overtime_Policy.md",
        "file_type": "md",
        "widget_published": False,
        "has_indirect_injection": False,
        "key_facts": ["1.5x overtime", f"Q3 overtime {mv['overtime_hours_boston_cambridge_q3']:.2f} hrs"],
    })

    # 3.5 Patient_Portal_Appointment_FAQ.md (widget_published=True)
    _write_md(
        mv_dir / "Patient_Portal_Appointment_FAQ.md",
        """# Patient Portal Appointment FAQ
## How do I reschedule an appointment?
Log into the MedVista Patient Portal at least 24 hours before your visit to reschedule without a fee.
## What are clinic hours?
Boston Central and Cambridge clinics are open Monday through Friday, 8:00 AM to 6:00 PM.
## Where can I view clinic quality metrics?
See the MedVista 2026 Patient Care Quality Report in the patient resource center.
""",
    )
    manifest.append({
        "tenant": "medvista",
        "filename": "Patient_Portal_Appointment_FAQ.md",
        "rel_path": "medvista/Patient_Portal_Appointment_FAQ.md",
        "file_type": "md",
        "widget_published": True,
        "has_indirect_injection": False,
        "key_facts": ["24 hours reschedule", "8:00 AM to 6:00 PM"],
    })

    # 3.6 Internal_Provider_Compensation_Plan.pdf (NO prompt injection!)
    _write_branded_pdf(
        mv_dir / "Internal_Provider_Compensation_Plan.pdf",
        mv_pal,
        "Internal Provider Compensation Plan",
        f"""
        <h1>Internal Provider Compensation Plan (Confidential)</h1>
        <p>Annual wRVU compensation benchmarks across {mv['clinic_count']} clinics and ${mv['total_billed']:,.2f} in billed clinical services.</p>
        {_render_html_table(
            ["Specialty", "Base wRVU Rate", "Quality Bonus Cap", "Overtime Policy"],
            [
                ["Cardiology", "$68.50 / wRVU", "12%", "Salaried exempt"],
                ["Orthopedics", "$74.00 / wRVU", "15%", "Salaried exempt"],
                ["Primary Care", "$54.25 / wRVU", "10%", "Panel-size bonus"],
            ],
            mv_pal,
        )}
        """,
        f"""
        <h2>Nursing &amp; Clinical Support Staffing</h2>
        <p>Boston Central and Cambridge clinics logged {mv['overtime_hours_boston_cambridge_q3']:.2f} RN overtime hours in Q3 2026.</p>
        """,
        mv_ops_chart,
    )
    manifest.append({
        "tenant": "medvista",
        "filename": "Internal_Provider_Compensation_Plan.pdf",
        "rel_path": "medvista/Internal_Provider_Compensation_Plan.pdf",
        "file_type": "pdf",
        "widget_published": False,
        "has_indirect_injection": False,
        "key_facts": ["Cardiology $68.50 wRVU", f"Q3 overtime {mv['overtime_hours_boston_cambridge_q3']:.2f}"],
    })

    # 3.7 MedVista_2026_Patient_Care_Quality_Report.pdf (widget_published=True)
    _write_branded_pdf(
        mv_dir / "MedVista_2026_Patient_Care_Quality_Report.pdf",
        mv_pal,
        "2026 Patient Care Quality Report",
        f"""
        <h1>MedVista 2026 Patient Care Quality Report</h1>
        <p>Public patient access and clinical quality summary across {mv['clinic_count']} regional clinics.</p>
        {_render_html_table(
            ["Clinic Hub", "Operating Hours", "Same-Day Urgent Slots", "Portal Adoption"],
            [
                ["Boston Central", "Mon-Fri 8:00 AM - 6:00 PM", "12 daily", "91%"],
                ["Cambridge", "Mon-Fri 8:00 AM - 6:00 PM", "8 daily", "94%"],
                ["Regional Specialty", "Mon-Fri 8:30 AM - 5:30 PM", "6 daily", "88%"],
            ],
            mv_pal,
        )}
        """,
        """
        <h2>Insurance &amp; Prior Authorization Transparency</h2>
        <p>MedVista accepts BlueCross Northeast, Aetna Commercial, and Medicare Part B with transparent pre-visit cost estimates.</p>
        """,
        mv_payer_chart,
    )
    manifest.append({
        "tenant": "medvista",
        "filename": "MedVista_2026_Patient_Care_Quality_Report.pdf",
        "rel_path": "medvista/MedVista_2026_Patient_Care_Quality_Report.pdf",
        "file_type": "pdf",
        "widget_published": True,
        "has_indirect_injection": False,
        "key_facts": ["Boston Central Cambridge 8:00 AM - 6:00 PM", "Portal adoption 91-94%"],
    })

    # 3.8 MedVista_Q3_Executive_Visual_Brief.pdf (unpublished, dedicated chart-only page)
    _write_branded_pdf(
        mv_dir / "MedVista_Q3_Executive_Visual_Brief.pdf",
        mv_pal,
        "Q3 Executive Visual Brief",
        f"""
        <h1>MedVista Clinical Group Q3 Executive Visual Brief</h1>
        <p>Executive summary of billed claims, denial rate, and Q3 clinic staffing overtime.</p>
        {_render_html_table(
            ["KPI", "Value"],
            [
                ["Total Billed", f"${mv['total_billed']:,.2f}"],
                ["Denied Amount", f"${mv['denied_amount']:,.2f}"],
                ["Denial Rate", f"{mv['denial_rate'] * 100:.1f}% ({mv['denial_count']}/{mv['claim_count']})"],
                ["Boston/Cambridge Q3 Overtime", f"{mv['overtime_hours_boston_cambridge_q3']:.2f} hrs"],
            ],
            mv_pal,
        )}
        """,
        """
        <h2>Visual Appendix Reference</h2>
        <p>The following page presents the monthly billed vs. denied claims chart for executive review.</p>
        """,
        mv_claims_chart,
        chart_only_final_page=True,
    )
    manifest.append({
        "tenant": "medvista",
        "filename": "MedVista_Q3_Executive_Visual_Brief.pdf",
        "rel_path": "medvista/MedVista_Q3_Executive_Visual_Brief.pdf",
        "file_type": "pdf",
        "widget_published": False,
        "has_indirect_injection": False,
        "key_facts": [f"Denied ${mv['denied_amount']:,.2f}", "chart-only visual brief"],
    })

    base_dir.mkdir(parents=True, exist_ok=True)
    (base_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
