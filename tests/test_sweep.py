import sys
import unittest
from datetime import date
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import sweep

TODAY=date(2026,10,27)
EVENTS={"reuters":{"name":"路透社","date":"2026-10-20","text":"中国客户总订单超过600万张，合作方或只获配5%-10%","url":"https://example.com/reuters"},
        "leiphone":{"name":"雷峰网","date":"2026-10-20","text":"大厂采购报价约8.5万元","url":"https://example.com/leiphone"}}
ARTICLE="据路透社报道，三家中国互联网大厂合计订购超过300万块英伟达RTX PRO 5500，客户总订单超过600万张。渠道报价约8.7万元。"


def candidate(**kw):
    base={"url":"https://www.ithome.com/0/900/001.htm","title":"RTX PRO 5500 渠道报价8.7万元","text":ARTICLE,"published_at":"2026-10-26",
          "publisher":"IT之家","source_type":"行业媒体","found_via":"IT之家"}
    base.update(kw);return base


def draft(**kw):
    base={"source_id":"s1","relevant":True,"duplicate_of":"","title":"渠道报价约8.7万元","summary":"IT之家称渠道报价约8.7万元。",
          "impact":"高于8.5万元的大厂采购价。","watch":"核实交期","claims":[]}
    base.update(kw);return base


class FilingTests(unittest.TestCase):
    """cninfo watcher: contract titles rarely name the card (天阳 10-13, 游族 11-04), so the PDF body decides."""
    PAYLOAD={"announcements":[
        {"secCode":"002174","secName":"游族网络","announcementTitle":"关于签署<em>日常经营</em>重大合同的公告","announcementTime":1793721600000,"adjunctUrl":"finalpage/2026-11-04/1.PDF"},
        {"secCode":"301106","secName":"骏成科技","announcementTitle":"关于签订重大采购合同的公告","announcementTime":1794911400000,"adjunctUrl":"finalpage/2026-11-17/2.PDF"},
        {"secCode":"002174","secName":"游族网络","announcementTitle":"律师事务所关于2026年第二次临时股东会法律意见书","announcementTime":1794240000000,"adjunctUrl":"finalpage/2026-11-10/3.PDF"}]}
    BODIES={"1.PDF":"本次采购GPU产品受供应链、行业供需、海外技术管制等因素制约，存在设备分批交付延期、产品性能不达标的风险。游族信息于近日与A公司签署了《销售合同》，游族信息向A公司采购型号为PRO5500(PCIe)的GPU产品，协议总金额为人民币422,500万元（含税，订单价格可能会因原厂或上级供应商调整而发生变动）。",
            "2.PDF":"公司与供应商Z签订了采购合同，采购GPU卡，货物清单9000张GPU卡，合同总金额暂定为人民币76,544.10万元。"}

    def setUp(self):
        self.fetched=[]
        def fetch(url):
            self.fetched.append(url)
            if "fulltextSearch" in url:
                import json
                return json.dumps(self.PAYLOAD).encode(),url,"application/json"
            return b"%PDF-"+self.BODIES[url.rsplit("/",1)[1]].encode(),url,"application/pdf"
        self.old=(sweep.fetch,sweep.pdf_text)
        sweep.fetch=fetch
        sweep.pdf_text=lambda body,pages=10:body[5:].decode()
    def tearDown(self):
        sweep.fetch,sweep.pdf_text=self.old

    def test_search_rows_are_cleaned_and_dated_in_beijing(self):
        rows=sweep.parse_cninfo(self.PAYLOAD)
        self.assertEqual(rows[0]["title"],"游族网络：关于签署日常经营重大合同的公告")
        self.assertEqual(rows[0]["url"],"https://static.cninfo.com.cn/finalpage/2026-11-04/1.PDF")
        self.assertEqual(rows[0]["published_at"],date(2026,11,4))

    def test_the_pdf_decides_between_lead_and_background(self):
        product,context=sweep.filings(date(2026,11,18))
        self.assertEqual([r["title"] for r in product],["游族网络：关于签署日常经营重大合同的公告"])
        self.assertEqual(product[0]["found_via"],"巨潮公告")
        self.assertIn("PRO5500",product[0]["snippet"])
        self.assertEqual([r["title"] for r in context],["骏成科技：关于签订重大采购合同的公告"])
        self.assertFalse(any(u.endswith("3.PDF") for u in self.fetched))

    def test_a_filing_pdf_can_be_read_and_checked(self):
        text,_,published=sweep.read_article("https://static.cninfo.com.cn/finalpage/2026-11-04/1.PDF",limit=3500)
        self.assertIn("422,500",text)
        self.assertIsNone(published)
        with self.assertRaises(ValueError):
            sweep.read_article("https://static.cninfo.com.cn/finalpage/2026-11-17/2.PDF")


