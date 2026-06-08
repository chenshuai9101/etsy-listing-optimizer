#!/usr/bin/env python3
import csv
import io
import json
import os
import sqlite3
import time
import urllib.error
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "etsy_optimizer.db"
MODEL = os.environ.get("OPENAI_MODEL", "gpt-4.1-mini")
MAX_INPUT_CHARS = 3500
MAX_BATCH_ROWS = int(os.environ.get("MAX_BATCH_ROWS", "20"))


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            create table if not exists optimizations (
                id integer primary key autoincrement,
                created_at text not null,
                product_name text not null,
                category text,
                market text,
                original_title text,
                result_json text not null
            )
            """
        )


def esc(value):
    return (
        str(value or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def read_body(handler):
    length = int(handler.headers.get("Content-Length", 0))
    return handler.rfile.read(length).decode("utf-8")


def now_utc():
    return datetime.utcnow().isoformat(timespec="seconds") + "Z"


def save_result(product, result):
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            """
            insert into optimizations (
                created_at, product_name, category, market, original_title, result_json
            ) values (?, ?, ?, ?, ?, ?)
            """,
            (
                now_utc(),
                product.get("product_name", ""),
                product.get("category", ""),
                product.get("market", ""),
                product.get("original_title", ""),
                json.dumps(result, ensure_ascii=False),
            ),
        )
        return cur.lastrowid


def list_results():
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        return conn.execute(
            """
            select id, created_at, product_name, category, market, original_title
            from optimizations
            order by id desc
            limit 100
            """
        ).fetchall()


def get_result(result_id):
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("select * from optimizations where id = ?", (result_id,)).fetchone()
    if not row:
        return None
    data = dict(row)
    data["result"] = json.loads(data["result_json"])
    return data


def get_recent_export_rows(limit=100):
    rows = []
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        db_rows = conn.execute(
            """
            select * from optimizations
            order by id desc
            limit ?
            """,
            (limit,),
        ).fetchall()
    for row in db_rows:
        result = json.loads(row["result_json"])
        rows.append(
            {
                "id": row["id"],
                "created_at": row["created_at"],
                "product_name": row["product_name"],
                "category": row["category"],
                "market": row["market"],
                "original_title": row["original_title"],
                "optimized_title": result.get("optimized_title", ""),
                "tags": ", ".join(result.get("tags", [])),
                "bullet_points": " | ".join(result.get("bullet_points", [])),
                "description": result.get("description", ""),
                "ad_copy": result.get("ad_copy", ""),
                "seo_score": result.get("seo_score", ""),
                "notes": result.get("notes", ""),
            }
        )
    return rows


def build_prompt(product):
    source = json.dumps(product, ensure_ascii=False)[:MAX_INPUT_CHARS]
    return f"""
You are an Etsy listing SEO specialist. Optimize the product listing for a small cross-border ecommerce seller.

Input product data:
{source}

Return ONLY valid JSON with these exact keys:
{{
  "optimized_title": "A clear Etsy-style title under 140 characters",
  "tags": ["13 Etsy tags, each concise and search-friendly"],
  "description": "Conversion-focused product description in English",
  "bullet_points": ["5 concise selling points"],
  "ad_copy": "Short ad copy under 220 characters",
  "seo_score": 0-100,
  "notes": "Short explanation of the changes"
}}

