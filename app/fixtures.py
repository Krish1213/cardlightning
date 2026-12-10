"""离线示例数据：不依赖任何 AI 服务也能看到完整制卡链路（自检 / 首次体验 / 演示用）。"""
from __future__ import annotations

from typing import Any

SAMPLES: dict[str, dict[str, Any]] = {
    "word": {
        "type": "word",
        "headword": "resilient",
        "senses": [
            {
                "pos": "adj.",
                "meaning": "有韧性的；能迅速恢复的",
                "phonetic": "/rɪˈzɪliənt/",
                "plural": "",
                "examples": [
                    {"en": "Children are often more resilient than adults expect.",
                     "zh": "孩子往往比成年人想象的更有韧性。"},
                    {"en": "The resilient little town rebuilt itself after the flood.",
                     "zh": "这个有韧性的小镇在洪水后重建了自己。"},
                ],
            },
            {
                "pos": "adj.",
                "meaning": "（材料）有弹性的",
                "phonetic": "/rɪˈzɪliənt/",
                "plural": "",
                "examples": [
                    {"en": "The mattress is made of a resilient foam.",
                     "zh": "这张床垫由有弹性的泡沫制成。"},
                ],
            },
        ],
    },
    "phrase": {
        "type": "phrase",
        "headword": "look forward to",
        "senses": [
            {
                "pos": "phr. v.",
                "meaning": "期待；盼望",
                "examples": [
                    {"en": "I look forward to hearing from you.",
                     "zh": "我期待收到你的消息。"},
                    {"en": "She is looking forward to the summer holiday.",
                     "zh": "她正盼望着暑假。"},
                ],
            },
            {
                "pos": "phr. v.",
                "meaning": "（正式）期待与…会面",
                "examples": [
                    {"en": "We look forward to meeting you in person.",
                     "zh": "我们期待与您当面会面。"},
                ],
            },
        ],
    },
    "sentence": {
        "type": "sentence",
        "headword": "The early bird catches the worm.",
        "translation": "早起的鸟儿有虫吃。",
    },
}