class DiscoveryTests(unittest.TestCase):
    def test_classify_by_domain(self):
        self.assertEqual(sweep.classify("https://www.reuters.com/x")[1],"主流媒体")
        self.assertEqual(sweep.classify("https://mp.weixin.qq.com/s/x")[1],"公众号")
        self.assertEqual(sweep.classify("https://news.qq.com/rain/a/x")[1],"公众号")
        self.assertIsNone(sweep.classify("https://unknown-blog.example/x"))

    def test_dates_in_beijing_time(self):
        self.assertEqual(sweep.to_date("Mon, 26 Oct 2026 17:00:00 GMT"),date(2026,10,27))
        self.assertEqual(sweep.to_date("2026-10-27 15:42:34"),date(2026,10,27))
        self.assertEqual(sweep.to_date("20261026T170000Z"),date(2026,10,27))
        self.assertIsNone(sweep.to_date("yesterday"))

    def test_rss_keeps_only_the_product_and_reads_gbk(self):
        xml=('<?xml version="1.0" encoding="gb2312"?><rss><channel>'
             '<item><title>英伟达RTX PRO 5500报价曝光</title><link>http://news.mydrivers.com/1/1.htm</link><pubDate>2026-10-27 09:00:00</pubDate></item>'
             '<item><title>锐龙5 5500F实测</title><link>http://news.mydrivers.com/1/2.htm</link><pubDate>2026-10-27 09:00:00</pubDate></item>'
             '</channel></rss>').encode("gb2312")
        rows=sweep.parse_rss(xml,"快科技")
        self.assertEqual([r["title"] for r in rows],["英伟达RTX PRO 5500报价曝光"])
        self.assertEqual(rows[0]["published_at"],date(2026,10,27))

    def test_sogou_rows_become_title_searches(self):
        html=('<ul class="news-list"><li><div class="txt-box"><h3><a href="/link?url=x">喊出300万张订单,英伟达<em><!--red_beg-->RTX<!--red_end--></em> '
              '<em>PRO</em> <em>5500</em>为何遭到提前订购</a></h3><p class="txt-info">渠道报价</p><div class="s-p"><span class="all-time-y2">某科技</span>'
              '<span class="s2"><script>document.write(timeConvert(\'1792488868\'))</script></span></div></div></li></ul>')
        row=sweep.sogou_page(html)[0]
        self.assertEqual(row["title"],"喊出300万张订单,英伟达RTX PRO 5500为何遭到提前订购")
        self.assertTrue(row["url"].startswith("https://weixin.sogou.com/weixin?type=2&query="))
        self.assertNotIn("/link",row["url"])
        self.assertEqual(row["publisher"],"某科技")
        self.assertTrue(sweep.sogou_blocked("<html>antispider</html>","https://weixin.sogou.com/antispider/?from=x"))


