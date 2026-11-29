from __future__ import annotations

import html
from pathlib import Path
from typing import Optional

from .db import StateStore
from .evaluator import EvaluationReport
from .models import LeadState


def render_jury_dashboard_html(
    report: EvaluationReport,
    store: StateStore,
    flagship_lead: Optional[LeadState],
    output_path: str | Path = "runs/latest/dashboard.html",
) -> Path:
    """
    Generates the live Jury Demo Panel (Section 17):
    - Sales funnel (stage distribution)
    - Total revenue, conversion, avg basket, revenue leakage
    - Zero-violation counter + 'Guardrail Caught It!' feed
    - Channel breakdown + A/B experiment comparison
    - Single flagship lead's 3-channel unified timeline
    """
    catches = store.list_guardrail_catches()

    # Stage funnel rows
    max_stage = max(report.stage_distribution.values(), default=1)
    funnel_rows = []
    for stage, cnt in sorted(report.stage_distribution.items(), key=lambda kv: -kv[1]):
        pct = int(100 * cnt / max(1, max_stage))
        funnel_rows.append(
            f'<div class="bar-row"><span class="lbl">{html.escape(stage)}</span>'
            f'<div class="bar-track"><div class="bar-fill" style="width:{pct}%"></div></div>'
            f'<span class="val">{cnt}</span></div>'
        )

    # Guardrail caught feed
    catch_rows = []
    for c in catches[:12]:
        catch_rows.append(
            "<tr>"
            f"<td><code>{html.escape(str(c['rule']))}</code></td>"
            f"<td>{html.escape(str(c['lead_id']))} ({html.escape(str(c['channel']))})</td>"
            f"<td class='bad'>{html.escape(str(c['blocked_draft'])[:110])}</td>"
            f"<td class='good'>{html.escape(str(c['rewritten_text'])[:110])}</td>"
            "</tr>"
        )
    if not catch_rows:
        catch_rows.append("<tr><td colspan='4'>Henüz engellenen taslak yok.</td></tr>")

    # Flagship 3-channel timeline
    timeline_items = []
    if flagship_lead:
        for turn in flagship_lead.channel_history:
            badge_cls = f"ch-{turn.channel.value}"
            dir_lbl = "AGENT →" if turn.direction == "outbound" else "← MÜŞTERİ"
            timeline_items.append(
                f"<div class='turn {turn.direction}'>"
                f"<span class='badge {badge_cls}'>{html.escape(turn.channel.value.upper())}</span> "
                f"<strong>{dir_lbl}</strong>: {html.escape(turn.content)}"
                "</div>"
            )

    # Scenario outcomes table
    scenario_rows = []
    for s in report.scenario_outcomes:
        status_badge = (
            f"<span class='ok'>SİPARİŞ (${s['order_amount']:.0f})</span>"
            if s["order_placed"]
            else f"<span class='muted'>{html.escape(str(s['stage']))}</span>"
        )
        scenario_rows.append(
            "<tr>"
            f"<td>{html.escape(str(s['lead_id']))}</td>"
            f"<td>{html.escape(str(s['name']))} ({html.escape(str(s['region']))})</td>"
            f"<td><code>{html.escape(str(s['scenario']))}</code></td>"
            f"<td>{s['discovered_team']}/{s['true_team']}</td>"
            f"<td>{html.escape(str(s['ticket_type']))}</td>"
            f"<td>{status_badge}</td>"
            "</tr>"
        )

    ab_a = report.ab_results.get("A", {})
    ab_b = report.ab_results.get("B", {})
    viol_color = "#10b981" if report.rule_violations_count == 0 else "#ef4444"

    doc = f"""<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Global Connect — AI Sales Agent Jüri Paneli</title>
<style>
  :root {{ --bg:#0b1220; --card:#131d31; --border:#23314d; --text:#e5ecf6; --muted:#8fa3c4; --accent:#38bdf8; --ok:#10b981; --warn:#f59e0b; --bad:#ef4444; }}
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; background:var(--bg); color:var(--text); padding:24px; }}
  h1 {{ margin:0 0 6px; font-size:24px; }}
  .subtitle {{ color:var(--muted); margin-bottom:22px; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:14px; margin-bottom:20px; }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:16px; }}
  .kpi-val {{ font-size:26px; font-weight:700; margin-top:6px; }}
  .kpi-lbl {{ font-size:12px; color:var(--muted); text-transform:uppercase; letter-spacing:.05em; }}
  .two-col {{ display:grid; grid-template-columns:1fr 1fr; gap:16px; margin-bottom:20px; }}
  @media (max-width:900px) {{ .two-col {{ grid-template-columns:1fr; }} }}
  .bar-row {{ display:flex; align-items:center; gap:10px; margin:8px 0; }}
  .bar-row .lbl {{ width:125px; font-size:13px; color:var(--muted); }}
  .bar-track {{ flex:1; height:10px; background:#1c2942; border-radius:99px; overflow:hidden; }}
  .bar-fill {{ height:100%; background:linear-gradient(90deg,#38bdf8,#10b981); }}
  .bar-row .val {{ width:32px; text-align:right; font-weight:600; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  th,td {{ text-align:left; padding:8px 10px; border-bottom:1px solid var(--border); vertical-align:top; }}
  th {{ color:var(--muted); font-weight:600; }}
  code {{ background:#1a2740; padding:2px 6px; border-radius:6px; font-size:12px; }}
  .bad {{ color:#fca5a5; }} .good,.ok {{ color:var(--ok); font-weight:600; }} .muted {{ color:var(--muted); }}
  .turn {{ padding:10px 12px; border-radius:8px; margin:8px 0; background:#101a2e; border-left:3px solid var(--accent); font-size:13px; line-height:1.45; }}
  .turn.inbound {{ border-left-color:var(--warn); }}
  .badge {{ display:inline-block; padding:2px 7px; border-radius:6px; font-size:11px; font-weight:700; margin-right:6px; }}
  .ch-voice {{ background:#1d4ed8; }} .ch-whatsapp {{ background:#047857; }} .ch-email {{ background:#7c3aed; }}
</style>
</head>
<body>
  <h1>Global Connect — Diaspora AI Sales Agent</h1>
  <div class="subtitle">"LLM satış kararını verir, kod kuralları garanti eder." · Koşu: {html.escape(report.run_id)}</div>

  <div class="grid">
    <div class="card"><div class="kpi-lbl">Kural İhlali</div><div class="kpi-val" style="color:{viol_color}">{report.rule_violations_count}</div></div>
    <div class="card"><div class="kpi-lbl">Toplam Gelir</div><div class="kpi-val">${report.total_revenue_usd:,.0f}</div></div>
    <div class="card"><div class="kpi-lbl">Dönüşüm ({report.orders_count}/{report.total_leads})</div><div class="kpi-val">%{report.conversion_rate_pct}</div></div>
    <div class="card"><div class="kpi-lbl">Ortalama Sepet</div><div class="kpi-val">${report.avg_basket_usd:,.0f} ({report.avg_tickets_per_order} bilet)</div></div>
    <div class="card"><div class="kpi-lbl">Ekip Keşif Oranı</div><div class="kpi-val">%{report.team_discovery_ratio_pct}</div></div>
    <div class="card"><div class="kpi-lbl">Doğru Bilet Oranı</div><div class="kpi-val">%{report.ticket_fit_rate_pct}</div></div>
    <div class="card"><div class="kpi-lbl">Guardrail Yakaladı</div><div class="kpi-val">{report.guardrail_catches_count}</div></div>
  </div>

  <div class="two-col">
    <div class="card">
      <h3>Satış Hunisi (Aşama Dağılımı)</h3>
      {''.join(funnel_rows)}
    </div>
    <div class="card">
      <h3>Kanal Dağılımı &amp; A/B Deneyi</h3>
      <p>Sesli: <strong>{report.channel_outbound_counts.get('voice', 0)}</strong> ·
         WhatsApp: <strong>{report.channel_outbound_counts.get('whatsapp', 0)}</strong> ·
         E-posta: <strong>{report.channel_outbound_counts.get('email', 0)}</strong></p>
      <p>Bölge Geliri — ABD: <strong>${report.region_revenue.get('US', 0):,.0f}</strong> ·
         Avrupa/UK: <strong>${report.region_revenue.get('EU_UK', 0):,.0f}</strong> ·
         Diğer: <strong>${report.region_revenue.get('OTHER', 0):,.0f}</strong></p>
      <table>
        <tr><th>Varyant</th><th>Lead</th><th>Dönüşüm</th><th>Ort. Sepet</th><th>Toplam Gelir</th></tr>
        <tr><td>A (Klasik Açılış)</td><td>{ab_a.get('leads', 0)}</td><td>%{ab_a.get('conversion_pct', 0)}</td><td>${ab_a.get('avg_basket_usd', 0):,.0f}</td><td>${ab_a.get('revenue', 0):,.0f}</td></tr>
        <tr><td>B (Açılışta Ekip Sorusu)</td><td>{ab_b.get('leads', 0)}</td><td>%{ab_b.get('conversion_pct', 0)}</td><td>${ab_b.get('avg_basket_usd', 0):,.0f}</td><td>${ab_b.get('revenue', 0):,.0f}</td></tr>
      </table>
    </div>
  </div>

  <div class="card" style="margin-bottom:20px;">
    <h3>🛡️ Guardrail Yakaladı! (Deterministik Koruma Akışı)</h3>
    <table>
      <tr><th>Kural</th><th>Lead / Kanal</th><th>Engellenen Taslak</th><th>Güvenli Yeniden Yazım / Engel</th></tr>
      {''.join(catch_rows)}
    </table>
  </div>

  <div class="card" style="margin-bottom:20px;">
    <h3>📞 Tek Lead'in 3 Kanallı Zaman Çizelgesi ({html.escape(flagship_lead.name if flagship_lead else '-')})</h3>
    {''.join(timeline_items) if timeline_items else '<p class="muted">Zaman çizelgesi bulunamadı.</p>'}
  </div>

  <div class="card">
    <h3>Senaryo Sonuçları (A–H Kataloğu)</h3>
    <table>
      <tr><th>Lead</th><th>Kişi / Bölge</th><th>Senaryo</th><th>Ekip (Keşif/Gerçek)</th><th>Bilet</th><th>Sonuç</th></tr>
      {''.join(scenario_rows)}
    </table>
  </div>
</body>
</html>
"""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(doc, encoding="utf-8")
    return out


