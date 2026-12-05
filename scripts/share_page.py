"""Daily share page: one link that carries the image, the intelligence and every source link."""
from __future__ import annotations

from html import escape

from daily_card import BRIEF_ITEMS, extra_feed, pick_items
from signals import mention_price

SITE = "https://gaaiyun.github.io/gpu-5500-brief/"
# Mainland mirror: nginx on our own server caching the GitHub Pages site. GitHub stays the primary link.
MIRROR = "https://8.134.9.77/gpu5500/"


def page_url(day, base=SITE):
    return f"{base}daily/{day}.html"


def image_url(day):
    return f"{SITE}daily/{day}.png"


def price_lines(state, link=None):
    """One line per dated quote; converted foreign prices carry their native price and rate date."""
    board = state["price_board"]
    fx = board.get("fx") or {}
    e = escape if link else str
    lines = []
    for r in board["rows"]:
        label = link(r) if link else r["label"]
        if r["converted"]:
            text = f"{r['native'].split('（')[0]} {r['text']}（{r['date']}；按{fx['label']} {fx['date']} 折算）"
        elif r["low"]:
            text = f"{r['text']}（{r['date']}）"
        else:
            text = f"{r['native']}（{r['date']}；汇率未取得，未折算）"
        lines.append(f"{label} {e(text)}")
    return lines


def body_html(state, image=None, brief=False):
    """Plain tags only, so the same body renders in the share page and in a PushPlus message.
    The hosted page passes a relative image so its mirror copy loads the image from the mirror too.
    `brief` keeps a push message within PushPlus's size limit; the full lists stay on the page it links to."""
    market = state["channel"]
    p, stats = market["latest"], market["stats"]
    day = state["date"]
    e = escape
    if state.get("price_board"):
        rows = price_lines(state, lambda r: f"<a href=\"{e(r['url'])}\">{e(r['label'])}</a>" if r["url"] else e(r["label"]))
        digest = state.get("digest")
        if digest:
            items = "".join(f"<br>[{e(i['tag'])}] " + (f"<a href=\"{e(i['url'])}\">{e(i['text'])}</a>" if i.get("url") else e(i["text"])) for i in digest["items"])
            head = [f"<p><b>今日新增：{e(digest['headline'])}</b>{items}</p>"]
        else:
            head = [f"<p><b>今日变化</b>：{e(state['price_board']['summary'])}</p>"]
        head.append("<p><b>价格证据（按原始日期）</b><br>" + "<br>".join(rows) + "</p>")
    else:
        head = [f"<p><b>渠道（{e(p['date'])}）</b>卖均 ¥{p['ask']:,}，买均 ¥{p['bid']:,}，中间值日变动 {stats['day_pct']:+.2f}%；"
                f"最低挂价 ¥{market['min_ask']:,}（交期 {e(market.get('delivery') or '未标明')}，原报价 {e(market.get('quote_date') or '未标明')}）。"
                f"来源：<a href=\"{e(market.get('homepage') or market['source_url'])}\">宽泛采销</a></p>"]
    parts = head + [
        f"<p><img src=\"{e(image or image_url(day))}\" alt=\"RTX PRO 5500 行情日报 {e(day)}\" style=\"width:100%;height:auto\"></p>",
        "<h3>今日判断</h3>",
    ]
    for item in state["daily_brief"]["items"]:
        parts.append(f"<p><b>{e(item['title'])}</b>：{e(item['text'])}</p>")
    parts.append("<h3>市场情报</h3>")
    for n, item in enumerate(pick_items(state, BRIEF_ITEMS if brief else None), 1):
        parts.append(
            f"<p><b>{n}. {e(item['title'])}</b>（{e(item['date'])}）<br>"
            f"事实：{e(item['summary'])}<br>"
            f"影响：{e(item['impact'])}<br>"
            f"跟进：{e(item['watch'])}<br>"
            f"来源：<a href=\"{e(item['url'])}\">{e(item['source'])}</a></p>")
    all_feed = extra_feed(state, 14)
    feed = [x for x in all_feed if x.get("scope") != "context"]
    related = [x for x in all_feed if x.get("scope") == "context"]
    if related:
        parts.append("<h3>相关动态（影响供需，不是 5500 本身）</h3>")
        for item in related[:4]:
            parts.append(f"<p><b>{e(item['title'])}</b>（{e(item['published_at'])}，{e(item['publisher'])}）<br>{e(item['summary'])}<br>"
                         f"含义：{e(item['impact'])}<br>来源：<a href=\"{e(item['url'])}\">{e(item['publisher'])}</a></p>")
    mentions = (state.get("feed") or {}).get("mentions") or []
    if mentions:
        rows = [f"{e(m['date'][5:])} {e(m['publisher'])}：{e(mention_price(m))}" + (f" <a href=\"{e(m['url'])}\">来源</a>" if m["url"] else "") for m in mentions[:8]]
        parts.append("<h3>网上价格说法（未核实，不计入大陆报价区间）</h3><p>" + "<br>".join(rows) + "</p>")
    channel = (state.get("feed") or {}).get("channel") or []
    if channel:
        rows = [f"{e(c['date'][5:])} {e(c['publisher'])}：<a href=\"{e(c['url'])}\">{e(c['title'])}</a>" for c in channel[:5]]
        parts.append("<h3>渠道声明（商家自述，未核实）</h3><p>" + "<br>".join(rows) + "</p>")
    if feed:
        parts.append("<h3>全网追踪（AI 读原文核对）</h3>")
        for item in feed[:6]:
            checks = "".join(f"<br>【{e(c['status'])}】{e(c['text'])}" + (f" <a href=\"{e(c['ref'])}\">出处</a>" if c["ref"] else "")
                             for c in item.get("claims", []))
            parts.append(
                f"<p><b>[{e(item.get('tier', '核实'))}·{e(item['grade_label'])}] {e(item['title'])}</b>（{e(item['published_at'])}，{e(item['publisher'])}）<br>"
                f"事实：{e(item['summary'])}<br>影响：{e(item['impact'])}<br>跟进：{e(item['watch'])}{checks}<br>"
                f"来源：<a href=\"{e(item['url'])}\">{e(item['publisher'])}</a></p>")
    leads = (state.get("feed") or {}).get("leads", [])
    if leads:
        parts.append("<h3>未核实线索（只给链接，点开自行判断）</h3>")
        parts.append("<p>" + "<br>".join(
            f"<a href=\"{e(x['url'])}\">{e(x['title'])}</a>（{e(x['publisher'])}{'，' + e(x['published_at']) if x['published_at'] else ''}）"
            + (f"<br><small>{e(x['snippet'])}</small>" if x["snippet"] else "") for x in leads[:5 if brief else 10]) + "</p>")
    parts.append("<p>口径：海外价格按当日汇率折算，汇率变动不是新报价，未含关税运费；渠道挂价为平台期货报盘，不是成交价；媒体价格未统一税费、数量和交期。没有新证据时不改预测。</p>"
                 if state.get("price_board") else
                 "<p>口径：渠道价为宽泛采销平台参考，不是成交价；媒体价格未统一税费、数量和交期。没有新证据时不改预测。</p>")
    parts.append(f"<p>完整曲线、报价对照与研究报告：<a href=\"{SITE}\">{SITE}</a><br>国内打不开时用镜像：<a href=\"{MIRROR}\">{MIRROR}</a></p>")
    parts.append("<p>看到闲鱼、微信群或供应商的报价，<a href=\"https://github.com/gaaiyun/gpu-5500-brief/issues/new?template=quote.yml\">在这里登记</a>（可贴链接和截图），几分钟后上网站，白天会以快讯推到群里，22 点后登记的进明早晨报。</p>")
    return "\n".join(parts)