class BingTests(unittest.TestCase):
    FEED=("""<rss version="2.0"><channel>"""
          """<item><title>Nvidia allocates 1% of $70B RTX chip order to China</title>"""
          """<link>http://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;url=https%3a%2f%2fwww.caiwennews.com%2farticle%2f1.shtml&amp;c=1</link>"""
          """<description>first batch by year end</description><pubDate>Tue, 03 Nov 2026 15:59:00 GMT</pubDate></item>"""
          """<item><title>RTX PRO 5500 orders</title><link>https://example.com/direct</link>"""
          """<description></description><pubDate>Tue, 03 Nov 2026 01:00:00 GMT</pubDate></item>"""
          """<item><title>Radeon pricing roundup</title><link>https://example.com/other</link>"""
          """<description>no such card</description><pubDate>Tue, 03 Nov 2026 01:00:00 GMT</pubDate></item>"""
          """</channel></rss>""").encode()

    def test_publisher_address_comes_out_of_the_bing_link(self):
        rows=sweep.parse_bing(self.FEED)
        self.assertEqual(rows[0]["url"],"https://www.caiwennews.com/article/1.shtml")
        self.assertEqual(rows[0]["found_via"],"Bing 新闻")
        self.assertEqual(rows[0]["published_at"],date(2026,11,3))
        self.assertEqual(rows[1]["url"],"https://example.com/direct")

    def test_headline_without_the_model_name_is_kept_but_other_cards_are_not(self):
        self.assertEqual(len(sweep.parse_bing(self.FEED)),2)

    def test_outlets_that_carry_the_story_can_be_read(self):
        for url in ("https://money.udn.com/money/story/5603/9856924","https://www.caiwennews.com/article/1.shtml",
                    "https://www.investing.com/news/x","https://en.sedaily.com/international/x"):
            self.assertIsNotNone(sweep.classify(url),url)


class DraftCheckTests(unittest.TestCase):
    def test_checked_draft_becomes_grade_b(self):
        item=sweep.build_item(draft(),candidate(),EVENTS,TODAY)
        self.assertEqual(item["grade"],"B")
        self.assertTrue(item["id"].startswith("ithome-20261026-"))

    def test_card_price_kept_only_when_printed_in_article(self):
        self.assertEqual(sweep.build_item(draft(price_cny=87000),candidate(),EVENTS,TODAY)["price_cny"],[87000,87000])
        self.assertNotIn("price_cny",sweep.build_item(draft(price_cny=92000),candidate(),EVENTS,TODAY))
        self.assertNotIn("price_cny",sweep.build_item(draft(price_cny=3000000),candidate(),EVENTS,TODAY))

    def test_number_missing_from_article_rejected(self):
        with self.assertRaises(ValueError):sweep.build_item(draft(summary="渠道报价约9.2万元。"),candidate(),EVENTS,TODAY)
        with self.assertRaises(ValueError):sweep.build_item(draft(impact="可能涨到12万元。"),candidate(),EVENTS,TODAY)

    def test_self_media_needs_checked_claims(self):
        post=candidate(url="https://news.qq.com/rain/a/1",source_type="公众号",publisher="腾讯新闻")
        with self.assertRaises(ValueError):sweep.build_item(draft(),post,EVENTS,TODAY)
        claims=[{"text":"客户总订单超过600万张","status":"有出处","ref":"reuters"},
                {"text":"大厂订购超过300万块","status":"有出处","ref":"reuters"},
                {"text":"渠道报价约8.7万元","status":"有出处","ref":"made-up"}]
        item=sweep.build_item(draft(claims=claims),post,EVENTS,TODAY)
        self.assertEqual(item["grade"],"C")
        self.assertEqual([c["status"] for c in item["claims"]],["有出处","无出处","无出处"])
        self.assertEqual(item["claims"][0]["ref"],"https://example.com/reuters")

    def test_claims_matching_a_verified_event_are_sourced(self):
        post=candidate(url="https://news.qq.com/rain/a/1",source_type="公众号",publisher="腾讯新闻",
                       text=ARTICLE+"最终可能只能满足5%至10%。大厂采购报价约8.5万元。")
        claims=[{"text":"最终可能只能满足5%至10%","status":"无出处","ref":""},
                {"text":"大厂采购报价约8.5万元","status":"推算","ref":""},
                {"text":"路透坐实600万张订单","status":"与出处不符","ref":"reuters"}]
        item=sweep.build_item(draft(claims=claims),post,EVENTS,TODAY)
        self.assertEqual([(c["status"],c["ref"]) for c in item["claims"]],
                         [("有出处","https://example.com/reuters"),("有出处","https://example.com/leiphone"),
                          ("与出处不符","https://example.com/reuters")])
        # A lone small figure is too weak to tie a claim to an event.
        self.assertIsNone(sweep.matching_event("9月底上报",EVENTS))

    def test_internal_ids_become_source_names(self):
        item=sweep.build_item(draft(impact="与已收录事件 leiphone 的8.5万元一致"),candidate(),EVENTS,TODAY)
        self.assertEqual(item["impact"],"与雷峰网的8.5万元一致")


