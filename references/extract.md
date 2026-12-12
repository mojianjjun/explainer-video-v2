# 从一段原文到一张图 / From a source to a graph

The stage before the storyboard. huobao-drama runs three agents here — a script rewriter, an **extractor that pulls
characters, scenes and props out of a script and de-duplicates them**, and a storyboard breaker. For an explainer
it is one pass by the agent reading this file, producing two small files that `story.py` turns into a storyboard.

读一段原文（一节书、一份讲义、一篇稿），写两个小文件，`story.py` 把它们变成分镜骨架。

## 1. graph.json — 节点、带类型的边、顺序

```json
{
  "title": "一物降一物", "kicker": "黄帝内经 · 素问", "series": "一物降一物",
  "headline": "c_hook", "map": "c_map", "takeaway": "c_close",
  "source": "《素问·阴阳应象大论》", "medical": true,
  "order": ["e_jin_mu", "e_shui_huo", "e_tu_shui"],
  "nodes": [
    { "id": "n_mu", "label": "怒", "aliases": ["愤怒", "怒气", "生气"], "sub": "肝·木" },
    { "id": "n_jin", "label": "悲", "aliases": ["悲伤", "难过"], "sub": "肺·金" }
  ],
  "edges": [ { "id": "e_jin_mu", "from": "n_jin", "to": "n_mu", "type": "restrains", "claim": "c_beishengnu", "note": "金克木" } ]
}
```

**De-duplicate (huobao's extractor does this for characters).** The source will say 怒, 愤怒, 怒气 and 生气 for the
same thing. That is **one node** with one short `label` (what the diagram shows) and every other form in `aliases`
(what the voice may say). The consistency lint accepts any alias; `@` references accept any alias. The same for
edges: two sentences that state the same relation are one edge with one claim.

**Node types** pick the look later: `principle`, `concept`, `cause`, `method`, `symptom`. **Edge types** pick the
line: `part_of`, `prerequisite_of`, `generates`, `flows_to` (solid; flows carry a light), `harms`, `leads_to`,
`applies_to` (solid), `contrasts_with`, `commonly_confused_with`, `restrains` (thin, hollow arrow).

**Three to seven nodes.** More means the subject is two videos.

## 2. claims.json — 每个论点的解说词

```json
{
  "c_hook":       { "title": "生气了，看部悲剧就好了", "say": ["生气的时候越想越气，对吧", "两千年前就有个反常识的解法"] },
  "c_map":        { "title": "五种情绪，各归一个脏", "say": ["肝主怒，心主喜，脾主思", "肺主悲，肾主恐"] },
  "c_beishengnu": { "term": "悲胜怒", "title": "生气了：想点伤心事",
                    "say": ["@悲 能克制 @怒", "所以生气的时候，想一件难过的事"],
                    "action": "今天就能做：生气时看部悲剧" },
  "c_close":      { "lead": "过则伤，胜则平", "title": "五种情绪，一物降一物", "say": ["怒喜思悲恐，互相制约", "过则伤，用对了就能平"] }
}
```

- `headline`, `map`, `takeaway` name the hook, the "where things sit" scene and the close. Each edge carries a
  `claim`; its `say` is that close-up's narration. `term` is the big word in the panel, `action` the line a viewer
  can do today.
- **Write `@name` for anything on the diagram** — `@悲 能克制 @怒`. `build.py` strips the `@`, makes the word a
  keyword, and lights the node on that beat. Any alias works.
- **Attribute.** A quotation carries its chapter in `source`; a speaker's claim goes under the speaker's name.
  Health content sets `medical` so the close carries the disclaimer.
- Under 20 characters a sentence; numbers written out; one idea a sentence.

## 3. Then

```bash
python3 scripts/story.py graph.json claims.json -o story.json     # hook → map → one close-up per edge in `order` → close; lints itself
```

Add what the skeleton cannot know by hand: a quote-card (`shots.md` 2) after the hook when there is a line worth
seeing, a table when the content is items × attributes, a second sentence for a close-up that needs one. Then
`make.sh story.json out`.

Example: `assets/examples/xiangsheng-graph.json` + `xiangsheng-claims.json` reproduce the structure of
`yiwu-jiang-yiwu.json`.
