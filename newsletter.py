#!/usr/bin/env python3
"""
Generador de newsletter semanal de noticias IA usando Anthropic (Claude) con web_search.

Requerimientos: ver README_DEPLOY.md y .env.example
"""
import os
import json
import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime, timedelta
import requests
import feedparser
from dotenv import load_dotenv

load_dotenv()

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
GMAIL_USER = os.getenv("GMAIL_USER")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD")
RECIPIENT_EMAIL = os.getenv("RECIPIENT_EMAIL")
USE_FREE_RSS = os.getenv("USE_FREE_RSS", "0") == "1"

if not all([GMAIL_USER, GMAIL_APP_PASSWORD, RECIPIENT_EMAIL]):
    logging.warning("Some environment variables are missing. Check .env")

LOG_FILE = "newsletter.log"
logging.basicConfig(level=logging.INFO, filename=LOG_FILE, format="%(asctime)s %(levelname)s %(message)s")

ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
MODEL = "claude-haiku-4-5-20251001"
RSS_FEEDS = [
    "https://blog.n8n.io/rss/",
    "https://venturebeat.com/ai/feed/",
    "https://techcrunch.com/category/artificial-intelligence/feed/",
    "https://huggingface.co/blog/feed.xml",
    "https://www.deeplearning.ai/the-batch/feed/",
    "https://zapier.com/blog/feeds/latest/",
    "https://www.technologyreview.com/feed/",
    "https://feeds.arstechnica.com/arstechnica/index",
]

def call_anthropic_web_search(query: str, days: int = 7, max_articles: int = 20) -> list:
    """Pide a Claude que use su herramienta `web_search` para buscar noticias recientes.
    Devuelve una lista de artículos (dicts) con claves: title, url, source, date, snippet.
    Nota: requiere que la cuenta/modelo tenga la herramienta web_search habilitada.
    """
    prompt = (
        f"Search the web for the most relevant news about: {query} from the last {days} days. "
        "Return a JSON array of articles with fields: title, url, source, date (ISO), snippet. "
        f"Return up to {max_articles} items. Prioritize news about n8n, Make, AI agents, business automation, and LLMs. "
        "If you use a web_search tool, use it. Output only valid JSON." 
    )

    headers = {
        "x-api-key": ANTHROPIC_API_KEY,
        "anthropic-version": "2023-06-01",
        "Content-Type": "application/json",
    }
    payload = {
        "model": MODEL,
        "max_tokens": 2048,
        "messages": [{"role": "user", "content": prompt}],
    }

    resp = requests.post(ANTHROPIC_API_URL, headers=headers, json=payload, timeout=60)
    resp.raise_for_status()
    data = resp.json()

    text = None
    if isinstance(data, dict):
        content = data.get("content", [])
        if content and isinstance(content, list):
            text = content[0].get("text", "")
    if not text:
        text = json.dumps(data)

    # Extraer primer bloque JSON dentro del texto
    try:
        # Buscar comienzo de '[' y final correspondiente
        start = text.index("[")
        end = text.rindex("]") + 1
        json_text = text[start:end]
        articles = json.loads(json_text)
        return articles
    except Exception:
        logging.exception("No se pudo parsear JSON desde la respuesta de Anthropic")
        # Intentar devolver la respuesta completa como un único artículo
        return [{"title": "Anthropic response", "url": "", "source": "anthropic", "date": datetime.utcnow().isoformat(), "snippet": text}]


def prioritize_and_filter(articles: list) -> list:
    """Filtra y prioriza artículos según keywords y relevancia aproximada."""
    keywords = ["n8n", "make", "Make.com", "AI agent", "agents", "automation", "business automation", "LLM", "large language model", "ChatGPT"]
    scored = []
    for a in articles:
        title = (a.get("title") or "").lower()
        snippet = (a.get("snippet") or "").lower()
        score = 0
        for kw in keywords:
            if kw.lower() in title:
                score += 3
            if kw.lower() in snippet:
                score += 1
        # Extra: prefer items con url
        if a.get("url"):
            score += 1
        scored.append((score, a))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [item for score, item in scored]