class CloudVerifyTests(unittest.TestCase):
    ITEM={"id":"c1","title":"彭博：约600万颗","url":"https://a.example/1","publisher":"彭博","source_type":"主流媒体","published_at":"2026-10-27",
          "summary":"订购约600万颗，总值约700亿美元，约占1%","corroboration":["https://b.example/2"]}

    def reader(self,pages):
        def read(url,**_):
            if url not in pages:raise RuntimeError("blocked")
            return pages[url],"",None
        return read

    def test_numbers_printed_in_the_article_pass(self):
        kept,leads,notes=sweep.verify_cloud([dict(self.ITEM)],set(),TODAY,self.reader({"https://a.example/1":"ordered about 6 million chips worth $70 billion, roughly 1%"}))
        self.assertEqual(kept[0]["ci_checked"],TODAY.isoformat());self.assertEqual(leads,[])

    def test_a_readable_relay_can_stand_in_for_a_paywalled_original(self):
        kept,leads,_=sweep.verify_cloud([dict(self.ITEM)],set(),TODAY,self.reader({"https://b.example/2":"共订购约600万颗，总值约700亿美元，约占1%"}))
        self.assertEqual(len(kept),1)

    def test_invented_number_or_unreadable_page_goes_back_to_links(self):
        kept,leads,notes=sweep.verify_cloud([dict(self.ITEM)],set(),TODAY,self.reader({"https://a.example/1":"约600万颗"}))
        self.assertEqual(kept,[]);self.assertEqual(leads[0]["found_via"],"云端条目未通过复核");self.assertIn("原文没有",notes[0])
        kept,leads,notes=sweep.verify_cloud([dict(self.ITEM)],set(),TODAY,self.reader({}))
        self.assertEqual(kept,[]);self.assertIn("blocked",notes[0])

    def test_items_already_on_main_are_not_read_again(self):
        kept,_,_=sweep.verify_cloud([dict(self.ITEM)],{"https://a.example/1"},TODAY,self.reader({}))
        self.assertEqual(len(kept),1)

    def test_committed_room_holds_short_snippets_only(self):
        text="第一句没有数字。"+"未来4个月预计只到数万颗，约占订单1%。"+"甲"*300+"5500售价9万元。"
        entry=sweep.room_entry({"url":"https://x/1","title":"t","published_at":TODAY,"text":text},"5500",TODAY)
        self.assertEqual(entry["published_at"],TODAY.isoformat());self.assertNotIn("text",entry)
        self.assertTrue(all(len(s)<=80 for s in entry["snippets"]))
        self.assertIn("约占订单1%",entry["snippets"][0])

    def test_room_expires_and_keeps_the_newest_reading(self):
        old=[{"url":"https://x/1","seen_at":"2026-10-01"},{"url":"https://x/2","seen_at":"2026-10-26","snippets":["旧"]}]
        room=sweep.merge_room(old,[{"url":"https://x/2","seen_at":"2026-10-27","snippets":["新"],"published_at":"2026-10-27"}],TODAY)
        self.assertEqual([(r["url"],r["snippets"]) for r in room],[("https://x/2",["新"])])


