"""Task-shaped presentation instructions; no truncation or extra model calls."""
from __future__ import annotations
import re
import copy
from dataclasses import replace
from app.agents.concise_policy import use_concise_mode
from app.agents.interaction_policy import interaction_guidance


def task_tools(tools, question: str, teaching_context: dict):
    """Constrain presentation schemas using known metadata, without extra lookups.

    Keep the original handlers/permission/executor path. Do not guess an ID or
    replace user/model arguments. Validation errors remain real tool failures.
    """
    from app.agents.learning_delivery import forbid_new_exercises
    result = dict(tools)
    if forbid_new_exercises(question):
        result.pop('exercise_generate', None)
    tool = result.get('course_relation_query')
    if tool:
        course = teaching_context.get('course') or {}
        curriculum = teaching_context.get('curriculum') or {}
        invalid = {course.get('term'), course.get('name'), course.get('curriculum_course_id'),
                   curriculum.get('version_code'), curriculum.get('id')}
        invalid = sorted(str(value) for value in invalid if value and value != course.get('id'))
        parameters = copy.deepcopy(tool.parameters)
        field = parameters.get('properties', {}).get('course_id')
        if field is not None:
            field['description'] = '实际教学课程ID，不是学期、方案版本或培养方案内部实体ID。查询当前绑定课程时省略。'
            if invalid:
                # Preserve any original constraint and only exclude known wrong
                # field values. Other authorized explicit course IDs still work.
                field.setdefault('allOf', []).append({'not': {'enum': invalid}})
        result['course_relation_query'] = replace(tool, parameters=parameters)
    return result

def response_guidance(question: str, *, style: str = 'auto') -> str:
    if use_concise_mode(question, style):
        return (
            '## 简洁回答\n用户问什么就回答什么。通常只需一句；单词释义只给常用词义，'
            '翻译只给译文，计算或换算只给结果及必要单位，判断只给判断及必需的纠正，'
            '定义只给定义，提取只给目标字段，操作只给必要操作。'
            '不主动补充词性、例句、引申义、背景、推导、教学建议或易错点；'
            '不介绍分工、复述共识，不加总结标题，不追问是否需要解释，不邀请其他智能体重复回答。'
            '主答交付答案后用FINISH结束。核验者无实质纠错时用WAIT且content为空，不重复答案或只说“同意”。'
            '需要检索时仍须真实执行工具，'
            '遵守来源和权限限制；不确定就简短说明，缺少决定答案的条件才澄清。'
            '必要的来源、适用条件及错误纠正不能隐去。用户后续要求解释时再展开。'
        )
    detailed = bool(re.search(r'详细|完整|逐步|推导|证明|备课|教案|复习|[一二三四五六七八九十\d]+\s*(?:道|个).{0,8}(?:题|练习)', question))
    mode = ('优先交齐原请求的全部题干、所需答案、步骤或备课产物；按任务分块，不以简短为由省略。'
            if detailed else '根据问题复杂度、上下文和交付要求决定篇幅，不默认简答或固定长篇。先给核心答案，再提供有助于理解的必要解释、依据或例子；用户明确要求简短时再精简。')
    return ('## 表达与互动\n' + mode + '\n'
        '不要重复用户问题、介绍分工、复述已有发言或套用固定四段总结。用户要求详细时按需展开。'
        '最终整合不逐人转述观点、共识或讨论过程；解释深度与问题相称，不重复已有内容。'
        '实际发生且影响结论的错误仍须简短明确纠正；真实的不确定性和必要来源不能隐去。'
        '专业结论只写能支持的内容，不附加未经核验的易错提醒；数学比较给公式和成立条件。'
        '追问按下方教学互动规则决定：允许定位困难、检查理解或明确下一步，但不强制每次提问。'
        '已知上下文不重复询问；只要提示或不要答案时持续遵守。'
        '协作中只补充新证据、具体纠错或必需产物；内容充分时选择FINISH，不重复讲解。'
        + '\n' + interaction_guidance(question, style=style))