Rules:
- Do not invent certifications, materials, dimensions, shipping promises, medical claims, or handmade status.
- If important facts are missing, write cautious copy and mention what needs verification in notes.
- Use the target market and category if provided.
- Keep the title readable, not keyword-stuffed.
""".strip()


def call_openai(product):
    if os.environ.get("TEMPLATE_ONLY") == "1":
        return None
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return None

    payload = {
        "model": MODEL,
        "input": [
            {
                "role": "system",
                "content": "Return strict JSON only. You optimize ecommerce listings without inventing facts.",
            },
            {"role": "user", "content": build_prompt(product)},
        ],
        "max_output_tokens": 1300,
        "temperature": 0.35,
    }
    req = urllib.request.Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"OpenAI API error {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"OpenAI API network error: {exc.reason}") from exc

    text = body.get("output_text", "")
    if not text:
        chunks = []
        for item in body.get("output", []):
            for content in item.get("content", []):
                if content.get("type") in {"output_text", "text"} and content.get("text"):
                    chunks.append(content["text"])
        text = "\n".join(chunks)
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Model returned non-JSON content: {text[:500]}") from exc


def fallback_optimize(product):
    name = product.get("product_name") or product.get("original_title") or "Custom Product"
    category = product.get("category") or "gift"
    market = product.get("market") or "US"
    material = product.get("materials") or "quality material"
    use_case = product.get("use_case") or "daily use, gifting, and home decor"
    base = name.replace("|", " ").replace(",", " ").strip()
    title = f"{base} - {category.title()} Gift for {market} Buyers, Personalized Style, Handmade Look"
    title = title[:137].rstrip() + "..." if len(title) > 140 else title
    tags = [
        "personalized gift",
        "custom gift",
        "etsy gift",
        "gift for her",
        "gift for him",
        "home decor",
        "unique gift",
        "handmade style",
        "custom decor",
        "birthday gift",
        "holiday gift",
        "small business",
        category.lower()[:20],
    ]
    return {
        "optimized_title": title,
        "tags": tags[:13],
        "description": (
            f"Make your listing easier to understand with a clear product promise. "
            f"This {base} is positioned for {use_case}. It is suitable for shoppers in the {market} market "
            f"who want a thoughtful, easy-to-gift item. Material/details provided: {material}. "
            "Please verify exact size, production method, shipping time, and personalization options before publishing."
        ),
        "bullet_points": [
            "Clear gift-focused positioning for search and browsing",
            "Readable title with category and buyer intent",
            "Tags cover gift, decor, custom, and occasion-based searches",
            "Description avoids unsupported claims",
            "Copy can be pasted into Etsy, Shopify, or similar platforms",
        ],
        "ad_copy": f"Discover {base}: a thoughtful {category} option for gifting, decor, and everyday use.",
        "seo_score": 72,
        "notes": "Template mode was used. Add exact dimensions, materials, recipient, occasion, and competitor keywords for better results.",
    }


def optimize_product(product):
    ai_result = call_openai(product)
    if ai_result:
        return normalize_result(ai_result)
    return normalize_result(fallback_optimize(product))


def normalize_result(result):
    result.setdefault("optimized_title", "")
    result.setdefault("tags", [])
    result.setdefault("description", "")
    result.setdefault("bullet_points", [])
    result.setdefault("ad_copy", "")
    result.setdefault("seo_score", "")
    result.setdefault("notes", "")
    if not isinstance(result["tags"], list):
        result["tags"] = [str(result["tags"])]
    if not isinstance(result["bullet_points"], list):
        result["bullet_points"] = [str(result["bullet_points"])]
    return result


def parse_csv_upload(raw_body, content_type):
    if "multipart/form-data" not in content_type:
        return []
    boundary = content_type.split("boundary=", 1)[-1].encode("utf-8")
    body = raw_body.encode("latin1")
    parts = body.split(b"--" + boundary)
    for part in parts:
        if b'name="csv_file"' in part and b"\r\n\r\n" in part:
            content = part.split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n", 1)[0]
            text = content.decode("utf-8-sig", errors="replace")
            return list(csv.DictReader(io.StringIO(text)))
    return []


def layout(title, body):
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)}</title>
  <style>
    :root {{
      --ink: #18212b;
      --muted: #5d6978;
      --line: #d7dde5;
      --soft: #f6f8fb;
      --accent: #0f766e;
      --accent-2: #7c3aed;
      --warn: #a16207;
      --white: #fff;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      color: var(--ink);
      background: var(--white);
      line-height: 1.5;
    }}
    header {{
      border-bottom: 1px solid var(--line);
      background: white;
      position: sticky;
      top: 0;
      z-index: 5;
    }}
    nav {{
      max-width: 1180px;
      margin: 0 auto;
      padding: 14px 20px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 14px;
    }}
    .brand {{ font-weight: 800; font-size: 17px; }}
    .links {{ display: flex; gap: 8px; flex-wrap: wrap; }}
    a {{ color: var(--accent); text-decoration: none; }}
    .links a {{ color: var(--ink); padding: 7px 10px; border-radius: 6px; }}
    .links a:hover {{ background: var(--soft); }}
    main {{ max-width: 1180px; margin: 0 auto; padding: 28px 20px 60px; }}
    h1 {{ font-size: clamp(30px, 4vw, 46px); line-height: 1.08; margin: 16px 0 12px; letter-spacing: 0; }}
    h2 {{ font-size: 22px; margin: 28px 0 12px; letter-spacing: 0; }}
    h3 {{ font-size: 17px; margin: 20px 0 8px; letter-spacing: 0; }}
    p {{ color: var(--muted); margin: 0 0 14px; }}
    .grid {{ display: grid; grid-template-columns: minmax(0, 1fr) 390px; gap: 24px; align-items: start; }}
    .panel {{ border: 1px solid var(--line); border-radius: 8px; background: var(--soft); padding: 18px; }}
    .metrics {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin: 20px 0; }}
    .metric {{ border: 1px solid var(--line); border-radius: 8px; padding: 14px; min-height: 88px; }}
    .metric strong {{ display: block; font-size: 24px; margin-bottom: 4px; }}
    .metric span {{ color: var(--muted); font-size: 13px; }}
    form {{ display: grid; gap: 13px; }}
    label {{ display: grid; gap: 6px; font-weight: 700; font-size: 14px; }}
    input, textarea, select {{
      width: 100%;
      border: 1px solid #c8d1dc;
      border-radius: 6px;
      padding: 10px 11px;
      font: inherit;
      background: white;
      color: var(--ink);
    }}
    textarea {{ min-height: 112px; resize: vertical; }}
    button, .button {{
      border: 0;
      border-radius: 6px;
      min-height: 42px;
      padding: 10px 14px;
      font: inherit;
      font-weight: 800;
      background: var(--accent);
      color: white;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
    }}
    button:hover, .button:hover {{ background: #115e59; color: white; }}
    .secondary {{ background: white; color: var(--ink); border: 1px solid var(--line); }}
    .secondary:hover {{ background: var(--soft); color: var(--ink); }}
    .notice {{ border-left: 4px solid var(--accent); background: #edf8f6; color: #134e4a; padding: 10px 12px; margin: 14px 0; }}
    .warn {{ border-left-color: var(--warn); background: #fffbeb; color: #713f12; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 12px; font-size: 14px; }}
    th, td {{ border-bottom: 1px solid var(--line); padding: 10px 8px; text-align: left; vertical-align: top; }}
    th {{ color: var(--muted); font-weight: 800; }}
    .result {{ border: 1px solid var(--line); border-radius: 8px; padding: 18px; background: white; }}
    .tags {{ display: flex; flex-wrap: wrap; gap: 7px; padding: 0; margin: 10px 0; list-style: none; }}
    .tags li {{ border: 1px solid var(--line); border-radius: 999px; padding: 5px 9px; background: var(--soft); font-size: 13px; }}
    .copybox {{ white-space: pre-wrap; overflow-wrap: anywhere; background: var(--soft); border: 1px solid var(--line); border-radius: 8px; padding: 14px; }}
    .actions {{ display: flex; gap: 10px; flex-wrap: wrap; margin: 16px 0; }}
    .small {{ color: var(--muted); font-size: 13px; }}
    @media (max-width: 860px) {{
      nav {{ align-items: flex-start; flex-direction: column; }}
      .grid {{ grid-template-columns: 1fr; }}
      .metrics {{ grid-template-columns: 1fr; }}
      main {{ padding-top: 18px; }}
    }}
  </style>
</head>
<body>
  <header>
    <nav>
      <div class="brand">Etsy Listing Optimizer</div>
      <div class="links">
        <a href="/">单品优化</a>
        <a href="/batch">CSV 批量</a>
        <a href="/results">结果库</a>
        <a href="/about">项目说明</a>
      </div>
    </nav>
  </header>
  <main>{body}</main>
</body>
</html>"""


