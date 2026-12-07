"""Optional teaching interaction within existing turns; no added calls or tools."""
from __future__ import annotations

import re

from app.agents.concise_policy import use_concise_mode
from app.agents.learning_delivery import forbid_new_exercises, hint_only


def interaction_mode(question: str, *, style: str = 'auto') -> str:
    text = question or ''
    if use_concise_mode(text, style) or re.search(
        r'(?:不要|不用|不必|无需|不需要|别|停止).{0,6}(?:追问|反问|提问|问我|互动)|'
        r'只(?:要|给)(?:最终)?(?:答案|结果|结论)|直接(?:回答|给答案)', text
    ):
        return 'essential_only'
    if hint_only(text) or style == 'hint_first':
        return 'hint'
    if re.search(r'没(?:听|看)?懂|不理解|不明白|卡在|不会做|总(?:是)?错|哪里错|为什么错', text):
        return 'diagnose'
    return 'adaptive'


def interaction_guidance(question: str, *, style: str = 'auto') -> str:
    mode = interaction_mode(question, style=style)
    common = (
        '## 按需教学互动\n'
        '本轮所有智能体合计最多一个面向用户的主要追问；多个可独立作答的小问也算多个，不能打包成问卷。'
        '这不限制用户原本要求的多道题、题干中的问题或必要推导。'
        '先交付当前请求的核心答案及全部必需产物，再按实际帮助决定是否追问；'
        '只有缺少会改变结论的必要条件时才先澄清，不能拿教学追问代替回答。'
        '主答负责提出互动问题；核验者不要另起追问，无实质纠错或新证据时WAIT且content为空。'
        '最终整合只保留一个有用问题，不逐人重复，也不新增第二个问题。'
        '先看公开讨论记录和当前输入：用户已回答上一问时先利用该反馈，针对其思路解释或纠错，'
        '不要从头重复讲解或再次索取已知信息。用户跳过上一问或换话题时跟随当前请求，不催答。'
        '上下文中用户已要求不追问、不要答案或只要提示时继续遵守，直到用户明确改变要求。'
        '用户说不知道时先降低难度或给一个提示，不原样再问；不能凭一次回答判定已掌握或写入学情。'
        '追问须紧扣当前知识点、原题或教学目标，简短且能直接回答；'
        '不要泛问“懂了吗”“还有问题吗”“需要解释吗”，不为增加互动而提问。'
        '不得承诺自动提醒、持续监测等未支持能力，不因追问自动调用工具或开启新的任务。'
        '来源不足、工具失败或权限受限时说明边界，不用追问掩盖失败；不编造题目、来源或学生情况。'
    )
    instructions = {
        'essential_only': '用户要求直接回答或不追问：交付后结束，只允许确实影响答案的必要澄清。',
        'hint': '用户只要提示：围绕原题给一个方向，确有帮助时问一个引导性问题；不泄露答案或完整推导。',
        'diagnose': '用户表达困惑或做错：先回应当前困难并给必要解释；难点仍不清楚时用一个具体问题定位，'
                    '例如询问卡在概念还是计算。已有错误步骤时针对该步骤，不再泛问哪里不会。',
        'adaptive': '需要检查理解时，可围绕刚解释的概念问一个短问题；学生做题时可询问原题某一步的理由；'
                    '教师备课时可询问一个会影响方案的教学目标或课堂限制。'
                    '已有信息足够、简单事实查询或纯翻译计算时可直接结束。'
                    '任务完成后仅在有帮助时给一个可执行选择，例如看已有例子或原题推导；不强制每轮提问。',
    }
    if forbid_new_exercises(question):
        common += '本轮禁止新练习：不另出检查题；允许的引导仅针对原题和原有步骤。'
    else:
        common += '概念检查只能基于本轮已经解释且有依据的内容，不引入新数值情境；新练习仍遵守原有出题工具与来源约束。'
    return common + instructions[mode]