class TakeMergeTests(unittest.TestCase):
    def test_cloud_draft_wins_on_the_same_day_and_an_older_note_never_returns(self):
        old,new={"take":{"date":"2026-11-04","text":"旧稿"}},{"take":{"date":"2026-11-04","text":"新稿"}}
        self.assertEqual(sweep.newest_take(old,new)["text"],"新稿")
        self.assertEqual(sweep.newest_take({"take":{"date":"2026-11-05","text":"今天"}},new)["text"],"今天")
        self.assertIsNone(sweep.newest_take({},None))


class RepostTests(unittest.TestCase):
    def test_self_media_post_with_only_known_figures_is_a_repost(self):
        post={"source_type":"公众号","title":"腾讯新闻：大厂疯抢","summary":"中国客户总订单超过600万张"}
        self.assertEqual(sweep.repost_of(post,EVENTS),"reuters")

    def test_a_relay_by_a_real_outlet_is_a_repost_too(self):
        self.assertEqual(sweep.repost_of({"source_type":"行业媒体","title":"快科技：大厂疯抢","summary":"总订单超过600万张"},EVENTS),"reuters")

    def test_a_new_figure_or_no_figures_is_kept(self):
        self.assertIsNone(sweep.repost_of({"source_type":"公众号","title":"订单","summary":"总订单超过800万张"},EVENTS))
        self.assertIsNone(sweep.repost_of({"source_type":"行业媒体","title":"工信部批准采购","summary":"已获批准"},EVENTS))

    def test_rounded_figures_with_every_claim_citing_one_report_is_a_repost(self):
        url=next(e["url"] for e in EVENTS.values() if e.get("url"))
        key=next(k for k,e in EVENTS.items() if e.get("url")==url)
        post={"source_type":"公众号","title":"豪掷4.3亿元","summary":"总金额约4.3亿元，采购5000张",
              "claims":[{"text":"4.3亿","status":"有出处","ref":url},{"text":"5000张","status":"有出处","ref":url}]}
        self.assertEqual(sweep.repost_of(post,EVENTS),key)
        post["claims"][1]={"text":"渠道说法","status":"无出处"}
        self.assertIsNone(sweep.repost_of(post,EVENTS))


class SweepTests(unittest.TestCase):
    def setUp(self):
        self.saved={k:getattr(sweep,k) for k in ("gdelt","google_news","sogou","inbox","fetch","read_article","ask_model")}
        sweep.gdelt=lambda:[{"url":"https://www.ithome.com/0/900/001.htm","title":"RTX PRO 5500 渠道报价","published_at":date(2026,10,26),
                             "snippet":"","body":"","found_via":"GDELT"},
                            {"url":"https://www.ithome.com/0/900/002.htm","title":"RTX PRO 5500 转述路透","published_at":date(2026,10,26),
                             "snippet":"","body":"","found_via":"GDELT"},
                            {"url":"https://blog.example/a","title":"RTX PRO 5500 price leak","published_at":date(2026,10,26),
                             "snippet":"","body":"","found_via":"GDELT"},
                            {"url":"https://www.ithome.com/0/800/000.htm","title":"旧闻","published_at":date(2026,10,1),
                             "snippet":"","body":"","found_via":"GDELT"}]
        sweep.google_news=lambda:[];sweep.inbox=lambda:[]
        sweep.sogou=lambda notes:[{"title":"RTX Pro5500 开放预定","publisher":"某公司","source_type":"公众号","published_at":date(2026,10,27),
                                   "snippet":"","url":"https://weixin.sogou.com/weixin?type=2&query=x","found_via":"搜狗微信"}]
        sweep.fetch=lambda url:(_ for _ in ()).throw(RuntimeError("offline"))
        sweep.read_article=lambda url:(ARTICLE,"",date(2026,10,26))
        sweep.ask_model=lambda batch,events,endpoint,token:([draft(source_id="s1"),draft(source_id="s2",duplicate_of="old")],"test-model")

    def tearDown(self):
        for k,v in self.saved.items():setattr(sweep,k,v)

    def test_sweep_adds_items_corroborates_and_keeps_leads(self):
        old={"id":"old","title":"旧条目","published_at":"2026-10-20","publisher":"雷峰网","source_type":"行业媒体","url":"https://example.com/old",
             "grade":"B","summary":"大厂采购报价约8.5万元","impact":"影响","watch":"跟进"}
        result=sweep.sweep({"items":[old],"leads":[]},{"sources":[]},TODAY,"https://ai.example","t")
        self.assertEqual(len(result["items"]),1)
        self.assertEqual(result["corroborated"],{"old":["https://www.ithome.com/0/900/002.htm"]})
        self.assertEqual(sorted(x["found_via"] for x in result["leads"]),["GDELT","搜狗微信"])
        self.assertEqual(result["candidates"],2)

    def test_model_outage_turns_articles_into_leads(self):
        sweep.ask_model=lambda *a:(_ for _ in ()).throw(RuntimeError("502"))
        result=sweep.sweep({"items":[],"leads":[]},{"sources":[]},TODAY,"https://ai.example","t")
        self.assertEqual(result["items"],[])
        self.assertIn("https://www.ithome.com/0/900/001.htm",[x["url"] for x in result["leads"]])
        self.assertTrue(any("模型调用失败" in n for n in result["notes"]))