def home(error=""):
    status = "模板模式 / Template mode" if os.environ.get("TEMPLATE_ONLY") == "1" else ("AI 模式 / AI mode" if os.environ.get("OPENAI_API_KEY") else "模板模式 / Template mode")
    body = f"""
<section class="grid">
  <div>
    <h1>跨境电商商品上架优化器</h1>
    <p>免费本地版工具。卖家输入商品信息，系统生成 Etsy 风格标题、13 个 tags、英文描述、卖点和广告短文案。数据保存在本机，API Key 使用用户自己的。</p>
    <p>Free local tool for ecommerce sellers. Generate Etsy-style titles, 13 tags, descriptions, selling points, and short ad copy with your own API key.</p>
    <div class="metrics">
      <div class="metric"><strong>13</strong><span>Etsy tags</span></div>
      <div class="metric"><strong>CSV</strong><span>批量导入导出</span></div>
      <div class="metric"><strong>本地</strong><span>数据不上传到第三方服务</span></div>
    </div>
    <div class="notice">当前状态：{status}。设置 <code>OPENAI_API_KEY</code> 后启用 AI；设置 <code>TEMPLATE_ONLY=1</code> 强制模板模式。</div>
    <h2>适合谁 / Who It Is For</h2>
    <p>Etsy、Shopify、eBay、Amazon Handmade、POD 卖家，以及中文商品资料需要转成英文 listing 的跨境团队。</p>
  </div>
  <div class="panel">
    <h2>单品优化 / Single Product</h2>
    {f'<div class="notice warn">{esc(error)}</div>' if error else ''}
    <form method="post" action="/optimize">
      <label>商品名称 / Product name
        <input name="product_name" required placeholder="Custom wooden name sign">
      </label>
      <label>原始标题 / Original title
        <input name="original_title" placeholder="Paste current product title">
      </label>
      <label>类目 / Category
        <input name="category" placeholder="Home decor, jewelry, wedding gift">
      </label>
      <label>目标市场 / Target market
        <input name="market" value="US" placeholder="US, UK, Canada">
      </label>
      <label>材料 / Materials
        <input name="materials" placeholder="Wood, cotton, silver, acrylic">
      </label>
      <label>用途/场景 / Use case
        <textarea name="use_case" placeholder="Wedding gift, nursery decor, birthday gift"></textarea>
      </label>
      <label>商品细节 / Product details
        <textarea name="details" placeholder="Size, color, personalization, production notes, competitor keywords"></textarea>
      </label>
      <button type="submit">生成优化结果 / Optimize</button>
      <div class="small">输入最多约 {MAX_INPUT_CHARS} 字符。CSV 批量默认最多 {MAX_BATCH_ROWS} 行。</div>
    </form>
  </div>
</section>
"""
    return layout("Etsy Listing Optimizer", body)


