"""Conservative, local routing for direct questions; never alters tool permissions."""
from __future__ import annotations

import re
import unicodedata


def is_standalone_arithmetic(question: str) -> bool:
    text = unicodedata.normalize('NFKC', question or '').strip()
    return bool(len(text) <= 120
                and re.fullmatch(r'[\s\d.+\-*/×÷=?()]+', text)
                and re.search(r'\d', text) and re.search(r'[+\-*/×÷]', text))


_EXPANDED = re.compile(
    r'详细|展开|举例|例句|例子|解释|讲解|详解|为什么|为何|推导|证明|逐步|步骤|分析|比较|区别|联系|'
    r'分别|讨论|协作|辩论|备课|教案|复习|练习|出题|科研|方案|先修|学情|'
    r'制定|规划|设计|实现|生成|安排|诊断|汇总|综述|评估|论证|'
    r'只.{0,5}提示|不要.{0,5}答案|不含答案|不要.{0,5}解答|只.{0,5}思路|'
    r'然后|并且|同时|再帮|以及|;|；|\n|'
    r'[,，].*(?:给|再|并|还|做|求|算|要|安排|如何|怎么|是否|什么)|'
    r'[一二三四五六七八九十\d]+\s*(?:道题|道练习)'
)


def concise_kind(question: str) -> str | None:
    """Recognize a single direct request; an expansion or hint request takes priority.

    This classifies the request, not the number of speakers, truth or whether
    retrieval is needed. Ambiguous facts still require evidence or clarification.
    """
    text = unicodedata.normalize('NFKC', question or '').strip()
    if not text or len(text) > 240 or _EXPANDED.search(text):
        return None
    if is_standalone_arithmetic(text):
        return 'calculation'
    text = re.sub(r'^(?:请问|请|帮我|麻烦)(?:一下)?\s*', '', text)
    text = text.rstrip(' ?!。!')
    patterns = (
        ('meaning', r'.{1,60}(?:是什么意思|什么意思|的意思是什么|怎么读|如何读|的读音是什么)'),
        ('translation', r'.{1,100}(?:用.{1,8}语怎么说|用英语怎么说|用中文怎么说|的中文是什么|的英文是什么|中文叫什么|的中文名是什么)'),
        ('translation', r'(?:翻译(?:一下)?|译成中文|译成英文|翻译成中文|翻译成英文)[:：\s]?.{1,140}'),
        ('calculation', r'(?:计算|算一下)?\s*[\d\s.+\-*/×÷()]+(?:等于多少|是多少|等于几)'),
        ('conversion', r'\d+(?:\.\d+)?\s*[^,，?？]{1,12}(?:等于多少|是多少|等于几|换算成|换成)[^,，?？]{1,12}'),
        ('abbreviation', r'.{1,60}(?:的全称是什么|全称是什么|的全称|全称|是什么的缩写)'),
        ('definition', r'(?:什么是|何谓).{1,60}'),
        ('definition', r'.{1,60}(?:是什么|的定义|如何定义|的定义是什么)'),
        ('fact', r'.{1,60}(?:是谁|在哪里|在哪|是哪天|是哪一年|是哪年|是哪国|是哪个国家|有多少|有几个|是多少|叫什么|的化学式)'),
        ('judgment', r'.{1,80}(?:吗|对不对|是否正确|对吗|是否成立)'),
        ('correction', r'(?:纠正|改正|更正|纠错|修改语法|检查语法|检查拼写|纠正拼写)[:：\s]?.{1,100}'),
        ('extraction', r'.{1,120}(?:截止日期|日期|时间|姓名|名字|金额|地点|电话|邮箱)(?:是(?:哪天|什么时候|谁|多少|什么)|是多少|是什么|在哪)'),
        ('extraction', r'(?:提取|找出|告诉我).{1,140}(?:日期|时间|姓名|名字|金额|地点|电话|邮箱)'),
        ('operation', r'(?:怎么|如何)(?:换行|复制|粘贴|撤销|保存|下载|上传|打开|关闭|新建|删除|登录|退出|修改密码|切换语言).{0,25}'),
    )
    for kind, pattern in patterns:
        if re.fullmatch(pattern, text, flags=re.IGNORECASE):
            return kind
    return None


def use_concise_mode(question: str, style: str = 'auto') -> bool:
    # Brevity is opt-in; recognizing a simple task does not impose short output.
    text = re.sub(r'简短|简洁|精简|简要|只给结论|只要结论|一句话|不要展开', '', question or '')
    text = re.sub(r'^(?:请)?(?:回答)?[:：\s]*', '', text)
    return (style in {'auto', 'full_answer'}
            and bool(re.search(r'简短|简洁|精简|简要|只给结论|只要结论|一句话|不要展开', question or ''))
            and concise_kind(text) is not None)