class MergeTests(unittest.TestCase):
    def item(self,**kw):
        base={"id":"a","title":"标题","published_at":"2026-10-20","publisher":"雷峰网","source_type":"行业媒体","url":"https://example.com/a",
              "grade":"B","summary":"事实","impact":"影响","watch":"跟进","checked_at":"2026-10-25"}
        base.update(kw);return base

    def test_newer_cloud_copy_wins_and_invalid_items_drop(self):
        merged=sweep.merge_feeds({"items":[self.item()]},{"items":[self.item(summary="云端更新",checked_at="2026-10-27"),self.item(id="bad",url="http://x")]})
        items,_=sweep.finalize(merged["items"],[],TODAY)
        self.assertEqual([i["summary"] for i in items],["云端更新"])

    def test_one_entry_per_event_even_after_the_union_merge(self):
        main=self.item(id="wm",url="https://s/wm",corroboration=["https://s/roll"],checked_at="2026-10-27")
        roll=self.item(id="roll",url="https://s/roll")
        mutual=self.item(id="x",url="https://s/x",corroboration=["https://s/y"]),self.item(id="y",url="https://s/y",corroboration=["https://s/x"])
        retold=self.item(id="qq",url="https://q/1",grade="C",source_type="公众号",
                         claims=[{"text":"采购5000张","status":"有出处","ref":"https://s/wm"},{"text":"4.3亿","status":"有出处","ref":"https://s/wm"}])
        own=dict(retold,id="own",url="https://q/2",claims=[{"text":"渠道说法","status":"无出处"}])
        merged=sweep.merge_feeds({"items":[main,*mutual]},{"items":[roll,retold,own]})
        items,_=sweep.finalize(merged["items"],[],TODAY)
        self.assertEqual(sorted(i["id"] for i in items),["own","wm","x"])

    def test_leads_expire_and_dated_repost_replaces_undated(self):
        lead=lambda title,pub,seen="2026-10-27":{"title":title,"publisher":"号","source_type":"公众号","url":"https://weixin.sogou.com/weixin?q="+title,
                                                 "published_at":pub,"found_via":"搜狗微信","snippet":"","seen_at":seen}
        rows=[lead("RTX PRO 5500单卡售价1.14万美元 图一 ,是英伟达新卡","2026-10-21"),lead("RTX PRO 5500单卡售价1.14万美元,是英伟达新卡",""),
              lead("过期线索","2026-10-01"),lead("没有日期的老线索","","2026-10-01")]
        _,leads=sweep.finalize([],rows,TODAY)
        self.assertEqual([x["published_at"] for x in leads],["2026-10-21"])


if __name__=="__main__":unittest.main()
