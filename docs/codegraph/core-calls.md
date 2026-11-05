# CodeGraph 核心调用关系

生成日期：2026-10-04。下图从本地 CodeGraph 索引的 calls 边筛选生成，共 46 个核心函数/方法、61 条调用边。它表示代码调用关系，不表示阶段执行顺序；静态推断应结合源码复核。完整节点/边见本机 outputs/verification/2026-10-04/codegraph/project-graph.json；使用说明见 [README](README.md)。

```mermaid
flowchart TB
  n0["run_cmd<br/>cli.py:855"]
  n1["run_pipeline<br/>jobs/runner.py:121"]
  n2["_run_stage<br/>jobs/runner.py:220"]
  n3["_dispatch<br/>jobs/runner.py:336"]
  n4["_compose_default_edition<br/>jobs/runner.py:495"]
  n5["_collect_inline<br/>jobs/runner.py:540"]
  n6["classify_stories<br/>pipeline/classify.py:20"]
  n7["cluster_stories<br/>pipeline/clusterer.py:26"]
  n8["compose_edition<br/>pipeline/compose.py:39"]
  n9["load_edition_spec<br/>pipeline/compose.py:197"]
  n10["render_edition_artifact<br/>pipeline/compose.py:205"]
  n11["_build_modules_from_rank<br/>pipeline/compose.py:272"]
  n12["build_editorial_contexts<br/>pipeline/context.py:20"]
  n13["dedupe_club<br/>pipeline/deduper.py:17"]
  n14["edit_stories<br/>pipeline/editor.py:34"]
  n15["build_facts<br/>pipeline/facts.py:41"]
  n16["normalize_club<br/>pipeline/normalizer.py:16"]
  n17["analyze_provenance<br/>pipeline/provenance.py:20"]
  n18["rank_stories<br/>pipeline/rank.py:32"]
  n19["build_daily_report<br/>pipeline/report.py:66"]
  n20["score_stories<br/>pipeline/scorer.py:28"]
  n21["resolve_input_snapshot<br/>pipeline/snapshot.py:150"]
  n22["render_cards<br/>render/cards.py:33"]
  n23["execute_operation<br/>web/services.py:822"]
  n24["_execute<br/>web/services.py:880"]
  n25["_execute_in_session<br/>web/services.py:957"]
  n26["load_template_assets<br/>wechat/assets.py:30"]
  n27["embed_preview_assets<br/>wechat/assets.py:50"]
  n28["upload_template_assets<br/>wechat/assets.py:60"]
  n29["build_card_metadata<br/>wechat/card.py:11"]
  n30["add_draft<br/>wechat/client.py:161"]
  n31["delete_draft<br/>wechat/client.py:199"]
  n32["submit_freepublish<br/>wechat/client.py:208"]
  n33["get_freepublish<br/>wechat/client.py:222"]
  n34["build_draft_article<br/>wechat/publisher.py:31"]
  n35["push_edition_draft<br/>wechat/publisher.py:106"]
  n36["delete_edition_draft<br/>wechat/publisher.py:328"]
  n37["publish_edition_draft<br/>wechat/publisher.py:374"]
  n38["_resolve_cover_media_id<br/>wechat/publisher.py:581"]
  n39["_upload_inline_images<br/>wechat/publisher.py:594"]
  n40["_enrich_story<br/>wechat/publisher.py:636"]
  n41["render_wechat_draft_html<br/>wechat/renderer.py:15"]
  n42["render_body_html<br/>wechat/renderer.py:39"]
  n43["_render_articles<br/>wechat/renderer.py:75"]
  n44["_extract_divider_block<br/>wechat/renderer.py:107"]
  n45["sanitize_wechat_html<br/>wechat/sanitize.py:32"]
  n8 --> n11
  n8 --> n21
  n43 --> n44
  n34 --> n41
  n34 --> n42
  n34 --> n29
  n3 --> n17
  n3 --> n16
  n3 --> n18
  n3 --> n7
  n3 --> n5
  n3 --> n20
  n3 --> n15
  n3 --> n6
  n3 --> n4
  n3 --> n14
  n3 --> n13
  n3 --> n35
  n3 --> n12
  n3 --> n22
  n3 --> n22
  n3 --> n19
  n37 --> n32
  n37 --> n33
  n1 --> n2
  n0 --> n1
  n41 --> n43
  n36 --> n31
  n4 --> n8
  n4 --> n10
  n35 --> n38
  n35 --> n9
  n35 --> n40
  n35 --> n34
  n35 --> n45
  n35 --> n26
  n35 --> n39
  n35 --> n28
  n35 --> n27
  n35 --> n27
  n35 --> n30
  n2 --> n3
  n23 --> n24
  n24 --> n1
  n24 --> n25
  n25 --> n17
  n25 --> n16
  n25 --> n8
  n25 --> n7
  n25 --> n37
  n25 --> n20
  n25 --> n15
  n25 --> n6
  n25 --> n36
  n25 --> n14
  n25 --> n13
  n25 --> n35
  n25 --> n35
  n25 --> n12
  n25 --> n10
  n25 --> n19
```
