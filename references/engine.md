# 引擎层参考（assets/engine/render.py）

引擎是「厚层」，负责所有机制。新期不修改引擎，只 import 它并覆写四个全局。本文件是写镜头函数时的原语速查。

## 一、模块初始化与覆写机制

`import render as R` 时，引擎会先读**它自己目录**的 `work/timeline.json` 初始化 `SCENES/TOTAL/SUBS/CUES`。
应用层 import 后必须覆写这四个全局，才能让引擎的 `draw_subs()` / `Cue` 用本期时间线：

```python
R.SCENES = tl['scenes']
R.TOTAL  = tl['total']
R.SUBS   = [(sc['start']+l['start'], sc['start']+l['start']+l['dur'], l['text'])
            for sc in tl['scenes'] for l in sc['lines']]
R.CUES   = {s['id']: R.Cue(s) for s in tl['scenes']}
```

`W, H = 1920, 1080`。`FPS` 从 timeline 读（60）。

## 二、timeline.json 数据结构（唯一事实源）

```json
{
  "fps": 60, "voice": "zh-CN-YunxiNeural", "total": 229.932,
  "scenes": [
    {"id": "tokenize", "step": "01  切分 · Tokenize",
     "start": 15.488, "dur": 16.42,
     "lines": [
       {"text": "第一步，切分。", "wav": "work/tts/01.wav",
        "start": 0.8, "dur": 2.112,
        "words": [{"i": 0, "text": "第一", "t": 0.097, "d": 0.271}]}
     ]}
  ]
}
```

- `sc['start']` / `sc['dur']` 是**全局秒**；`l['start']` / `l['dur']` 是**相对场景起点**的秒。
- `words[i].i` 是词在 `text` 中的字符起点；`t` / `d` 是相对本句的秒。
- 词对齐桥梁 `Cue`：`cu.at(i)` 第 i 句起点、`cu.end(i)` 第 i 句结束、`cu.w(i, sub, nth=0)` 词 `sub` 被念到的时刻。
  006 的 `cw(cu, sub)` 改进版：遍历 `cu.L` 自动找含 `sub` 的行号，找不到返回 `cu.dur`（即动画不触发）。

## 三、绘图原语速查

### 数学（时间轴基石）
| 函数 | 签名 | 用途 |
|---|---|---|
| `seg` | `(t, a, b)` | 区间归一化 `clamp((t-a)/(b-a))`，一切动画的骨架 |
| `ease` / `eout` / `einout` | `(t)` | smoothstep / 缓出 / 四次 ease-in-out |
| `clamp` / `lerp` | `(x,a,b)` / `(a,b,t)` | 限幅 / 插值 |

### 颜色与色板
```
BG=0x141210  INK=0x27231F  INK2=0x3A342E
CREAM=0xF2EADF  GREY=0x8F877D  DIM=0x5A544D
ORANGE=0xE07A4F  BLUE=0x7FA6D9  GREEN=0x8EC29A
LAV=0xB4A2E0  GOLD=0xE6C26A  RED=0xD9776E
PASTELS=[BLUE, GREEN, LAV, GOLD, 0xE79C83, 0x7EC8C3]
```
`col(h, a=1.0)` 打包 ARGB；`mix(h1, h2, t)` 通道插值。

### 字体与文字
| 函数 | 签名 | 说明 |
|---|---|---|
| `T` | `(c, s, x, y, size=32, color=CREAM, alpha=1.0, weight=400, mono=False, align='l')` | **以 (x,y) 为垂直中心**画字；align `l`/`c`/`r`；返回宽度 |
| `tw` | `(s, size, weight=400, mono=False)` | 测宽，用于居中排布 |
| `font` / `runs` | `(fam,size,weight)` / `(s,mono,weight)` | 带缓存；`runs()` 逐字查字形回退，避免缺字豆腐块 |

字体族：`PingFang SC` / `Menlo` / 回退 `Hiragino Sans GB`。