def page_html(state):
    day = state["date"]
    p = state["channel"]["latest"]
    title = f"RTX PRO 5500 大陆行情日报 {day}"
    board = state.get("price_board")
    dom = (board or {}).get("domestic")
    if dom:
        summary = f"大陆报价 {dom['low']:,}-{dom['high']:,} 元 · " + ((state.get("digest") or {}).get("headline") or board["summary"])
    else:
        summary = f"卖均 ¥{p['ask']:,} · 买均 ¥{p['bid']:,} · 6 条带来源的市场情报"
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title><meta name="description" content="{escape(summary)}">
<meta property="og:title" content="{escape(title)}"><meta property="og:description" content="{escape(summary)}">
<meta property="og:image" content="{escape(image_url(day))}">
<style>
@font-face{{font-family:NSC;src:url(../assets/serif-sc.woff2) format("woff2");font-weight:600;font-display:swap}}
:root{{color-scheme:light dark;--bg:#F4F6F9;--ink:#10151C;--text:#2A313C;--muted:#5F6876;--link:#1F6AA5;--line:#DCE1E9}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0F1318;--ink:#E8EBF0;--text:#C9CED6;--muted:#8E96A3;--link:#5AA6D2;--line:#272C35}}}}
body{{margin:0;background:var(--bg);color:var(--text);font:17px/1.8 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif}}
main{{max-width:720px;margin:0 auto;padding:22px 18px 48px;box-sizing:border-box}}
h1,h3{{color:var(--ink);font-family:NSC,"Noto Serif SC","Songti SC",serif;font-weight:600}}
h1{{font-size:25px;line-height:1.35;margin:0 0 14px;padding-bottom:12px;border-bottom:1px solid var(--ink)}}
h3{{font-size:19px;margin:26px 0 6px;padding-top:14px;border-top:1px solid var(--line)}}
p{{margin:10px 0;overflow-wrap:anywhere}} a{{color:var(--link);text-underline-offset:3px}} img{{display:block;border:1px solid var(--line)}}
</style></head>
<body><main><h1>{escape(title)}</h1>
{body_html(state, image=f"{day}.png")}
</main></body></html>
"""