def batch_page(error="", message=""):
    body = f"""
<h1>CSV 批量优化 / Batch CSV</h1>
<p>上传 CSV，至少包含 <code>product_name</code>。推荐列：<code>original_title</code>, <code>category</code>, <code>market</code>, <code>materials</code>, <code>use_case</code>, <code>details</code>。</p>
{f'<div class="notice warn">{esc(error)}</div>' if error else ''}
{f'<div class="notice">{esc(message)}</div>' if message else ''}
<section class="grid">
  <form class="panel" method="post" action="/batch" enctype="multipart/form-data">
    <label>CSV file
      <input type="file" name="csv_file" accept=".csv,text/csv" required>
    </label>
    <button type="submit">批量优化 / Run Batch</button>
    <p class="small">为控制成本，一次最多处理 {MAX_BATCH_ROWS} 行。Use small batches to control API cost.</p>
  </form>
  <aside class="panel">
    <h2>CSV 示例 / Example</h2>
    <div class="copybox">product_name,original_title,category,market,materials,use_case,details
Custom Name Necklace,Personalized necklace,Jewelry,US,Silver,Gift for her,Adjustable chain and custom name</div>
  </aside>
</section>
"""
    return layout("Batch CSV", body)


def results_page():
    rows = list_results()
    table = "\n".join(
        f"""
        <tr>
          <td><a href="/result?id={row['id']}">#{row['id']}</a></td>
          <td>{esc(row['product_name'])}</td>
          <td>{esc(row['category'])}</td>
          <td>{esc(row['market'])}</td>
          <td>{esc(row['created_at'])}</td>
        </tr>
        """
        for row in rows
    )
    body = f"""
<h1>结果库 / Results</h1>
<p>最近 100 条优化结果保存在本地 SQLite 数据库中。</p>
<div class="actions">
  <a class="button" href="/export.csv">导出 CSV / Export CSV</a>
  <a class="button secondary" href="/">继续优化 / New</a>
</div>
<table>
  <thead><tr><th>ID</th><th>Product</th><th>Category</th><th>Market</th><th>Created</th></tr></thead>
  <tbody>{table or '<tr><td colspan="5">暂无结果 / No results yet</td></tr>'}</tbody>
</table>
"""
    return layout("Results", body)