### 图形
| 函数 | 签名 | 说明 |
|---|---|---|
| `P` | `(color, alpha=1.0, stroke=None)` | 造 Paint；stroke 非 None = 描边模式 |
| `rrect` | `(c,x,y,w,h,r, fill=None, falpha=1, stroke=None, salpha=1, sw=2)` | 圆角矩形 |
| `line` | `(c,x1,y1,x2,y2,color,alpha=1,w=2,dash=None)` | `dash=[10,8]` 虚线 |
| `poly` | `(c, pts, color, alpha=1, stroke=None, close=False)` | 折线/多边形；stroke 传线宽 |
| `head` / `arrow` | `(c,x,y,ang,size,color,alpha)` / `(c,x1,y1,x2,y2,color,alpha,w,hs,dash)` | 箭头三角 / 线+箭头 |
| `glow` | `(c,x,y,r,color,alpha)` | 径向渐变光晕 |
| `check` / `cross` | `(c,x,y,s,color,alpha,w=5)` | 对勾 / 叉号 |
| `chip` | `(c,s,cx,cy,size=26,color=CREAM,fill=INK,falpha=1,stroke=None,salpha=1,alpha=1,weight=500,mono=False,padx=None,h=None,w=None,r=None)` | 胶囊标签，返回宽度 |
| `spark` | `(c,x,y,r,t,alpha=1,color=ORANGE)` | 8 芒旋转星芒，`rot=t*.35` |
| `bez_pts` | `(p0,p1,p2,p3,frac,n=24)` | 三次贝塞尔采样成折线点列 |
| `layer` | `with layer(c, a):` | 上下文管理器，`a<0.998` 时 `saveLayerAlpha` 做整体淡入淡出 |

所有原语在 `alpha <= 0.004` 时提前返回（跳过不可见元素，性能优化）。

### 全局画面层
- `background(c, t)`：网格点 + 双色漂移 glow + 径向暗角。
- `draw_subs(c, t)`：黑胶囊字幕，读 `SUBS`，淡入 .12s / 淡出 .15s，`SUB_Y=992`、`SUB_SIZE=34`，超 `SUB_MAX=1360` 折两行。
- `draw_hud(c, t)`：左上角片名、右上角 step、底部进度条。
- `scene_thumb(sid, lt)`：递归渲染某镜某时刻缩略图，带 LRU 缓存；meta 场景用它展示流水线。

## 四、镜头函数与注册

- 统一签名 `(c, t, sc, cu)`：`c`=Canvas，`t`=**相对场景起点**秒，`sc`=scene dict，`cu`=Cue。
- 注册：`SCENE_FUNCS = {'intro': s_intro, 'tokenize': s_tokenize, ...}`（引擎在 L1338 附近）。
- 主循环 `render_frame(c, t)`：
  1. `background(c, t)`
  2. 遍历 `SCENES`，`tt = t - sc['start']`，落在 `[0, dur)` 内的镜头绘制；
     `OVERLAP=0.6` 使相邻镜头时间交叠 → 前 0.6s 淡入、后 0.6s 淡出，`layer` 交叉淡化。
  3. `draw_hud(c,t)` → `draw_subs(c,t)` → 全局首尾黑场 `fade = seg(t,0,.8)*(1-seg(t,TOTAL-1.5,TOTAL))`。

**006 应用层的差异**：`render_frame` 无 `layer` 交叉淡化、无全局黑场 fade，靠各镜自身 `seg()` 入场；
`hud` 在 `draw_subs` 之后调。这两处是可配置项，不是必须用 006 的简化版。

## 五、源码自引用（迁移注意）

`render.py` 的 `SRC_LINES = open(__file__).read().split('\n')` 读自身源码，供 meta 场景
"实时展示渲染代码"与 agent 场景日志行数。迁移时**保留该文件可读**，否则 import 报错。
