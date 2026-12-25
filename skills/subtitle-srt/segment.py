#!/usr/bin/env python3
"""Re-segment Tencent ASR word-level output into short, rhythm-driven 口播
subtitle lines. The public workflow and review criteria are in SKILL.md.

Pipeline (per call to ``re_segment``):
  1. flatten sentences into a single word stream
  2. apply unconditional corrections (Anthropic, agent→Agent, …)
  3. compress stutter (我我我 → 我; timestamps shift to last occurrence)
  4. drop standalone fillers (嗯/呃/呐/哎)
  5. glue boundary suffixes to the previous word (们, 起来, 下来, …)
  6. merge forced phrases (这句话, 员工们, AI Native, 工作流, …) into
     pseudo-tokens so the splitter can't break inside them
  7. apply sensitive-word substitutions (投资→tz)
  8. greedy scored split into chunks ≤ MAX_LEN, target ≈ TARGET_LEN,
     allowing rule-1-to-4 exceptions up to MAX_LEN_EXCEPTION
  9. rebalance single-char tails (参 + 考 → 参考)
 10. apply contextual corrections (报文 → 爆文 when content-traffic
     keywords are nearby)
 11. apply number normalization (56.2 → 56点2, 3~5 → 3到5, 二六考研 → 26考研)
 12. strip internal punctuation (?! kept; SRT timecode commas untouched)
 13. enforce min duration (400ms) and gap-aware closing (≤2-second gaps
     vacuumed; larger gaps preserved)

The list of chunks is returned along with a QA report describing
anything that violates the workflow's "最终校验" checklist.

Can be invoked standalone on a cached JSON dump from transcribe.py:
    python segment.py path/to/cache.json -o out.srt
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import unicodedata
from pathlib import Path

# ---------------------------------------------------------------------------
# Tunables for short spoken-video captions
# ---------------------------------------------------------------------------

TARGET_LEN_DEFAULT = 7       # ideal visible characters per line
MAX_LEN_DEFAULT = 10         # soft ceiling; structural rules can push to 12
MAX_LEN_EXCEPTION = 12       # absolute hard ceiling (rules 1–4 exception)
MIN_LEN_DEFAULT = 2

MIN_DURATION_MS = 400
MAX_DURATION_MS = 6000
MAX_CPS = 12.0
GAP_VACUUM_MS = 2000         # close pauses up to two seconds

# Words/phrases that prefer to *start* a new subtitle line.
PREFER_BREAK_BEFORE = {
    "然后", "但是", "所以", "于是", "因为", "不过", "可是", "而且",
    "还是", "那么", "如果", "虽然", "其实", "另外", "这样",
    "比如", "假如", "倘若", "总之", "而是", "或者", "也就是说",
    "后来", "当时", "现在", "目前", "之前", "之后", "最后", "首先",
    "其次", "同时", "接着", "比如说", "包括", "尤其",
    "针对", "对于", "关于", "至于", "甚至", "反正",
    "我", "你", "他", "她", "它", "我们", "你们", "他们", "咱们",
    "还有",
}

# Phrases that prefer to *end* a line (break right after them).
PREFER_BREAK_AFTER = {
    "于我而言", "对我来说", "总的来说", "总而言之", "说白了",
    "我觉得", "我认为", "我发现", "我想",
    "比如说", "比方说",
    "譬如说", "譬如",  # Introductory examples can form a subtitle on their own.
}

# When the PREVIOUS word is one of these, never break immediately after —
# the natural continuation is the verb/noun phrase being introduced.
LEFT_ATTACHERS = {
    "例如", "像",  # Keep these attached to the introduced example.
    "让", "叫", "要求", "希望", "建议",
    "结合", "基于", "根据", "参考", "依托", "借助", "利用",
    "但是", "但", "可是", "然而", "结果",
    "毕竟", "那么有了", "有了",
    "可以", "能够", "具备", "支持",
    "单一", "某个", "本地", "全球", "不同", "多个", "所有", "核心", "关键",
    "如果", "假设", "当", "一旦",
    "用", "做", "接", "调", "跑", "写", "生成", "训练", "部署", "搞",
    "拍", "发", "看", "听",
    "向", "给", "为", "对", "全", "把",
    # 目的从句引导（用来拍 / 用以做 / 用作 X）
    "用来", "用以", "用作", "用做",
    # 主语+就 的半截谓语：应该和后面的动词成组（你就放弃了 / 我就爆了）
    "你就", "我就", "他就", "她就", "它就",
    "我们就", "你们就", "他们就", "咱们就",
    "差了", "高了", "低了", "快了", "慢了", "多了", "少了",
    # 时间副词 + 动作链（每天日更 / 每年增长）
    "每天", "每周", "每月", "每年", "经常", "总是", "一直",
    # 趋向副词链（都来拍 / 也在用）
    "都来", "都去", "都在", "也来", "也去", "也在",
    # 程度副词 + 形容词/动词（最宝贵 / 更好 / 非常多）
    "最", "更", "非常", "特别", "极其", "比较", "相对",
    # 高频及物动词，宾语跨条会让上一条悬空
    "加深", "提升", "加强", "减弱", "改善", "优化", "扩大", "缩小",
    "增加", "降低", "创造", "打造", "建立", "形成", "保持", "维持",
    # Keep prepositional verbs with the object that follows.
    # 「费用帮 / 他干」改成「费用 / 帮他干」
    "帮", "替", "陪", "请", "教",

    "一些", "一个", "一点", "这些", "那些", "几个", "每个",
    # Keep a quantifier and the noun it modifies together.
    "一件", "一笔", "一种", "一条", "一次", "一位", "一本", "一句", "一张",
    "一份", "一套", "一家", "一只", "一支", "一段", "一场", "一批",
    # Attach indications like 其中 and 另一个 to the following noun.
    "其中", "另一个", "另一种", "另一类", "其中一个", "其中一种",
    "这个", "那个", "这笔", "那笔", "这种", "那种", "这件", "那件",
    "这位", "那位", "这条", "那条", "这次", "那次",
    # Keep adverbs with the phrase they modify.
    "基本上", "几乎", "已经",
    # 否定词跟着后面的动词走（就不 / 能取出来 → 就不能取出来的）
    "不", "没", "别", "就不", "都不", "也不", "还不",
    # Keep an interrogative subject with its predicate when it starts a new sentence.
    "谁",
}

# Start a new subtitle for the amount in the 有 / 变成 construction.
# 只管 有/变成 + 金额；涨跌比较（现在跌到3000块钱）照旧成组。转写常把金额前的停顿算进数字本身，所以按句式认。
AMOUNT_LEAD_VERBS = {"有", "变成", "成为", "变为", "就有", "会有", "变成了"}
MONEY_UNITS = ("美金", "美元", "港币", "欧元", "日元", "英镑", "块钱", "块", "元", "万", "亿")

QUANTIFIERS = {"一个", "一件", "一笔", "一种", "一条", "一次", "一位", "一本", "一句", "一张",
               "一份", "一套", "一家", "一只", "一支", "一段", "一场", "一批", "一些", "一点"}

# Keep a time expression attached to 之前 / 以后.
TIME_POSTFIXES = {"之前", "之后", "以前", "以后", "以来", "为止"}

# When the NEXT word is one of these, never break right before it — it's
# a tight continuation of the previous beat.
RIGHT_ATTACHERS = {
    # 语气词、动态助词跟着上一行走，不能开头（工具曾断出「孩子 / 呢这个国家呢」）
    "呢", "啊", "吧", "嘛", "呀", "哦", "哈", "了",
    "竟然", "居然", "没有", "并没有", "反而",
    "也在", "正在", "开始", "继续",
    "也是",
    # 疑问词：方式是 / 什么 must stay together
    "什么", "谁", "怎么", "怎样", "如何", "为什么",
    "哪", "哪个", "哪些", "哪里", "哪儿",
}

# 语气词、动态助词什么时候都不能开头
PARTICLES_NEVER_LEAD = {"呢", "啊", "吧", "嘛", "呀", "哦", "哈", "了"}

# Topic markers — when the next word is one of these (or starts with one),
# strongly encourage breaking before it. These mark the start of a new
# enumeration item in 口播 and deserve their own subtitle line.
TOPIC_MARKERS = {
    "第一", "第二", "第三", "第四", "第五",
    "第六", "第七", "第八", "第九", "第十",
}

# Suffixes that must glue to the previous token (even if ASR split them off).
SUFFIX_GLUE_TO_PREV = {
    "们", "化",  # Keep morphological suffixes attached.
    "起来", "下来", "出来", "进去", "下去", "过来", "过去", "回来",
}

# Numeric classifiers / unit tokens. If they come right after a number,
# breaking between them is forbidden.
NUMERIC_CLASSIFIERS = {
    "个", "百分点", "百分号", "%", "倍", "次", "天", "年", "月", "号",
    "块", "块钱", "元", "万", "亿", "美金", "美元", "港币", "欧元", "日元", "英镑", "毫秒", "秒", "分钟", "小时",
    "斤", "公斤", "米", "厘米", "公里", "毫米", "升", "毫升", "件",
    "条", "份", "套", "种", "类", "位", "名", "家", "口", "辆",
    "道", "题", "句", "篇", "本", "章", "节", "页", "颗", "粒",
    "多", "余", "出头", "左右",
    # 阈值后缀（金额范围）
    "以上", "以下", "以内", "起", "封顶",
}

# Two-character "common Chinese words" that get rescued during the
# single-char-tail post-pass (参+考 → 参考) and used as look-ahead in the
# scoring function so the splitter never breaks them in the first place.
COMMON_2CHAR_WORDS = {
    "参考", "基础", "元素", "结构", "模板", "程度", "质量", "效率",
    "能力", "利润", "变化", "员工", "老板", "公司", "产品", "用户",
    "经验", "认知", "技术", "服务", "客户", "市场", "需求", "数据",
    "模型", "算法", "系统", "平台", "应用", "项目", "团队", "渠道",
    "内容", "信息", "知识", "逻辑", "方法", "工具", "流程", "组件",
    "模块", "功能", "性能", "价值", "成本", "时间", "速度", "情况",
    "状态", "环境", "行业", "领域", "趋势", "方向", "目标", "策略",
    "事情", "时候", "地方", "方式", "道理", "理由", "朋友", "敌人",
    "心理", "输出", "营养", "收入", "风险", "机会", "风口", "意义",
    "观点", "结果", "原因", "故事", "感觉", "经历", "想法", "情绪",
    "压力", "动力", "决心", "信心", "勇气", "智慧", "技能",
    "人生", "孩子", "父母", "家庭", "大学", "高考", "能力", "分数", "企业",
    # Rescue a common word when ASR put its characters into separate tokens.
    "日常", "工作", "业务", "组织", "问题", "判断", "边界", "落地", "协同", "确认", "开会",
    "专家", "理解", "管理", "运营", "营销", "生意", "商业", "创业", "高管", "合伙",
}

# Forced phrases that must never be split. Order doesn't matter — they're
# sorted longest-first at match time.
FORCED_PHRASES = {
    # 儿化音
    "事儿", "点儿", "会儿", "玩儿", "块儿", "一会儿",
    # 群体后缀（典型）
    "兄弟姐妹们", "老板们", "员工们", "同学们", "用户们",
    "孩子们", "朋友们", "粉丝们", "观众们", "听众们",
    # 指代词组
    "这句话", "那句话", "这件事", "那件事", "这个事儿", "这个问题",
    "那个问题", "这个阶段", "这个道理", "这种生意", "这类内容",
    "这些东西", "这种方式", "这个方向", "这件事情",
    # 口播引导短语
    "打个比方", "举个例子", "说白了", "换句话说",
    "也就是说", "换言之", "简单来说", "直白点说",
    # 固定短语 / 业务术语（中文）
    "基础元素", "核心能力", "底层逻辑", "产品形态", "用户需求",
    "长期主义", "护城河", "知识库", "工作流", "充电桩",
    "新能源车", "物流追踪设备", "车联网设备", "电信运营商",
    "本地网络服务", "全球电信运营商网络",
    "特殊需求", "电子设备",
    # 业务固定短语
    "复试口语", "复试口语直播回放", "复试口语问题", "复试口语备考",
    # 内容发布频率
    "日更", "周更", "月更", "日更100条", "日更1条", "日更3条", "日更5条",
    # 创业 / 商业模式术语
    "一人公司",
    # 动补完整形式（少量代表性的，多数靠 SUFFIX_GLUE_TO_PREV 处理）
    "看起来", "干起来", "做起来", "跑起来", "搭起来", "建起来", "用起来",
    "走下去", "活下去", "说下去", "聊下去",
    # 技术词
    "AI Native", "Anthropic", "MD文档", "knowhow",
    # 品牌、人名
}

# Punctuation to strip from final subtitle text — per the workflow doc,
# subtitle bodies carry no punctuation at all (intonation is conveyed by
# the speech itself; symbols are visual noise in short-vertical video).
STRIP_PUNCT_RE = re.compile(r"[，。、；：,\.;:?!？！“”‘’「」『』《》（）()…—·～~\"]")
PUNCT_RESIDUE_RE = re.compile(r"[，。、；：,\.;:?!？！]")

# Fillers that get dropped when they appear as standalone tokens. 诶 is
# the same vocative-interjection role as 哎 — both are silent-padding
# beats in 口播 and should be removed.
STANDALONE_FILLERS = {"嗯", "呃", "呐", "哎", "诶", "嗯啊"}

# Standalone punctuation tokens emitted by Tencent ASR as their own
# "words" (with the same timestamps as the preceding content word). Left
# in the stream they hijack chunk start_ms when a split lands between the
# content word and its trailing punctuation. We filter them early —
# including ？！ since the workflow now strips all symbols from subtitle
# bodies anyway.
PUNCT_TOKEN_RE = re.compile(r"^[，。、；：,\.;:?!？！\s]+$")

# High-risk regex patterns to spot-check in the QA report.
QA_HIGH_RISK = [
    ("儿", re.compile(r"儿")),
    ("我的.*我的", re.compile(r"我的.{1,4}我的")),
    ("基础/元素 separated", re.compile(r"基础$|^元素")),
    ("报文 leftover", re.compile(r"报文")),
    ("anthropic variant", re.compile(r"(?i)anth?r[ao]p?ic|anrly|rapic")),
    ("AI native lowercase", re.compile(r"AI ?native|AInative")),
    ("SOP/SQ variant", re.compile(r"\bSQ\b")),
    ("knowhow variant", re.compile(r"no号|Knowhow|KnowHow")),
    ("二六考研", re.compile(r"二六考研|二六届")),
    ("大道质检/大刀质检", re.compile(r"大道质检|大刀质检|大道质监")),
    ("老软", re.compile(r"老软")),
    # 规范「最终校验」里的高风险词（2026-10-02 补）
    ("其查/市董会", re.compile(r"其查|市董会|四本会")),
    ("所以在职场的人", re.compile(r"所以在职场的人")),
    ("新的层面/新的烦恼", re.compile(r"新的层面|新的烦恼")),
    ("以及都在变", re.compile(r"以及都在变")),
    ("丽丽姐/丽姐", re.compile(r"丽丽姐|丽姐")),
    ("放马行/吭哧吭哧的", re.compile(r"放马行|吭哧吭哧的实现")),
    ("22016年", re.compile(r"22016年")),
    ("Lilly访谈错字", re.compile(r"财政了|大师的驱动|庶民|社会任|一城一迟|欧塔|CEO真正要考|没有前提|AAI")),
    ("通讯连接", re.compile(r"通讯连接|通讯问题|通讯解决方案")),
    ("数米/万B coding", re.compile(r"数米|万B ?coding|一六个月")),
]

# 跨行的高风险断法（上一行 / 下一行），按「上一行 + " / " + 下一行」查
QA_HIGH_RISK_PAIRS = [
    ("甚至可能 / 这种伤害", re.compile(r"甚至可能 / 这种伤害")),
    ("第一 / 时间", re.compile(r"第一 / 时间")),
    ("比如说我 / 年份", re.compile(r"比如说我 / \d")),
    ("藏在2000年前 / 司马迁", re.compile(r"年前 / 司马迁")),
    ("好的经验 / 好的想法", re.compile(r"好的经验 / 好的想法")),
    ("才有机会 / 赚到", re.compile(r"才有机会 / ")),
    ("有一定 / 的钱", re.compile(r"有一定 / 的")),
    ("低估值 / 的投资方式", re.compile(r"低估值 / 的")),
    ("能 / 够、寻找 / 到、小天 / 才", re.compile(r"能 / 够|寻找 / 到|小天 / 才|智能 / 体|专注 / 度")),
    ("AI创业 / 潮", re.compile(r"AI创业 / 潮")),
    ("复试口语拆开", re.compile(r"复试 / 口语")),
]
LINE_HEAD_BAD = re.compile(r"^(的|们|里面|里边|当中|之中|上面|下面|之前|之后|以后|呢|啊|吧|了)")


# ---------------------------------------------------------------------------
# Config loading
# ---------------------------------------------------------------------------

def load_substitutions(path: Path | None = None) -> list[tuple[str, str]]:
    """Sensitive-word substitutions (投资→tz). Sorted longest-first."""
    if path is None:
        path = Path(__file__).parent / "config" / "substitutions.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    pairs = [tuple(p) for p in data.get("substitutions", [])]
    pairs.sort(key=lambda p: -len(p[0]))
    return pairs


def load_corrections(path: Path | None = None) -> dict:
    """ASR error corrections (technical/brand vocabulary + contextual rules
    + number normalization). Returns a dict ready for application."""
    if path is None:
        path = Path(__file__).parent / "config" / "corrections.json"
    if not path.exists():
        return {"unconditional": [], "contextual": [], "number_normalization": {"rules": []}}
    data = json.loads(path.read_text(encoding="utf-8"))
    unconditional = [tuple(p) for p in data.get("unconditional", [])]
    unconditional.sort(key=lambda p: -len(p[0]))
    return {
        "unconditional": unconditional,
        "contextual": data.get("contextual", []),
        "number_normalization": data.get("number_normalization", {"rules": []}),
    }


def apply_substitutions(text: str, pairs: list[tuple[str, str]]) -> str:
    for src, dst in pairs:
        text = text.replace(src, dst)
    return text


# ---------------------------------------------------------------------------
# Width
# ---------------------------------------------------------------------------

def visible_len(text: str) -> int:
    """Per workflow doc: 中文字 / 阿拉伯数字 / % / 可见符号 each count 1.
    英文不按字母一个个算：两个字母算一个字宽（整词不拆），空格不算。
    整词直接算 1 会低估较长的英文词。"""
    letters = sum(1 for ch in text if ch.isascii() and ch.isalpha())
    n = (letters + 1) // 2
    for ch in text:
        if ch == " " or (ch.isascii() and ch.isalpha()):
            continue
        cat = unicodedata.category(ch)
        if cat.startswith("M") or ch in {"​", "﻿"}:
            continue
        n += 1
    return n


# ---------------------------------------------------------------------------
# Word-stream transforms
# ---------------------------------------------------------------------------

def flatten_sentences(sentences: list[dict]) -> list[dict]:
    """Flatten Tencent sentence list into a single word stream. Each word
    keeps absolute start_ms / end_ms (already computed by the caller).

    The last content word of every ASR sentence is tagged with
    ``is_sentence_end: True`` so the splitter can give a bonus for landing
    chunk breaks at the original commas/periods even when the audio gap
    is zero (Tencent's sentence segmentation captures comma-equivalent
    boundaries that pure pause detection misses)."""
    words: list[dict] = []
    prev_listed = False
    for sent in sentences:
        ws = sent.get("words") or []
        if ws:
            sentence_start_len = len(words)
            for w in ws:
                words.append({
                    "word": w["word"],
                    "start_ms": int(w["start_ms"]),
                    "end_ms": int(w["end_ms"]),
                })
            # Mark the last word as a sentence-end marker. (Punctuation
            # tokens will be filtered out later; the marker survives on
            # the preceding content token after that filter pass.)
            if len(words) > sentence_start_len:
                words[-1]["is_sentence_end"] = True
                # 罗列（剪映草稿.py 从标注版的顿号标的）：顿号前那个词是一项；最后一个顿号后面那句短的（≤4 字）是最后一项
                short = sum(visible_len(w["word"]) for w in words[sentence_start_len:]) <= 4
                if sent.get("list_end") or (prev_listed and short):
                    for w in (words[sentence_start_len:] if prev_listed and short else words[-1:]):
                        w["is_list_item"] = True
                    words[-1]["is_list_end"] = True
                prev_listed = bool(sent.get("list_end"))
        else:
            # No word-level data — fall back to one pseudo-word per sentence.
            words.append({
                "word": sent.get("text", ""),
                "start_ms": int(sent["start_ms"]),
                "end_ms": int(sent["end_ms"]),
                "is_sentence_end": True,
            })
    return words


def apply_corrections_to_words(words: list[dict],
                                pairs: list[tuple[str, str]]) -> list[dict]:
    """Apply per-token string substitutions (case-sensitive). Returns a new
    list so callers can keep the originals if they want."""
    out = []
    for w in words:
        new = dict(w)
        new["word"] = apply_substitutions(new["word"], pairs)
        out.append(new)
    return out


def _carry_sentence_end(dropped: dict, out: list[dict]) -> None:
    """When a word is filtered out, move its is_sentence_end flag onto the
    last emitted word so the boundary survives."""
    if dropped.get("is_sentence_end") and out:
        out[-1]["is_sentence_end"] = True


def compress_stutter(words: list[dict]) -> list[dict]:
    """口吃重复（我我我 / 那个那个 / 然后然后）压缩成一次，时间戳取最后
    一次出现的起点。

    Guards against compressing rhetorical repetition where the speaker
    deliberately repeats a word at a sentence boundary for emphasis
    (e.g. "...真相。真相是..."). We only treat consecutive identical
    tokens as a stutter when:
    - the previous token is NOT the end of an ASR sentence, AND
    - the gap between them is small (< 80ms — real stutters are tight)."""
    out: list[dict] = []
    runs = [1] * len(words)
    for k in range(len(words) - 2, -1, -1):
        if words[k]["word"] == words[k + 1]["word"]:
            runs[k] = runs[k + 1] + 1
    run_left = 0
    for k, w in enumerate(words):
        if run_left == 0:
            run_left = runs[k]
            compress = runs[k] >= 3  # 规范：很很、我我这种两遍的是真实口播，留着
        run_left -= 1
        if out and out[-1]["word"] == w["word"] and compress:
            prev = out[-1]
            gap = int(w["start_ms"]) - int(prev["end_ms"])
            is_stutter = gap < 80 and not prev.get("is_sentence_end")
            if is_stutter:
                was_end = prev.get("is_sentence_end") or w.get("is_sentence_end")
                out[-1] = {
                    "word": w["word"],
                    "start_ms": int(w["start_ms"]),
                    "end_ms": int(w["end_ms"]),
                }
                if was_end:
                    out[-1]["is_sentence_end"] = True
                continue
        out.append(dict(w))
    return out


def remove_fillers(words: list[dict]) -> list[dict]:
    """Drop standalone filler tokens (嗯/呃/呐/哎/诶). Tokens that are glued
    to a real word (e.g. '啊那个') are left alone."""
    out: list[dict] = []
    for w in words:
        if w["word"].strip() in STANDALONE_FILLERS:
            _carry_sentence_end(w, out)
            continue
        out.append(w)
    return out


def remove_punctuation_tokens(words: list[dict]) -> list[dict]:
    """Drop standalone punctuation tokens (，。、；：,.;:?!？!). These come
    back from Tencent ASR with the same timestamps as the preceding content
    word; if the splitter lands a break between the content word and its
    trailing comma, the comma starts the next chunk and drags its start_ms
    backwards, creating fake overlaps."""
    out: list[dict] = []
    after_list = False
    for w in words:
        if PUNCT_TOKEN_RE.match(w["word"]):
            _carry_sentence_end(w, out)
            # A Chinese enumeration separator can indicate a subtitle boundary.
            # 顿号前后的词都是罗列里的一项
            if out and ("、" in w["word"] or after_list):
                out[-1]["is_sentence_end"] = True
                out[-1]["is_list_end"] = out[-1]["is_list_item"] = True
            after_list = "、" in w["word"]
            continue
        if after_list:
            w["is_list_item"] = True
        out.append(w)
    return out


def merge_suffixes(words: list[dict]) -> list[dict]:
    """Glue suffix tokens (们 / 起来 / 下来 / …) to the previous word."""
    out: list[dict] = []
    for w in words:
        if out and w["word"] in SUFFIX_GLUE_TO_PREV:
            prev = out[-1]
            was_end = prev.get("is_sentence_end") or w.get("is_sentence_end")
            out[-1] = {
                "word": prev["word"] + w["word"],
                "start_ms": prev["start_ms"],
                "end_ms": int(w["end_ms"]),
            }
            if was_end:
                out[-1]["is_sentence_end"] = True
        else:
            out.append(dict(w))
    return out


def merge_forced_phrases(words: list[dict],
                          phrases: set[str]) -> list[dict]:
    """Find every occurrence of a forced phrase in the concatenated word
    text and merge the spanning words into a single pseudo-token. Longer
    phrases match first; overlapping shorter phrases are skipped."""
    if not words:
        return words

    # Concatenated text + per-character word index.
    word_text = [w["word"] for w in words]
    char_to_word: list[int] = []
    word_start_char: list[int] = []
    text_parts: list[str] = []
    cursor = 0
    for i, t in enumerate(word_text):
        word_start_char.append(cursor)
        for _ in t:
            char_to_word.append(i)
        text_parts.append(t)
        cursor += len(t)
    text = "".join(text_parts)
    mask = [False] * len(text)

    for phrase in sorted(phrases, key=lambda p: -len(p)):
        if not phrase:
            continue
        start = 0
        while True:
            idx = text.find(phrase.replace(" ", ""), start)
            if idx == -1:
                break
            end = idx + len(phrase.replace(" ", ""))
            if any(mask[k] for k in range(idx, end)):
                start = idx + 1
                continue
            # Mark; merge later.
            for k in range(idx, end):
                mask[k] = True
            start = end

    out: list[dict] = []
    i = 0
    while i < len(words):
        sc = word_start_char[i]
        hit = next((k for k in range(sc, sc + len(word_text[i])) if k < len(mask) and mask[k]), None)
        if hit is not None:
            # Extend through all consecutive masked chars.
            ec = hit
            while ec < len(mask) and mask[ec]:
                ec += 1
            last_word_idx = char_to_word[ec - 1]
            merged_text = _join(word_text[i:last_word_idx + 1])
            merged = {
                "word": merged_text,
                "start_ms": words[i]["start_ms"],
                "end_ms": words[last_word_idx]["end_ms"],
            }
            if any(words[k].get("is_sentence_end")
                   for k in range(i, last_word_idx + 1)):
                merged["is_sentence_end"] = True
            out.append(merged)
            i = last_word_idx + 1
        else:
            out.append(dict(words[i]))
            i += 1
    return out


# ---------------------------------------------------------------------------
# Splitting
# ---------------------------------------------------------------------------

LEFT_ATTACHERS |= {"跌到", "涨到", "降到", "升到", "跌了", "涨了"}
LEFT_ATTACHERS |= {"怎么", "怎样", "如何", "为什么"}
LEFT_ATTACHERS -= {"参考"}
PREFER_BREAK_AFTER |= {"叫做", "称为"}
PREFER_BREAK_AFTER |= {"在于"}
LEFT_ATTACHERS |= {"只", "只能", "仅仅", "跟", "和", "与", "被", "由", "从", "往", "共同", "一起", "来"}
RIGHT_ATTACHERS |= {"里面", "里边", "当中", "之中", "上面", "下面", "面前", "之间", "上游", "下游"}
FORCED_PHRASES |= {"在这里", "在那里", "到这里", "从这里"}
LEFT_ATTACHERS |= {"才", "才能", "才能够", "才可以", "才有", "才会"}
FORCED_PHRASES |= {"才有机会"}
LEFT_ATTACHERS |= {"永远", "其实", "可能", "真正", "只是", "仍然", "反而", "容易"}
NUMERIC_CLASSIFIERS |= {"人", "岁", "周", "个月", "千", "百", "届", "张", "台", "项", "轮", "遍"}
COMMON_2CHAR_WORDS |= {"块钱", "美金", "变成", "成为"}
LEFT_ATTACHERS |= {"变成", "成为", "当做", "作为", "做成"}
LEFT_ATTACHERS |= {"不去", "不会", "不能", "不要", "不想", "没法"}
FORCED_PHRASES |= {"那天晚上", "第二天", "那个时候"}
LEFT_ATTACHERS |= {"每", "每隔"}
COMMON_2CHAR_WORDS |= {"更多", "今天", "很多", "愿意", "能够", "通过"}
FORCED_PHRASES |= {"很多人", "是不是"}
LEFT_ATTACHERS |= {"你让", "我让", "但同时", "看到", "听到"}
RIGHT_ATTACHERS |= {"程度", "水平"}
FORCED_PHRASES |= {"中小公司", "中小企业",
    "保姆级教程", "信息差", "会员费用", "核心竞争力", "组织摩擦", "先进生产力", "结构性矛盾", "集团内另有任用", "游戏规则的一部分", "钉一下审批流", "创造力型的组织", "强管控型的组织", "Anthropic OpenAI", "OpenAI", "FDE", "Claude", "Claude Code", "Codex", "App Store", "Skill", "AI加业务操盘手", "业务操盘手", "一站式AI工作台", "个人一体化AI工作台", "AI全能助理", "标杆case", "数据系统", "订单系统", "既有系统", "世界杯", "开幕的那天", "开幕的晚上", "茶咖", "自己的店里面", "一个电视面前", "全国人民", "一小撮人", "这个时代", "愿意", "深度共振", "各种Agent", "各种skill", "Gap year", "标普500", "只差一步", "只差一点", "基本盘", "OPC一人公司", "AI分身", "AI助理", "最终的结果", "第一时间", "智能体", "专注度", "小天才", "Vibe Coding", "超级个体"}
LEFT_ATTACHERS |= {"我的", "你的", "他的", "她的", "它的", "我们的", "他们的", "自己的", "一定的"}
RIGHT_ATTACHERS -= {"反而"}
PREFER_BREAK_BEFORE |= {"反而", "永远", "真正", "以及"}
_NUMBER_PREFIX_RE = re.compile(r"^[\d一二三四五六七八九十百千万亿两零\.点]+")


def is_numberish(w: str) -> bool:
    return bool(w) and bool(_NUMBER_PREFIX_RE.match(w))


def starts_with_classifier(w: str) -> bool:
    if not w:
        return False
    for c in NUMERIC_CLASSIFIERS:
        if w.startswith(c):
            return True
    return False


def _join(parts):
    out = ""
    for p in parts:
        if out and p and out[-1].isascii() and out[-1].isalpha() and p[0].isascii() and p[0].isalpha():
            out += " "
        out += p
    return out


def words_text(words: list[dict], start: int, end: int) -> str:
    return _join(w["word"] for w in words[start:end])


_TIME_ADVERBS = {"每天", "每周", "每月", "每年", "经常", "总是", "一直"}
EXAMPLE_LEADS = {"比如说", "譬如说", "比方说"}
_CONDITIONAL_HEADS = {"如果", "假设", "倘若"}
_SHORT_SUBJECTS = {"你", "我", "他", "她", "它"}


def score_break(words: list[dict], start_idx: int, end_idx: int,
                chunk_chars: int, target: int) -> float:
    """Score breaking AFTER words[end_idx - 1]. Higher = better."""
    score = -((chunk_chars - target) ** 2) * 0.3

    if end_idx >= len(words):
        # End of stream. Strongly preferred when chunk fits soft max; just
        # mildly preferred when the chunk has overflowed (we should still
        # split earlier rather than dump the tail into an oversized line).
        if chunk_chars <= MAX_LEN_DEFAULT:
            return score + 100.0
        return score + 5.0

    prev_word = words[end_idx - 1]["word"]
    next_word = words[end_idx]["word"]

    # Hard-ish penalties (structural)
    # Let a new question begin with an interrogative after sentence punctuation.
    sentence_done = words[end_idx - 1].get("is_sentence_end")
    if prev_word in LEFT_ATTACHERS and not sentence_done:
        score -= 25
    if next_word in RIGHT_ATTACHERS and not (sentence_done and next_word not in PARTICLES_NEVER_LEAD):
        score -= 25
    if is_numberish(prev_word) and starts_with_classifier(next_word):
        score -= 50
    # 数量词后面是「X的Y」（我想做一个 / 系统的输出、对外做一次 / 公开的发声）：可以断在数量词后面，
    # An X的Y phrase can stay whole after an independent quantifier.
    if prev_word in QUANTIFIERS:
        ahead = "".join(w["word"] for w in words[end_idx:end_idx + 4])
        if "的" in ahead[:6]:
            score += 25
    # Keep a negative particle with the word it modifies.
    if len(prev_word) > 1 and prev_word[-1] in "不没" and prev_word not in {"要不", "差不", "对不", "了不"} and not sentence_done:
        score -= 25
    # Keep the comparison expression 没有……那么 / 这么 together.
    if prev_word.endswith("没有") and re.search(r"那么|这么", "".join(w["word"] for w in words[end_idx:end_idx + 5])):
        score -= 30
    if next_word in ("没有", "并没有") and re.search(r"那么|这么", "".join(w["word"] for w in words[end_idx + 1:end_idx + 6])):
        score += 25  # 抵消 RIGHT_ATTACHERS：比较句可以在「没有」前面断
    # 能 / 不能、是 / 不是：A不A 不拆
    if next_word.startswith("不") and len(next_word) >= 2 and prev_word[-1:] == next_word[1:2]:
        score -= 40
    if prev_word == "参考" and next_word.startswith(("它的", "他的", "你的", "我的", "我们的")):
        score -= 25
    if prev_word in QUANTIFIERS and next_word in {"跟", "和", "对", "给", "为", "向"}:
        score += 25
    if next_word == "是" and end_idx + 1 < len(words) and words[end_idx + 1]["word"].startswith(("怎么", "为什么", "啥", "谁", "哪", "一个", "一种", "由", "被", "靠")):
        score += 8
    if re.search(r"[\d一二三四五六七八九十百千万亿两几半]$", prev_word) and not is_numberish(prev_word) and starts_with_classifier(next_word):
        score -= 50
    if re.fullmatch(r"[这那哪每某][个位种类件条次场根套份句段家款本张项些]", prev_word):
        score -= 25
    if next_word.startswith("们"):
        score -= 50
    if prev_word == "地":
        score -= 12
    # Keep 给 / 帮 / 让 / 替 with a pronoun object.
    if prev_word[-1:] in {"给", "帮", "让", "替"} and next_word[:1] in {"你", "我", "他", "她", "它"}:
        score -= 25
    if re.search(r"最.{1,2}的$", words_text(words, start_idx, end_idx)):
        score -= 20
    if re.search(r"前[\d一二三四五六七八九十几]+大$", words_text(words, start_idx, end_idx)):
        score -= 15
    # 「差不多的 / 人」：的 后面的单字中心词不能甩到下一行开头
    if prev_word.endswith("的") and visible_len(next_word) == 1 and next_word not in RIGHT_ATTACHERS:
        score -= 8
    # 关键金额前断开，让数字单独亮出来
    if any(words_text(words, start_idx, end_idx).endswith(v) for v in AMOUNT_LEAD_VERBS) and is_numberish(next_word):
        tail = next_word + (words[end_idx + 1]["word"] if end_idx + 1 < len(words) else "")
        if any(u in tail for u in MONEY_UNITS):
            score += 25 + (25 if prev_word in LEFT_ATTACHERS else 0)
    # 18岁 / 之前：时间词后面的之前、以后跟着上一行走（压过 PREFER_BREAK_BEFORE 里的「之前」）
    if next_word in TIME_POSTFIXES and (
            is_numberish(prev_word) or prev_word[-1:] in set("岁年月日天号点周时")):
        score -= 30

    # Override for 每天/每周/etc + single-char verb (case: 每天 + 更/拍/写).
    # In this pattern 每天 belongs with the conditional setup, not the
    # following verb, so we override the -25 from LEFT_ATTACHERS above and
    # ALSO add a positive bonus to actively pull the splitter to break here.
    if (prev_word in {"每天", "每周", "每月", "每年"}
            and visible_len(next_word) == 1):
        score += 35  # net +10 after the -25 LEFT_ATTACHERS penalty

    # Soft bonuses
    if next_word in PREFER_BREAK_BEFORE:
        score += 6
    elif any(next_word.startswith(p) for p in PREFER_BREAK_BEFORE if len(p) >= 2):
        score += 3
    if prev_word in PREFER_BREAK_AFTER:
        score += 5
    # An introductory example phrase can appear on its own line.
    if prev_word in EXAMPLE_LEADS and chunk_chars >= 3:
        score += 15

    # An enumeration separator can indicate a subtitle boundary.
    if words[end_idx - 1].get("is_list_end"):
        score += 12
    score -= 10 * sum(1 for k in range(start_idx, end_idx - 1) if words[k].get("is_list_end"))
    items = [bool(words[k].get("is_list_item")) for k in range(start_idx, end_idx)]
    if any(items) and not all(items):  # 罗列的一项和别的话挤在一行
        score -= 22

    # Topic markers — strongly encourage breaking right before "第N..."
    # introductions so they land on their own subtitle line.
    if next_word in TOPIC_MARKERS or any(
            next_word.startswith(m) for m in TOPIC_MARKERS):
        score += 12

    # Chunks that end ON an interrogative word are completed questions —
    # nudge the splitter to land here so 真正重要的方式是什么 stays whole
    # rather than splitting 是 / 什么 across two lines. Guarded by a
    # min-length so we don't carve "你想要什么" into a 4-char chunk when
    # the speaker keeps going into "什么东西/什么时候".
    if (prev_word in {"什么", "谁", "啥"}
            and chunk_chars >= 6):
        score += 8

    # Pause-based bonus
    gap_ms = int(words[end_idx]["start_ms"]) - int(words[end_idx - 1]["end_ms"])
    if gap_ms >= 50:
        score += min(gap_ms, 1000) / 40
    if gap_ms >= 150 and prev_word in {"最", "更", "非常", "特别", "比较"}:
        score += 12

    # ASR sentence-boundary bonus — fires when prev_word was the last
    # content word of an ASR sentence (i.e. there was a comma/period in
    # the source). Only applies when the chunk fits within soft max; we
    # don't want this to entice the splitter into a 12-char hard candidate
    # just because the natural sentence boundary lives at its end.
    if (chunk_chars <= MAX_LEN_DEFAULT
            and words[end_idx - 1].get("is_sentence_end")):
        score += 10

    # Penalise chunks that swallow internal ASR sentence boundaries.
    # Each comma/period the chunk has crossed = a口播 pause we ignored.
    # Pair this with the sentence-end bonus above: the splitter is
    # pushed to land breaks ON ASR boundaries, not through them.
    internal_ends = sum(1 for k in range(start_idx, end_idx - 1)
                        if words[k].get("is_sentence_end"))
    if internal_ends > 0:
        score -= 12 * internal_ends

    # Conditional rhythm: 如果/假设 + 单字代词 should land as its own
    # subtitle (如果你 / 学一个人的方法), UNLESS the next word is a time
    # adverb that the conditional naturally absorbs (如果你每天 / 更个 ...).
    if (end_idx == start_idx + 2
            and end_idx < len(words)
            and words[start_idx]["word"] in _CONDITIONAL_HEADS
            and words[start_idx + 1]["word"] in _SHORT_SUBJECTS
            and words[end_idx]["word"] not in _TIME_ADVERBS
            and not words[end_idx]["word"].startswith("的")
            and int(words[end_idx]["start_ms"]) - int(words[end_idx - 1]["end_ms"]) >= 150):
        score += 18

    # Penalise breaking right after a single-character function word.
    if (visible_len(prev_word) == 1 and
            prev_word in {"的", "了", "也", "就", "都", "还", "又", "在"}):
        score -= 3

    # Penalise breaking right before a 的-modifier — 大量 / 的内容 reads worse
    # than keeping the X 的 Y together when it fits.
    if next_word == "的":
        score -= 10
    elif next_word.startswith("的") and visible_len(next_word) > 1:
        score -= 6

    # Don't split a common 2-char word across chunks. Check the LAST char
    # of prev_word + the FIRST char of next_word — this also catches cases
    # where ASR tokenized one side as a multi-char chunk (e.g. 一件事 + 情,
    # not just 事 + 情).
    if (prev_word and next_word
            and prev_word[-1] + next_word[0] in COMMON_2CHAR_WORDS):
        score -= 12

    return score


def split_word_stream(words: list[dict], target: int,
                       max_len: int, max_exception: int,
                       min_len: int) -> list[dict]:
    """Greedy split. Soft ceiling = max_len; chunks may push to max_exception
    only if every candidate ≤ max_len triggers a structural penalty."""
    chunks: list[dict] = []
    n = len(words)
    i = 0
    while i < n:
        soft_candidates: list[tuple[float, int]] = []
        hard_candidates: list[tuple[float, int]] = []
        chunk_chars = 0
        for j in range(i + 1, n + 1):
            # Ignore sentence-final particles when counting visible width.
            if words[j - 1]["word"] not in {"呢", "啊", "吧", "嘛", "呀", "哦", "哈"}:
                chunk_chars += visible_len(words[j - 1]["word"])
            if chunk_chars > max_exception and j > i + 1:
                break
            if chunk_chars < min_len and j < n:
                continue
            sc = score_break(words, i, j, chunk_chars, target)
            if chunk_chars <= max_len:
                soft_candidates.append((sc, j))
            else:
                hard_candidates.append((sc, j))

        pool = soft_candidates
        # Only escape into the 11–12 range if every soft option is bad
        # (i.e. negative score from a structural penalty). Otherwise we'd
        # rather hit the soft ceiling.
        if soft_candidates:
            best_soft = max(soft_candidates, key=lambda x: x[0])
            if best_soft[0] < 0 and hard_candidates:
                # Compare: maybe a hard candidate is significantly better.
                best_hard = max(hard_candidates, key=lambda x: x[0])
                if best_hard[0] > best_soft[0] + 5:
                    pool = hard_candidates
        elif hard_candidates:
            pool = hard_candidates

        if not pool:
            j = i + 1  # pathological single word > max_exception
        else:
            pool.sort(key=lambda x: (-x[0], x[1]))
            j = pool[0][1]

        chunks.append({
            "text": words_text(words, i, j),
            "start_ms": int(words[i]["start_ms"]),
            "end_ms": int(words[j - 1]["end_ms"]),
        })
        i = j
    return chunks


# ---------------------------------------------------------------------------
# Post-split transforms
# ---------------------------------------------------------------------------

def fix_single_char_tail(chunks: list[dict], max_len: int) -> list[dict]:
    """If chunk[i] ends with a char that combines with chunk[i+1]'s first
    char to form a common 2-char word, merge the two chunks when the
    result fits within ``max_len``.

    We deliberately do **not** physically move the orphan char from chunk
    A to chunk B. The score_break cross-word rule already discourages the
    splitter from picking such a break; if it still does (forced by
    length), moving a char text-level loses the underlying token boundary
    and can carve a multi-char ASR token apart (e.g. cutting 一件事 into
    一件 + 事). Full merge is safe; partial move is not."""
    out: list[dict] = []
    i = 0
    while i < len(chunks):
        if i == len(chunks) - 1:
            out.append(chunks[i])
            i += 1
            continue
        a, b = chunks[i], chunks[i + 1]
        a_text, b_text = a["text"], b["text"]
        if a_text and b_text:
            tail = a_text[-1]
            head = b_text[0]
            if (tail + head in COMMON_2CHAR_WORDS
                    and visible_len(a_text + b_text) <= max_len):
                out.append({
                    "text": a_text + b_text,
                    "start_ms": a["start_ms"],
                    "end_ms": b["end_ms"],
                })
                i += 2
                continue
        out.append(a)
        i += 1
    return out


def apply_contextual_corrections(chunks: list[dict],
                                  rules: list[dict]) -> list[dict]:
    """Apply corrections that fire only when context keywords appear in a
    window of nearby lines. Currently used for 报文 → 爆文."""
    if not rules:
        return chunks
    texts = [c["text"] for c in chunks]
    for rule in rules:
        src = rule.get("from", "")
        dst = rule.get("to", "")
        kws = rule.get("context_keywords", [])
        window = int(rule.get("window", 4))
        if not src or not dst or not kws:
            continue
        for i, t in enumerate(texts):
            if src not in t:
                continue
            lo = max(0, i - window)
            hi = min(len(texts), i + window + 1)
            context_blob = "".join(texts[lo:hi])
            if any(kw in context_blob for kw in kws):
                texts[i] = t.replace(src, dst)
    for i, t in enumerate(texts):
        chunks[i]["text"] = t
    return chunks


def apply_number_normalization(chunks: list[dict],
                                rules: list[list[str]]) -> list[dict]:
    """Per-line regex normalisation (56.2 → 56点2, 3~5 → 3到5, …)."""
    compiled = [(re.compile(p), r) for p, r in rules]
    for c in chunks:
        t = c["text"]
        for pat, repl in compiled:
            t = pat.sub(repl, t)
        c["text"] = t
    return chunks


def strip_punctuation(chunks: list[dict]) -> list[dict]:
    out: list[dict] = []
    for c in chunks:
        t = STRIP_PUNCT_RE.sub("", c["text"]).strip()
        if not t:
            continue
        out.append({**c, "text": t})
    return out


def fix_timing(chunks: list[dict], min_ms: int, gap_vacuum: int) -> list[dict]:
    """Enforce minimum duration and close small gaps (≤ gap_vacuum) by
    extending the previous chunk's end. Gaps larger than gap_vacuum are
    preserved (口播停顿)."""
    for i in range(len(chunks) - 1):
        gap = chunks[i + 1]["start_ms"] - chunks[i]["end_ms"]
        if 0 < gap <= gap_vacuum:
            chunks[i]["end_ms"] = chunks[i + 1]["start_ms"]
    for i, c in enumerate(chunks):
        dur = c["end_ms"] - c["start_ms"]
        if dur < min_ms:
            if i + 1 < len(chunks):
                cap = chunks[i + 1]["start_ms"]
                c["end_ms"] = min(c["start_ms"] + min_ms, max(cap, c["start_ms"] + 1))
            else:
                c["end_ms"] = c["start_ms"] + min_ms
    return chunks


# ---------------------------------------------------------------------------
# QA report
# ---------------------------------------------------------------------------

def cps(text: str, start_ms: int, end_ms: int) -> float:
    dur_s = max((end_ms - start_ms) / 1000.0, 0.001)
    return visible_len(text) / dur_s


def build_qa_report(chunks: list[dict], *, max_len: int,
                     max_exception: int, min_ms: int,
                     max_ms: int, max_cps: float,
                     audio_duration_ms: int | None) -> dict:
    over_max = []          # > max_len (rule exception candidates)
    over_exception = []    # > max_exception (hard violations)
    punct_residue = []
    too_short = []
    too_long = []
    high_cps = []
    overlaps = []
    negative_dur = []
    high_risk: dict[str, list[int]] = {name: [] for name, _ in QA_HIGH_RISK}
    # 规范「最终校验」补的几项（2026-10-02）
    timeline_in_text = [(i, c["text"]) for i, c in enumerate(chunks, start=1)
                        if re.search(r"\d\d:\d\d:\d\d|-->", c["text"])]
    open_gaps = [(i + 1, chunks[i + 1]["start_ms"] - chunks[i]["end_ms"]) for i in range(len(chunks) - 1)
                 if 0 < chunks[i + 1]["start_ms"] - chunks[i]["end_ms"] <= GAP_VACUUM_MS]
    bad_head = [(i, c["text"]) for i, c in enumerate(chunks, start=1) if LINE_HEAD_BAD.search(c["text"])]
    bad_tail = [(i, c["text"]) for i, c in enumerate(chunks, start=1)
                if any(c["text"].endswith(w) for w in LEFT_ATTACHERS - QUANTIFIERS if len(w) >= 2)
                or c["text"].endswith(("才能", "容易"))]  # Keep the X的Y exception.
    split_word = [(i, chunks[i - 1]["text"] + " / " + chunks[i]["text"]) for i in range(1, len(chunks))
                  if chunks[i - 1]["text"][-1:] + chunks[i]["text"][:1] in COMMON_2CHAR_WORDS]
    flash = [(i, c["text"]) for i, c in enumerate(chunks, start=1)
             if visible_len(c["text"]) <= 3 and c["end_ms"] - c["start_ms"] < 600]
    pronoun_lines = [i for i, c in enumerate(chunks, start=1) if re.search(r"[他她它]", c["text"])]
    pair_risk = {}
    for i in range(1, len(chunks)):
        pair = chunks[i - 1]["text"] + " / " + chunks[i]["text"]
        for name, pat in QA_HIGH_RISK_PAIRS:
            if pat.search(pair):
                pair_risk.setdefault(name, []).append(i)

    for i, c in enumerate(chunks, start=1):
        vl = visible_len(c["text"])
        if vl > max_exception:
            over_exception.append((i, c["text"], vl))
        elif vl > max_len:
            over_max.append((i, c["text"], vl))
        if PUNCT_RESIDUE_RE.search(c["text"]):
            punct_residue.append((i, c["text"]))
        dur = c["end_ms"] - c["start_ms"]
        if dur < 0:
            negative_dur.append((i, dur))
        elif dur < min_ms:
            too_short.append((i, dur))
        elif dur > max_ms:
            too_long.append((i, dur))
        speed = cps(c["text"], c["start_ms"], c["end_ms"])
        if speed > max_cps:
            high_cps.append((i, round(speed, 1)))
        for name, pat in QA_HIGH_RISK:
            if pat.search(c["text"]):
                high_risk[name].append(i)

    for i in range(len(chunks) - 1):
        if chunks[i]["end_ms"] > chunks[i + 1]["start_ms"]:
            overlaps.append((i + 1, i + 2))

    last_end = chunks[-1]["end_ms"] if chunks else 0
    audio_overrun = None
    if audio_duration_ms and last_end > audio_duration_ms + 200:
        audio_overrun = (last_end, audio_duration_ms)

    return {
        "count": len(chunks),
        "over_max": over_max,
        "over_exception": over_exception,
        "punct_residue": punct_residue,
        "too_short": too_short,
        "too_long": too_long,
        "high_cps": high_cps,
        "overlaps": overlaps,
        "negative_dur": negative_dur,
        "audio_overrun": audio_overrun,
        "high_risk": {k: v for k, v in high_risk.items() if v},
        "longest": max((visible_len(c["text"]) for c in chunks), default=0),
        "timeline_in_text": timeline_in_text,
        "open_gaps": open_gaps,
        "bad_head": bad_head,
        "bad_tail": bad_tail,
        "split_word": split_word,
        "flash": flash,
        "pronoun_lines": pronoun_lines,
        "pair_risk": pair_risk,
    }


def print_qa_report(report: dict, *, file=sys.stderr) -> None:
    print("--- QA report ---", file=file)
    print(f"chunks: {report['count']}", file=file)

    def show(label, items, fmt=None):
        if not items:
            return
        print(f"  {label}: {len(items)}", file=file)
        for it in items[:5]:
            if fmt:
                print(f"    {fmt(it)}", file=file)
            else:
                print(f"    {it}", file=file)
        if len(items) > 5:
            print(f"    … and {len(items) - 5} more", file=file)

    show("over max_len", report["over_max"],
         fmt=lambda x: f"#{x[0]} ({x[2]}字) {x[1]}")
    show("over hard cap", report["over_exception"],
         fmt=lambda x: f"#{x[0]} ({x[2]}字) {x[1]}")
    show("punct residue", report["punct_residue"],
         fmt=lambda x: f"#{x[0]} {x[1]}")
    show("too short (<400ms)", report["too_short"],
         fmt=lambda x: f"#{x[0]} ({x[1]}ms)")
    show("too long (>6s)", report["too_long"],
         fmt=lambda x: f"#{x[0]} ({x[1]}ms)")
    show("high CPS (>12)", report["high_cps"],
         fmt=lambda x: f"#{x[0]} ({x[1]} CPS)")
    show("overlaps", report["overlaps"])
    show("negative duration", report["negative_dur"])
    if report["audio_overrun"]:
        end, dur = report["audio_overrun"]
        print(f"  last end {end}ms exceeds audio duration {dur}ms by >200ms",
              file=file)
    if report["high_risk"]:
        print("  high-risk pattern hits:", file=file)
        for name, idxs in report["high_risk"].items():
            head = ",".join(f"#{i}" for i in idxs[:5])
            extra = f" (+{len(idxs)-5} more)" if len(idxs) > 5 else ""
            print(f"    {name}: {head}{extra}", file=file)
    # 规范「最终校验」补的几项（2026-10-02）
    print(f"  longest line: {report.get('longest', 0)}", file=file)
    show("timeline text in body", report.get("timeline_in_text", []))
    show("gaps not closed (<=2s)", report.get("open_gaps", []))
    show("bad line head (的/们/方位词/语气词)", report.get("bad_head", []))
    show("bad line tail (该跟后面走的词)", report.get("bad_tail", []))
    show("common word split across lines", report.get("split_word", []))
    show("flash lines (<=3字 <600ms，人名闪现？)", report.get("flash", []))
    if report.get("pronoun_lines"):
        print(f"  他/她/它 lines to check: " + ",".join(f"#{i}" for i in report["pronoun_lines"][:20]), file=file)
    for name, idxs in report.get("pair_risk", {}).items():
        print(f"  cross-line risk {name}: " + ",".join(f"#{i}" for i in idxs[:5]), file=file)
    print("--- end QA ---", file=file)


# ---------------------------------------------------------------------------
# Top-level entry
# ---------------------------------------------------------------------------

def re_segment(sentences: list[dict], *,
               target: int = TARGET_LEN_DEFAULT,
               max_len: int = MAX_LEN_DEFAULT,
               max_exception: int = MAX_LEN_EXCEPTION,
               min_len: int = MIN_LEN_DEFAULT,
               substitutions: list[tuple[str, str]] | None = None,
               corrections: dict | None = None,
               strip_punct: bool = True,
               audio_duration_ms: int | None = None,
               return_report: bool = False):
    """Re-segment Tencent ASR sentences into short subtitle chunks.

    If ``return_report`` is True, returns ``(chunks, qa_report)``;
    otherwise just ``chunks`` (for backward compatibility)."""
    if substitutions is None:
        substitutions = load_substitutions()
    if corrections is None:
        corrections = load_corrections()

    # 1. flatten
    words = flatten_sentences(sentences)
    if not words:
        report = build_qa_report([], max_len=max_len,
                                  max_exception=max_exception,
                                  min_ms=MIN_DURATION_MS,
                                  max_ms=MAX_DURATION_MS,
                                  max_cps=MAX_CPS,
                                  audio_duration_ms=audio_duration_ms)
        return ([], report) if return_report else []

    # 2. drop standalone punctuation tokens (they share timestamps with
    # neighbouring content words and corrupt chunk boundaries)
    words = remove_punctuation_tokens(words)

    # 3. stutter
    words = compress_stutter(words)

    # 4. fillers
    words = remove_fillers(words)

    # 5. glue suffixes
    words = merge_suffixes(words)

    # 6. forced phrases — merge BOTH wrong-form sources (so per-token
    # corrections like 追蜜→追觅 can match a phrase ASR scattered into
    # single chars) and corrected destinations (so subsequent runs keep
    # the right form intact).
    forced = set(FORCED_PHRASES)
    for src, dst in corrections["unconditional"]:
        forced.add(src)
        forced.add(dst)
    words = merge_forced_phrases(words, forced)

    # 7. unconditional corrections (per-token) — now operates on the
    # merged pseudo-tokens, so multi-char Chinese homophone fixes hit.
    words = apply_corrections_to_words(words, corrections["unconditional"])

    # 8. sensitive-word substitution (per-token)
    words = apply_corrections_to_words(words, substitutions)

    # 8. split
    chunks = split_word_stream(words, target=target, max_len=max_len,
                                max_exception=max_exception, min_len=min_len)

    # 9. single-char tail rebalance
    chunks = fix_single_char_tail(chunks, max_len=max_exception)

    # 10. contextual corrections (报文 → 爆文)
    chunks = apply_contextual_corrections(
        chunks, corrections.get("contextual", []))

    # 11. number normalization
    chunks = apply_number_normalization(
        chunks,
        corrections.get("number_normalization", {}).get("rules", []))

    # 12. strip punctuation
    if strip_punct:
        chunks = strip_punctuation(chunks)
    else:
        chunks = [c for c in chunks if c["text"].strip()]
        for c in chunks:
            c["text"] = c["text"].strip()

    # 13. timing
    chunks = fix_timing(chunks, min_ms=MIN_DURATION_MS,
                         gap_vacuum=GAP_VACUUM_MS)

    # Pin edges
    if chunks:
        if chunks[0]["start_ms"] < 2000:  # 开头 2 秒内开口才贴到 0，不让字幕在说话前很久就出现
            chunks[0]["start_ms"] = 0
        if audio_duration_ms and audio_duration_ms > chunks[-1]["end_ms"]:
            chunks[-1]["end_ms"] = min(audio_duration_ms, chunks[-1]["end_ms"] + 2000)

    report = build_qa_report(
        chunks, max_len=max_len, max_exception=max_exception,
        min_ms=MIN_DURATION_MS, max_ms=MAX_DURATION_MS,
        max_cps=MAX_CPS, audio_duration_ms=audio_duration_ms)

    return (chunks, report) if return_report else chunks


# ---------------------------------------------------------------------------
# SRT helpers
# ---------------------------------------------------------------------------

def format_timestamp(ms: int) -> str:
    h, ms = divmod(int(ms), 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(chunks: list[dict], out_path: Path) -> int:
    with out_path.open("w", encoding="utf-8", newline="\n") as f:
        for i, c in enumerate(chunks, start=1):
            start, end = int(c["start_ms"]), int(c["end_ms"])
            if end <= start:
                nxt = int(chunks[i]["start_ms"]) if i < len(chunks) else start + 500
                end = max(start + 1, min(start + 500, nxt))
            f.write(f"{i}\n")
            f.write(f"{format_timestamp(start)} --> {format_timestamp(end)}\n")
            f.write(f"{c['text']}\n\n")
    return len(chunks)


# ---------------------------------------------------------------------------
# Cache parsing for standalone CLI use
# ---------------------------------------------------------------------------

def audio_duration_ms(value: object) -> int | None:
    """DescribeTaskStatus reports AudioDuration in seconds."""
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    return round(seconds * 1000) if math.isfinite(seconds) and seconds > 0 else None


def audio_duration_from_cache(cache: dict) -> int | None:
    return audio_duration_ms(cache.get("AudioDuration"))


def parse_cache(cache: dict) -> list[dict]:
    """Convert a transcribe.py JSON cache into the sentence-list shape
    ``re_segment`` expects. Word OffsetStartMs/OffsetEndMs are sentence-
    relative, so we add the sentence's StartMs to get absolute timestamps."""
    sentences = []
    for sd in cache.get("ResultDetail", []):
        text = sd.get("FinalSentence") or sd.get("SliceSentence") or ""
        sent_start = int(sd.get("StartMs", 0))
        sent_end = int(sd.get("EndMs", 0))
        words_raw = sd.get("Words") or []
        words = [
            {
                "word": w.get("Word", ""),
                "start_ms": sent_start + int(w.get("OffsetStartMs", 0)),
                "end_ms": sent_start + int(w.get("OffsetEndMs", 0)),
            }
            for w in words_raw
        ]
        sentences.append({
            "text": text,
            "start_ms": sent_start,
            "end_ms": sent_end,
            "words": words,
        })
    return sentences


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    p = argparse.ArgumentParser(
        description="Re-segment a Tencent ASR JSON cache into 口播-style SRT.")
    p.add_argument("cache", type=Path, help="Path to transcribe.py JSON cache.")
    p.add_argument("-o", "--output", type=Path, required=True,
                   help="Output .srt path.")
    p.add_argument("--target", type=int, default=TARGET_LEN_DEFAULT)
    p.add_argument("--max-len", type=int, default=MAX_LEN_DEFAULT)
    p.add_argument("--max-exception", type=int, default=MAX_LEN_EXCEPTION)
    p.add_argument("--min-len", type=int, default=MIN_LEN_DEFAULT)
    p.add_argument("--keep-punct", action="store_true",
                   help="Don't strip internal punctuation.")
    p.add_argument("--no-substitute", action="store_true",
                   help="Skip sensitive-word substitution (e.g. 投资 → tz).")
    p.add_argument("--no-correct", action="store_true",
                   help="Skip ASR error corrections (Anthropic, Agent, …).")
    args = p.parse_args()

    cache = json.loads(args.cache.read_text(encoding="utf-8"))
    sentences = parse_cache(cache)
    dur_ms = audio_duration_from_cache(cache)
    subs = [] if args.no_substitute else load_substitutions()
    corrs = {"unconditional": [], "contextual": [],
             "number_normalization": {"rules": []}} if args.no_correct \
        else load_corrections()
    chunks, report = re_segment(
        sentences,
        target=args.target,
        max_len=args.max_len,
        max_exception=args.max_exception,
        min_len=args.min_len,
        substitutions=subs,
        corrections=corrs,
        strip_punct=not args.keep_punct,
        audio_duration_ms=dur_ms,
        return_report=True,
    )
    n = write_srt(chunks, args.output)
    print(f"wrote {n} chunks to {args.output}", file=sys.stderr)
    print_qa_report(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
