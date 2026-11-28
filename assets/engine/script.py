# -*- coding: utf-8 -*-
"""旁白脚本。每一项是一句：一个配音片段，也是一条字幕。"""

SCENES = [
    dict(id='intro', step=None, lead=1.2, lines=[
        '你输入一句话，几秒钟后，Claude 给出回答。',
        '这中间，到底发生了什么？',
        '这部短片，带你看一遍 Claude Opus 5.5 从读题到交付的全过程。',
    ]),
    dict(id='tokenize', step='01  切分 · Tokenize', lines=[
        '第一步，切分。',
        '模型并不直接读汉字，而是先把文字切成一个个 token。',
        '每个 token，对应词表里的一个编号。',
        '从这一刻起，语言变成了数字。',
    ]),
    dict(id='embed', step='02  嵌入 · Embedding', lines=[
        '第二步，嵌入。',
        '每个编号，会被换成一个几千维的向量，也就是高维空间里的一个点。',
        '意思相近的词，在这个空间里靠得更近。',
    ], tail=1.6),
    dict(id='attention', step='03  注意力 · Attention', lines=[
        '第三步，注意力。',
        '读到“它”的时候，模型会回头看前面的每一个词，计算该把注意力放在哪里。',
        '在这里，“它”最关注的是“小猫”。',
        '每个词都在和它前面的所有词做这样的计算，而且是并行完成的。',
    ], tail=1.8),
    dict(id='layers', step='04  层层堆叠 · Layers', lines=[
        '注意力之后是前馈网络，两者合起来构成一层。',
        '这样的层，要堆叠几十甚至上百层。',
        '越往上，表示越抽象：从字词，到语法，到语义，再到意图。',
        'Opus 5.5 的具体层数和参数量没有公开；这里展示的，是这类大模型普遍采用的 Transformer 结构。',
    ]),
    dict(id='predict', step='05  逐个生成 · Next token', lines=[
        '最后一层的输出，会变成下一个 token 的概率分布。',
        '模型从中选出一个，接到句子末尾，作为新的输入，再走一遍所有层。',
        '所以，回答是一个 token 接一个 token 写出来的。',
        '你看到的流式输出，就是这个循环。',
    ], tail=1.4),
    dict(id='train', step='06  训练 · Training', lines=[
        '这些能力从哪里来？',
        '先是预训练。',
        '模型在海量文本上反复练习预测下一个词，误差一点点下降，知识沉淀进参数里。',
        '然后是后训练：通过人类反馈和 Claude 的宪法原则，它学会有帮助、诚实，并避免造成伤害。',
        'Opus 5.5 的知识，截止到 2026 年 6 月。',
    ]),
    dict(id='think', step='07  自适应思考 · Adaptive thinking', lines=[
        'Opus 5.5 有一个关键特性：自适应思考，而且始终开启。',
        '回答之前，它会先在内部推演：拆解问题，尝试思路，检查结果。',
        '想多深，由 effort 档位控制：从 low 到 max 一共五档，默认是 medium。',
        '简单的问题，它可以直接回答；问题越难、档位越高，它想得越久、越深。',
    ], tail=2.2),
    dict(id='context', step='08  上下文 · Context', lines=[
        '它一次能读入一百万 token 的上下文，足够装下一整本长篇小说，或者一个中型代码库。',
        '单次输出，最多十二万八千 token。',
    ], tail=1.6),
    dict(id='agent', step='09  智能体循环 · Agent loop', lines=[
        '但让它真正能干活的，是智能体循环。',
        '思考，调用工具，观察结果，再思考。',
        '读文件，跑命令，查网页，一轮接一轮，直到任务完成。',
    ], tail=2.0),
    dict(id='meta', step='10  这部短片 · Meta', lines=[
        '这部短片，就是这样做出来的。',
        '没有素材图，也没有视频模型；每一帧画面，都是 Opus 5.5 写代码算出来的，配乐也是代码合成的。',
        '写代码，渲染，截图检查，修改，再渲染。',
        '这本身，就是它的工作方式。',
    ], tail=1.6),
    dict(id='outro', step=None, lines=[], hold=9.0),
]

# 动画与音效共用的时间常量
TOKEN_SPLIT_STAGGER = 0.07
PREDICT_OFFSET = 0.4        # 相对 predict 第 1 句
PREDICT_DURS = [2.6, 1.9, 1.5, 1.2, 1.0, 0.9, 0.8, 0.8]


def word_time(line, sub, nth=0, after=False):
    """sub 在这句旁白里被念到的时刻（相对场景起点，秒）。依据 TTS 返回的词边界。"""
    text = line['text']
    idx = -1
    for _ in range(nth + 1):
        idx = text.find(sub, idx + 1)
    if idx < 0:
        raise KeyError(f'{sub!r} not in {text!r}')
    if after:
        idx += len(sub) - 1
    best = None
    for w in line.get('words', []):
        a, b = w['i'], w['i'] + len(w['text'])
        if a <= idx < b:
            frac = (idx - a) / max(1, b - a)
            return line['start'] + w['t'] + frac * w['d'] + (w['d'] / max(1, b - a) if after else 0)
        if a <= idx:
            best = w
    if best is not None:
        return line['start'] + best['t'] + best['d']
    return line['start'] + line['dur'] * idx / max(1, len(text))


def token_split_time(scene):
    return word_time(scene['lines'][1], '切成')
