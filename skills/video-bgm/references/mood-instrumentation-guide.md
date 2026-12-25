# 短视频 8 大题材配器词典与纯器乐 AI 提示词模板

> 使用原则：同一批次多条视频从不同象限或不同主奏乐器切入，拉开听觉辨识度；所有口播配乐提示词首尾均须声明 **纯器乐无人声（Pure instrumental, strictly no vocals/humming）** 与 **中频温润让位人声（warm midrange leaving space for spoken voiceover）**。

---

## 一、8 大题材配器速查表

| 题材象限 | 典型内容场景 | 主奏与协奏配器 | 推荐 BPM | 推荐 `gain_db` | 参考曲风方向 | 避坑禁区 |
|---|---|---|---|---|---|---|
| **1. 人文故事 / 人物传记** | 人物成长故事、匠人精神、师者风范、文化传承 | 清透钢琴铺陈 + 温暖独奏大提琴（Solo Cello & Felt Piano） | `68–76` | `-8.5` | Max Richter 式现代室内弦乐、电影抒情独奏大提琴 | 电子合成器琶音、重鼓点 |
| **2. 岁末复盘 / 走心独白** | 年度反思、焦虑与安宁、人生转折、深夜自省 | 北欧新古典毛毡独奏钢琴 + 后段极轻低音暖弦（Neoclassical Felt Piano & Warm Low Strings） | `60–68` | `-9.5 ~ -10.0` | 坂本龙一、Nils Frahm 式极简留白独奏钢琴 | 欢快节奏、高频叮当声 |
| **3. 户外松弛 / 生活观察** | 河畔散步、城市街景、节日氛围、旅行与日常 Vlog | 阳光原声指弹木吉他 + 清透轻钢琴/微风泛音（Fingerstyle Acoustic Guitar & Light Piano） | `88–98` | `-8.5` | 轻盈 Bossa Nova 吉他、原声民谣指弹 | 沉重悲情大弦乐 |
| **4. 商业认知 / 理性框架拆解** | 策略对比、行业判断、职场破局、经营决策拆解 | 克制现代极简钢琴 + 柔和木贝斯拨弦与空气感 Pad（Minimalist Modern Piano & Subtle Plucked Bass） | `76–86` | `-9.0` | 现代纪录片解说底乐、播客轻律动钢琴 | 热血史诗交响、喧宾夺主主旋律 |
| **5. 亲子陪伴 / 成长治愈** | 家庭沟通温度、孩子成长瞬间、细腻情感记录 | 尼龙弦古典吉他 + 温暖木管/轻柔室内四重奏（Nylon Guitar & Warm Chamber Quartet） | `70–80` | `-8.5` | 温暖治愈原声吉他与室内弦乐纯伴奏 | 冷峻工业电音 |
| **6. 时代趋势 / AI 与科技视野** | 效率革命、技术周期变化、未来能力演进 | 温润电钢琴 Rhodes + 呼吸感环境暖垫 + 极轻脉冲（Warm Rhodes Piano & Ambient Pulse，无尖锐高频） | `80–90` | `-9.0` | 温和科技纪录片氛围电钢与空气感合成垫 | 赛博朋克失真重低音 |
| **7. 悬念切入 / 误区排雷** | 破除常见迷思、避坑拆解、反常识真相揭晓 | 极简拨弦大提琴 Pizzicato + 留白悬停钢琴单音，中后段转为明朗和弦 | `78–88` | `-9.0` | 轻悬疑探案/经济科普拨弦短句 | 惊悚恐怖音效 |
| **8. 东方雅韵 / 哲思慢谈** | 个人随笔、读书触动、长期主义与慢生活思考 | 留白极简钢琴 + 温润木质泛音与空灵长弦（Zen Minimalist Piano & Ethereal Strings） | `58–66` | `-9.5` | 东方禅意器乐留白、慢弦极简氛围 | 西式流行重鼓组 |

---

## 二、满时长纯器乐 AI 提示词模板（适配 SeedMusic 1.0 等，实测零人声）

### 模板 A：人文温度 · 钢琴与大提琴对话（适合人物故事/文化访谈）
```text
Pure instrumental chamber soundtrack, strictly no vocals, no singing, no humming. Warm neoclassical piano and lyrical solo cello duet, 72 BPM, gentle 4/4 time. First 25 seconds: intimate soft felt piano arpeggios with warm air and breathing space; from 25 seconds onward: a rich, expressive solo cello enters with a tender, noble melody conversing gently with the piano, evoking quiet dignity, empathy, and timeless warmth; final 15 seconds: graceful resolution fading softly. Clean midrange leaving clear room for spoken voiceover, no drums, no harsh high frequencies.
```

### 模板 B：走心沉思 · 毛毡钢琴与后段低音暖弦（适合复盘/独白/深度思考）
```text
Pure instrumental neoclassical minimalist solo piano and subtle warm low strings, strictly no vocals, no humming. 66 BPM, calm winter evening contemplation inspired by Ryuichi Sakamoto and Nils Frahm. Sparse, delicate felt piano notes with generous silence and breathing room in the first half; in the second half, soft warm cello and double bass harmonic pads gently swell underneath to convey quiet courage and inner peace, ending in a serene, unhurried decay. No percussion, no bright synth leads, voiceover-friendly mix.
```

### 模板 C：阳光松弛 · 原声指弹木吉他与轻快生活感（适合生活观察/户外实景/Vlog）
```text
Pure instrumental acoustic folk-jazz breeze, strictly no vocals, no singing, no whistling. Bright warm fingerstyle acoustic guitar paired with light playful upright piano and subtle bell harmonics, 94 BPM. Relaxed, joyful, effortless riverside morning walk vibe, full of vitality and unhurried charm, light brushed acoustic groove without heavy kick drums, smooth natural ending. Clear uncluttered midrange ideal for spoken storytelling.
```

### 模板 D：理性通透 · 现代书房轻律动（适合方法论/商业拆解/决策分析）
```text
Pure instrumental modern editorial underscore, strictly no vocals, no humming. Warm Rhodes electric piano, soft muted acoustic piano chords, and gentle plucked upright bass pulse, 82 BPM. Intelligent, clear-headed, calm analytical flow with subtle forward momentum, zero heavy drums, soft rounded transients that sit naturally beneath a calm spoken voiceover, clean gentle fade-out.
```
