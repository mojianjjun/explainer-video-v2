# 镜头库 / Shot library

Twelve named recipes. Each is a storyboard snippet the engine already renders; copy it, change the words. The
number is the order a 60-second explainer usually walks through. (video-shotcraft's shot cards, for diagrams.)

每条讲解片大多沿这个顺序走：钩子 → 认位置 → 两三个推近 → 出处。下面每个片段都能直接贴进 `scenes`。

---

## 1 · hook-card 钩子卡

First scene. The title is the hook; the figure sits ghosted; one term slides in on sentence two so the first sentence is not a still run.

```json
{ "kicker": "", "title": "生气了，看部悲剧就好了", "ghost": true,
  "say": ["生气的时候越想越气，对吧", "两千年前就有个反常识的解法"],
  "panel": [ { "t": "term", "text": "一物降一物", "b": 1 } ] }
```

## 2 · quote-card 经文卡

A quotation that must be seen, not just heard. Vertical calligraphy with a seal; the second column arrives on sentence two.

```json
{ "kind": "custom", "kicker": "《黄帝内经》原文", "title": "怒伤肝，悲胜怒",
  "say": ["《素问》说：怒伤肝，悲胜怒", "怒会伤肝，但悲能克制怒"],
  "html": "<style>.jw{display:flex;flex-direction:row-reverse;justify-content:center;align-items:center;gap:40px;height:100%;position:relative}.jw p{writing-mode:vertical-rl;margin:0;font:700 84px/1.2 var(--serif);letter-spacing:.14em;color:var(--ink)}.jw .seal{position:absolute;right:28px;bottom:36px;writing-mode:vertical-rl;font:700 20px/1 var(--serif);letter-spacing:.25em;color:var(--accent);border:2px solid var(--accent);border-radius:4px;padding:10px 7px;background:var(--paper)}</style><div class=\"jw\"><p class=\"pb p1\">怒伤肝</p><p class=\"pb p2\">悲胜怒</p><span class=\"seal pb p1\">素问</span></div>",
  "panel": [ { "t": "lead", "text": "怒伤肝" }, { "t": "rel", "text": "悲胜怒", "b": 2 } ] }
```

## 3 · map-build 认位置

The whole diagram once, before any close-up: every node arrives in turn, so the viewer knows where things sit.

```json
{ "kind": "diagram", "kicker": "先认位置", "title": "五种情绪，各归一个脏",
  "say": ["肝主怒，心主喜，脾主思", "肺主悲，肾主恐"],
  "d": { "base": "dim", "skeleton": true, "stagger": 0.2,
         "highlight": [ { "nodes": ["mu", "huo", "tu"], "b": 1 }, { "nodes": ["jin", "shui"], "b": 2 } ] } }
```

## 4 · push-in-pair 推近一对

"A acts on B". The camera pushes in on the two, the edge draws from A to B, B fills on the next sentence. Use it for every relationship sentence instead of holding the wide shot.

```json
{ "kind": "diagram", "kicker": "一物降一物 · 其一", "title": "生气了：想点伤心事",
  "say": ["所以生气的时候，想一件难过的事", "悲一起来，怒就泄了"],
  "d": { "base": "dim", "focus": ["jin", "mu"],
         "highlight": [ { "nodes": ["jin"], "edges": ["k_jin_mu"], "b": 1 } ], "fill": [ { "nodes": ["mu"], "b": 2 } ] },
  "panel": [ { "t": "term", "text": "悲胜怒" }, { "t": "rel", "text": "悲（肺·金）→ 怒（肝·木）\n金克木" }, { "t": "note", "text": "今天就能做：生气时看部悲剧", "b": 2 } ] }
```

## 5 · chain 链式

Three pairs, one after another, each its own push-in. Vary the kicker (其一 / 其二 / 其三) and the panel's `note` carries the action.

Scenes 4 × 3 with different `focus` sets. See `assets/examples/yiwu-jiang-yiwu.json` scenes 4–6.

## 6 · table-row-reveal 表格逐行

"Items × attributes": one row per sentence, the stressed cells marked `em`.

```json
{ "kind": "table", "title": "五种情绪，各伤一个脏", "row": 2,
  "say": ["思伤脾", "想太多，吃不下饭"],
  "em": [ { "cell": [[2, 1], [2, 2]], "b": 2 } ],
  "panel": [ { "t": "note", "text": "今天就能做：思虑多的时候动一动", "b": 2 } ] }
```

`table` lives at the top level: `"table": {"head": ["情志", "伤", "表现"], "rows": [["怒", "肝", "头晕"], …]}`.

## 7 · number-meter 数字滚动

A quantity that grows or falls. `meter` draws a bar and the sentence sets the level.

```json
{ "title": "一天要睡多久", "ghost": true,
  "say": ["成年人七到八小时", "少于六小时，第二天就补不回来"],
  "panel": [ { "t": "meter", "text": "睡眠时长", "level": 0.75, "b": 1 }, { "t": "meter", "text": "睡眠时长", "level": 0.3, "b": 2 } ] }
```

## 8 · timeline 时间线

Nodes in a row, edges `flow: true` so a light runs along them; `skeleton` so the whole span is visible from the start.

```json
{ "kind": "diagram", "title": "子午流注：一天十二个时辰",
  "say": ["子时胆经当令", "丑时肝经", "寅时肺经"],
  "d": { "base": "dim", "skeleton": true,
         "highlight": [ { "nodes": ["zi"], "b": 1 }, { "nodes": ["chou"], "edges": ["e_zi_chou"], "b": 2 }, { "nodes": ["yin"], "edges": ["e_chou_yin"], "b": 3 } ] } }
```

## 9 · compare-two 对照

Two things that are confused with each other: a `thin` (hollow) edge between them, the camera close.

```json
{ "kind": "diagram", "title": "悲和忧，不是一回事",
  "say": ["悲是短暂的大哭", "忧是绵长的担心", "都归肺，但轻重不同"],
  "d": { "base": "dim", "focus": ["bei", "you"],
         "highlight": [ { "nodes": ["bei"], "b": 1 }, { "nodes": ["you"], "b": 2 }, { "edges": ["e_you_bei"], "b": 3 } ] },
  "panel": [ { "t": "chips", "text": "归经", "items": ["肺", "肺"], "b": 3 } ] }
```

## 10 · cycle 循环

A ring of edges with `flow: true`; light it node by node and let the dots carry the eye around.

```json
{ "kind": "diagram", "title": "五行相生，转一圈",
  "say": ["木生火，火生土", "土生金，金生水", "水又生木"],
  "d": { "base": "dim", "skeleton": true, "stagger": 0.3,
         "highlight": [ { "nodes": ["mu", "huo", "tu"], "edges": ["e_mu_huo", "e_huo_tu"], "b": 1 },
                        { "nodes": ["jin", "shui"], "edges": ["e_tu_jin", "e_jin_shui"], "b": 2 },
                        { "edges": ["e_shui_mu"], "b": 3 } ] } }
```

## 11 · cause-chain 因果链

One thing leads to the next; the arrow draws as the sentence says it; the last node fills.

```json
{ "kind": "diagram", "title": "久坐是怎么伤到脾的",
  "say": ["久坐，气机不畅", "气滞，运化变慢", "运化慢，人就困"],
  "d": { "base": "dim", "focus": ["zuo", "zhi", "pi"],
         "highlight": [ { "nodes": ["zuo"], "edges": ["e1"], "b": 1 }, { "nodes": ["zhi"], "edges": ["e2"], "b": 2 } ],
         "fill": [ { "nodes": ["pi"], "b": 3 } ] } }
```

## 12 · close-source 出处收尾

The line to remember, then the source (and the medical disclaimer when the content is health). Hold 1.2 s, not longer.

```json
{ "title": "五种情绪，一物降一物", "ghost": true, "hold": 1.2,
  "say": ["怒喜思悲恐，互相制约", "过则伤，用对了就能平"],
  "panel": [ { "t": "lead", "text": "过则伤，胜则平", "b": 1 }, { "t": "note", "text": "《素问·阴阳应象大论》\n中医理论讲解，不构成医疗建议", "b": 2 } ] }
```

---

## 不要做的（来自 motionmaxxing 的 25 条垃圾片特征，取讲解片会犯的）

- 每一幕都顶着一个角标（kicker）。章节名只在章节变化时出现。
- 五幕以上全是同一个全景，没有一次推近、没有一张表格或卡片。`lint` 会报。
- 每一幕换一个底色。底是纸，光在走，不要用色块切场。
- 用淡入淡出切换。切在动上：旧幕移出、新幕落定。
- 一句话没有画面事件。`lint` 报，`look.py` 量。

## 结构配方：按集号轮换，别让整季一个样

连刷三集就会发现，最毁观感的不是某一幕画得差，而是每一集都是同一套幕序、同一种开场。写分镜前先看集号，按 `集号 % 3` 选配方；`ev story` 生成脚手架时不写 `--template` 也会按 `--episode` 的集号自动轮换。

| 配方 | 幕序 | 适合什么样的内容 |
|---|---|---|
| 0 先认位置 | 钩子 → 全图认位置 → 逐条关系 → 对照 → 收束 | 一张图上关系多、彼此位置要紧（五行生克、脏腑分工） |
| 1 先给一条关系 | 钩子 → 最反直觉的那条关系 → 再认全图 → 其余关系 → 收束 | 有一个"原来如此"的点子值得先抛出来 |
| 2 讲完再回顾 | 钩子 → 逐条关系 → 最后回到全图收束 | 关系可以并列讲、不需要先建立方位 |

代理自己写分镜时还有两种常用变体：

- **误区对照开场**：钩子先点常见误区（"是不是只顾补血"）→ 一张对照表（误区 / 经文怎么说）→ 图解原因 → 今天能做什么 → 收束。
- **问答推进**：每一幕的标题都是一个问句，下一幕回答上一幕，最后一幕把问题收回开头。

钩子句式也要轮换，别每集都是"A，其实 B"：对比式（古人百岁硬朗，如今五十就显衰）、误区式（心慌胸闷，你是不是总只查心脏）、悬念式（万物道理千千万，落点只有两个字）、数字式（长寿的秘诀，就在这四个字）。同一篇里相邻两集不要用同一种。