def result_page(result_id):
    row = get_result(result_id)
    if not row:
        return layout("Not found", "<h1>Not found</h1><p>Result does not exist.</p>")
    result = row["result"]
    tags = "\n".join(f"<li>{esc(tag)}</li>" for tag in result.get("tags", []))
    bullets = "\n".join(f"<li>{esc(item)}</li>" for item in result.get("bullet_points", []))
    body = f"""
<h1>{esc(row['product_name'])}</h1>
<p>{esc(row['category'])} · {esc(row['market'])} · {esc(row['created_at'])}</p>
<div class="actions">
  <a class="button secondary" href="/results">返回结果库 / Back</a>
  <a class="button" href="/export.csv">导出 CSV / Export</a>
</div>
<section class="result">
  <h2>Optimized Title</h2>
  <div class="copybox">{esc(result.get('optimized_title', ''))}</div>
  <h2>Tags</h2>
  <ul class="tags">{tags}</ul>
  <h2>Description</h2>
  <div class="copybox">{esc(result.get('description', ''))}</div>
  <h2>Bullet Points</h2>
  <ul>{bullets}</ul>
  <h2>Ad Copy</h2>
  <div class="copybox">{esc(result.get('ad_copy', ''))}</div>
  <h2>SEO Score</h2>
  <p>{esc(result.get('seo_score', ''))}</p>
  <h2>Notes</h2>
  <div class="copybox">{esc(result.get('notes', ''))}</div>
</section>
"""
    return layout(row["product_name"], body)