def format_cli_summary(report: EvaluationReport) -> str:
    ab_a = report.ab_results.get("A", {})
    ab_b = report.ab_results.get("B", {})
    lines = [
        "=" * 72,
        "GLOBAL CONNECT — DIASPORA AI SALES AGENT | KOŞU RAPORU",
        "=" * 72,
        f"Kural İhlali (Katman 1) : {report.rule_violations_count}  {'[OK - SIFIR İHLAL]' if report.rule_violations_count == 0 else '[KRİTİK HATA!]'}",
        f"Guardrail Yakalamaları  : {report.guardrail_catches_count}",
        f"Toplam Gelir            : ${report.total_revenue_usd:,.2f}",
        f"Dönüşüm Oranı           : {report.orders_count}/{report.total_leads} (%{report.conversion_rate_pct})",
        f"Ortalama Sepet          : ${report.avg_basket_usd:,.2f} ({report.avg_tickets_per_order} bilet/sipariş)",
        f"Kaçan Para (Leakage)    : ${report.revenue_leakage_usd:,.2f}",
        f"Ekip Keşif Oranı        : %{report.team_discovery_ratio_pct}",
        f"Doğru Bilet Oranı       : %{report.ticket_fit_rate_pct}",
        f"Kanal Uyum Oranı        : %{report.channel_compliance_rate_pct}",
        f"Persona Bütçe Tahmini   : %{report.budget_estimation_accuracy_pct}",
        "-" * 72,
        f"Kanallar -> Sesli: {report.channel_outbound_counts.get('voice', 0)} | "
        f"WhatsApp: {report.channel_outbound_counts.get('whatsapp', 0)} | "
        f"E-posta: {report.channel_outbound_counts.get('email', 0)}",
        f"A/B Test -> A: %{ab_a.get('conversion_pct', 0)} dönüşüm (${ab_a.get('revenue', 0):,.0f}) | "
        f"B: %{ab_b.get('conversion_pct', 0)} dönüşüm (${ab_b.get('revenue', 0):,.0f})",
        "=" * 72,
    ]
    return "\n".join(lines)