def ask_anthropic_for_summary(articles: list, top_n: int = 5) -> dict:
    """Pide a Claude un resumen ejecutivo de las top N noticias. Devuelve dict con 'summary' y 'highlights'."""
    if not ANTHROPIC_API_KEY:
        return simple_summary_from_articles(articles, top_n=top_n)

    items_text = "\n".join([f"- {a.get('title')} ({a.get('url')})\n  {a.get('snippet')}" for a in articles[:20]])
    prompt = (
        "You are an assistant that extracts the top {top_n} most important news items and writes an executive summary.\n"
        "Given these articles:\n"
        f"{items_text}\n\n"
        "Return a JSON object with keys: 'executive_summary' (a concise paragraph), 'top_items' (array of objects with title,url,summary), and 'timestamp'. "
        "Make summaries short (1-3 sentences) and prioritize novelty and business impact. Output only JSON."
    ).format(top_n=top_n)

    headers = {
        "x-api-key": ANTHROPIC_API_KEY,
        "anthropic-version": "2023-06-01",
        "Content-Type": "application/json",
    }
    payload = {
        "model": MODEL,
        "max_tokens": 1024,
        "messages": [{"role": "user", "content": prompt}],
    }
    resp = requests.post(ANTHROPIC_API_URL, headers=headers, json=payload, timeout=60)
    resp.raise_for_status()
    data = resp.json()

    content = data.get("content", [])
    text = content[0].get("text", "") if content else json.dumps(data)
    try:
        start = text.index("{")
        end = text.rindex("}") + 1
        json_text = text[start:end]
        summary = json.loads(json_text)
        return summary
    except Exception:
        logging.exception("Error parsing summary JSON from Anthropic")
        return simple_summary_from_articles(articles, top_n=top_n)


def simple_summary_from_articles(articles: list, top_n: int = 5) -> dict:
    executive = "Resumen de noticias basado en fuentes RSS libres. Los artículos seleccionados están ordenados por relevancia y fecha."
    top_items = []
    for article in articles[:top_n]:
        title = article.get("title") or "Sin título"
        url = article.get("url") or article.get("link") or ""
        snippet = article.get("snippet") or article.get("summary") or "Resumen no disponible."
        top_items.append({"title": title, "url": url, "summary": snippet})
    return {"executive_summary": executive, "top_items": top_items, "timestamp": datetime.utcnow().isoformat()}


def build_html_email(executive_summary: str, top_items: list) -> str:
    date_str = datetime.utcnow().strftime("%d %b %Y")
    week_num = datetime.utcnow().isocalendar()[1]

    cards = ""
    for i, item in enumerate(top_items[:5]):
        title = item.get("title") or "Sin título"
        url = item.get("url") or "#"
        summary = item.get("summary") or item.get("snippet") or ""
        source = item.get("source") or ""
        badge = f'<span style="display:inline-block;background:#f0f4ff;color:#4f6ef7;font-size:11px;font-weight:600;padding:2px 8px;border-radius:20px;margin-bottom:10px;letter-spacing:0.3px;">{source}</span>' if source else ""
        border_top = "border-top:1px solid #eef0f5;" if i > 0 else ""
        cards += f"""
        <tr>
          <td style="padding:22px 0;{border_top}">
            {badge}
            <h3 style="margin:0 0 8px 0;font-size:16px;font-weight:700;line-height:1.4;">
              <a href="{url}" style="color:#1a1a2e;text-decoration:none;">{title}</a>
            </h3>
            <p style="margin:0 0 10px 0;font-size:14px;color:#555;line-height:1.6;">{summary[:220]}{"…" if len(summary) > 220 else ""}</p>
            <a href="{url}" style="font-size:13px;color:#4f6ef7;font-weight:600;text-decoration:none;">Leer más →</a>
          </td>
        </tr>"""

    html = f"""<!doctype html>
<html lang="es">
<head>
  <meta charset="UTF-8"/>
  <meta name="viewport" content="width=device-width,initial-scale=1.0"/>
  <meta http-equiv="X-UA-Compatible" content="IE=edge"/>
  <title>IA Weekly</title>
</head>
<body style="margin:0;padding:0;background-color:#f5f6fa;font-family:Arial,Helvetica,sans-serif;-webkit-text-size-adjust:none;">

  <!-- Wrapper -->
  <table width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:#eef0f5;">
    <tr>
      <td align="center" style="padding:32px 16px;">

        <!-- Card -->
        <table width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:620px;">

          <!-- Header -->
          <tr>
            <td style="background:#ffffff;border-radius:12px 12px 0 0;padding:32px 40px 24px 40px;border-bottom:3px solid #4f6ef7;">
              <p style="margin:0 0 6px 0;font-size:11px;font-weight:700;letter-spacing:2px;color:#4f6ef7;text-transform:uppercase;">Semana {week_num} · {date_str}</p>
              <h1 style="margin:0 0 6px 0;font-size:26px;font-weight:800;color:#1a1a2e;letter-spacing:-0.5px;">IA Weekly</h1>
              <p style="margin:0;font-size:14px;color:#6b7280;">Tu resumen semanal de inteligencia artificial y automatización</p>
            </td>
          </tr>

          <!-- Summary box -->
          <tr>
            <td style="background:#f0f4ff;padding:20px 40px;">
              <p style="margin:0;font-size:14px;color:#374151;line-height:1.7;">{executive_summary}</p>
            </td>
          </tr>

          <!-- Body -->
          <tr>
            <td style="background:#ffffff;border-radius:0 0 12px 12px;padding:8px 40px 32px 40px;">

              <p style="font-size:11px;font-weight:700;letter-spacing:2px;color:#9ba8c0;text-transform:uppercase;margin:28px 0 16px 0;">Top noticias</p>

              <table width="100%" cellpadding="0" cellspacing="0" border="0">
                {cards}
              </table>

            </td>
          </tr>

          <!-- Footer -->
          <tr>
            <td style="padding:24px 40px;text-align:center;">
              <p style="margin:0 0 6px 0;font-size:12px;color:#9ba8c0;">Generado automáticamente · {date_str}</p>
              <p style="margin:0;font-size:12px;color:#c4c9d8;">Fuentes: n8n Blog · VentureBeat AI · TechCrunch AI · Hugging Face · The Batch · Zapier · MIT Tech Review · Ars Technica</p>
            </td>
          </tr>

        </table>
      </td>
    </tr>
  </table>

</body>
</html>"""
    return html