def about_page():
    body = """
<h1>项目说明 / Project Notes</h1>
<section class="grid">
  <div>
    <h2>中文</h2>
    <p>这是一个免费开源的跨境电商商品上架优化器。用户可以在本机运行，使用自己的 OpenAI API Key，生成 Etsy/Shopify/eBay 可用的标题、标签、描述和广告文案。</p>
    <p>项目的定位是建立信任：代码公开、数据本地保存、不强制注册、不消耗维护者的 API 成本。</p>
    <p>潜在商业化方式：付费批量优化服务、云端托管版、店铺诊断、定制 prompt、平台导入导出插件。</p>
    <h2>English</h2>
    <p>This is a free, open-source local listing optimizer for cross-border ecommerce sellers. Users run it locally with their own OpenAI API key and generate Etsy/Shopify/eBay-friendly titles, tags, descriptions, and ad copy.</p>
    <p>The project is designed for trust: public code, local data, no mandatory account, and no API cost for the maintainer.</p>
    <p>Possible monetization: paid batch optimization service, hosted cloud version, store audits, custom prompts, and marketplace import/export integrations.</p>
  </div>
  <aside class="panel">
    <h2>安全边界 / Safety</h2>
    <p>工具不会承诺排名、销量或平台审核结果。AI 生成结果需要用户自行核对材料、尺寸、物流、合规声明和品牌词。</p>
    <p>The tool does not promise rankings, sales, or marketplace approval. Users must verify materials, size, shipping, compliance claims, and trademark terms.</p>
  </aside>
</section>
"""
    return layout("About", body)


def csv_response():
    rows = get_recent_export_rows()
    output = io.StringIO()
    fieldnames = [
        "id",
        "created_at",
        "product_name",
        "category",
        "market",
        "original_title",
        "optimized_title",
        "tags",
        "bullet_points",
        "description",
        "ad_copy",
        "seo_score",
        "notes",
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode("utf-8-sig")


class Handler(BaseHTTPRequestHandler):
    def send_html(self, body, status=200):
        encoded = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self.send_html(home())
            return
        if parsed.path == "/batch":
            self.send_html(batch_page())
            return
        if parsed.path == "/results":
            self.send_html(results_page())
            return
        if parsed.path == "/result":
            result_id = int(parse_qs(parsed.query).get("id", ["0"])[0])
            self.send_html(result_page(result_id))
            return
        if parsed.path == "/about":
            self.send_html(about_page())
            return
        if parsed.path == "/export.csv":
            data = csv_response()
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", "attachment; filename=etsy-optimized-listings.csv")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        self.send_html(layout("404", "<h1>404</h1><p>Page not found.</p>"), 404)

    def do_POST(self):
        if self.path == "/optimize":
            form = {key: values[0].strip() for key, values in parse_qs(read_body(self)).items()}
            if not form.get("product_name"):
                self.send_html(home("商品名称 / Product name is required."), 400)
                return
            try:
                result = optimize_product(form)
                result_id = save_result(form, result)
            except Exception as exc:
                self.send_html(home(str(exc)), 500)
                return
            self.send_response(303)
            self.send_header("Location", f"/result?id={result_id}")
            self.end_headers()
            return

        if self.path == "/batch":
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length).decode("latin1")
            rows = parse_csv_upload(raw, self.headers.get("Content-Type", ""))
            if not rows:
                self.send_html(batch_page("CSV 文件为空或格式不正确 / Invalid CSV file."), 400)
                return
            rows = rows[:MAX_BATCH_ROWS]
            count = 0
            try:
                for row in rows:
                    product = {key: (value or "").strip() for key, value in row.items() if key}
                    if not product.get("product_name"):
                        continue
                    result = optimize_product(product)
                    save_result(product, result)
                    count += 1
            except Exception as exc:
                self.send_html(batch_page(str(exc)), 500)
                return
            self.send_html(batch_page(message=f"已处理 {count} 行 / Processed {count} rows."))
            return

        self.send_html(layout("404", "<h1>404</h1><p>Page not found.</p>"), 404)

    def log_message(self, fmt, *args):
        print(f"{time.strftime('%H:%M:%S')} {self.address_string()} {fmt % args}")


def main():
    init_db()
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8877"))
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Etsy Listing Optimizer running at http://{host}:{port}")
    print("Set OPENAI_API_KEY to enable AI mode; set TEMPLATE_ONLY=1 to force template mode.")
    server.serve_forever()


if __name__ == "__main__":
    main()