def send_email(subject: str, html_body: str, recipient: str):
    msg = MIMEMultipart("alternative")
    msg["From"] = GMAIL_USER
    msg["To"] = recipient
    msg["Subject"] = subject
    part = MIMEText(html_body, "html")
    msg.attach(part)

    with smtplib.SMTP("smtp.gmail.com", 587) as server:
        server.ehlo()
        server.starttls()
        server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
        server.sendmail(GMAIL_USER, [recipient], msg.as_string())


def send_alert(error_message: str):
    subject = "[ALERTA] Newsletter IA — fallo"
    body = f"Ha ocurrido un error al generar el newsletter:\n\n{error_message}\n\nRevisa el log en el servidor."
    try:
        # Enviar texto plano
        msg = MIMEMultipart()
        msg["From"] = GMAIL_USER
        msg["To"] = RECIPIENT_EMAIL
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))
        with smtplib.SMTP("smtp.gmail.com", 587) as server:
            server.ehlo()
            server.starttls()
            server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
            server.sendmail(GMAIL_USER, [RECIPIENT_EMAIL], msg.as_string())
    except Exception:
        logging.exception("No se pudo enviar el email de alerta")


def fetch_free_rss_articles(feeds: list, days: int = 7, max_articles: int = 20) -> list:
    cutoff = datetime.utcnow() - timedelta(days=days)
    articles = []
    for feed_url in feeds:
        parsed = feedparser.parse(feed_url)
        source = parsed.feed.get("title", feed_url)
        for entry in parsed.entries:
            published = None
            if hasattr(entry, "published_parsed") and entry.published_parsed:
                published = datetime(*entry.published_parsed[:6])
            elif hasattr(entry, "updated_parsed") and entry.updated_parsed:
                published = datetime(*entry.updated_parsed[:6])
            if published and published < cutoff:
                continue
            snippet = getattr(entry, "summary", "")
            articles.append({
                "title": getattr(entry, "title", "Sin título"),
                "url": getattr(entry, "link", ""),
                "source": source,
                "date": published.isoformat() if published else datetime.utcnow().isoformat(),
                "snippet": snippet,
            })
    articles.sort(key=lambda x: x.get("date", ""), reverse=True)
    return articles[:max_articles]


def main():
    try:
        if USE_FREE_RSS or not ANTHROPIC_API_KEY:
            logging.info("Usando modo de prueba RSS gratuito")
            articles = fetch_free_rss_articles(RSS_FEEDS, days=7, max_articles=25)
        else:
            try:
                query = "artificial intelligence OR AI OR automation OR n8n OR Make.com OR Make OR agents OR LLM"
                articles = call_anthropic_web_search(query=query, days=7, max_articles=25)
            except Exception:
                logging.exception("Fallo Anthropic, cayendo a RSS gratuito")
                articles = fetch_free_rss_articles(RSS_FEEDS, days=7, max_articles=25)

        filtered = prioritize_and_filter(articles)
        if USE_FREE_RSS or not ANTHROPIC_API_KEY:
            summary = simple_summary_from_articles(filtered, top_n=5)
        else:
            summary = ask_anthropic_for_summary(filtered, top_n=5)

        executive = summary.get("executive_summary") or ""
        top_items = summary.get("top_items") or filtered[:5]

        html = build_html_email(executive, top_items)
        send_email(subject=f"IA Weekly — {datetime.utcnow().strftime('%Y-%m-%d')}", html_body=html, recipient=RECIPIENT_EMAIL)
        logging.info("Newsletter enviado correctamente")
    except Exception as e:
        logging.exception("Error general al generar/enviar newsletter")
        try:
            send_alert(str(e))
        except Exception:
            logging.exception("Fallo al intentar notificar por email")


if __name__ == "__main__":
    main()
