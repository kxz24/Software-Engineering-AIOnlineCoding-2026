"""导出实际生产提示和可阅读的 JSON Schema。"""
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "app.settings")
import django
django.setup()
from agent.assessment import SCORE_GUIDE, PROJECT_PROSE, PROJECT_EDITOR_PROMPT, PROJECT_PROMPT, ACTOR_GUIDE, TIMELINE_GUIDE, ASSESSMENT_PROMPT, EDITOR_PROMPT, OVERVIEW_LIMITS, OVERVIEW_REPAIR_PROMPT
from agent.replay_summary import PROJECT_EDITOR, PROJECT_TURN_PROMPT, PROJECT_REPAIR_PROMPT, CALL_PROMPT, TURN_PROMPT, CALL_REPAIR_PROMPT, TURN_REPAIR_PROMPT

OUTPUT = ROOT / "docs/agent-system/review/contracts"


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for name, text in {"正式判分附加说明.txt": SCORE_GUIDE,
                       "工程题评价系统提示词.txt": TIMELINE_GUIDE + PROJECT_PROMPT,
                       "工程题Qwen评价系统提示词.txt": ACTOR_GUIDE + PROJECT_PROMPT,
                       "工程题评语复核提示词.txt": PROJECT_EDITOR_PROMPT,
                       "工程题评语润色提示词.txt": PROJECT_PROSE,
                       "工程题轮次概述提示词.txt": PROJECT_TURN_PROMPT,
                       "工程题轮次概述校订提示词.txt": PROJECT_EDITOR,
                       "工程题轮次概述重写提示词.txt": PROJECT_REPAIR_PROMPT,
                       "评价系统提示词.txt": TIMELINE_GUIDE + ASSESSMENT_PROMPT,
                       "Qwen评价系统提示词.txt": ACTOR_GUIDE + ASSESSMENT_PROMPT, "评语复核提示词.txt": EDITOR_PROMPT, "总评重写提示词.txt": OVERVIEW_REPAIR_PROMPT,
                       "调用概述提示词.txt": CALL_PROMPT, "轮次概述提示词.txt": TURN_PROMPT,
                       "调用概述重写提示词.txt": CALL_REPAIR_PROMPT, "轮次概述重写提示词.txt": TURN_REPAIR_PROMPT}.items():
        (OUTPUT / name).write_text(text, encoding="utf-8")
    text = {"type": "string"}
    refs = {"type": "array", "items": {"type": "integer", "minimum": 1}, "uniqueItems": True}
    ids = {"type": "array", "items": text}
    point = {"type": "object", "additionalProperties": False,
        "required": ["dimension", "point", "turnRefs", "evidenceIds", "quote"],
        "properties": {**{key: text for key in ("dimension", "point", "quote")},
            "turnRefs": refs, "evidenceIds": ids}}
    properties = {"mode": {"enum": ["normal", "alert"]}, "overview": text,
        "points": {"type": "array", "maxItems": 6, "description": "工程题最多 6 点，其他题型由运行时限制为 4 点", "items": point},
        "alertReason": {"enum": ["", "outsourcing", "evasion"]}, "alertDetail": text,
        "turnRefs": refs, "evidenceIds": ids, "quote": text,
        "facts": {"type": "object", "required": ["broadDelegationTurns", "evasionTurns"],
            "additionalProperties": False, "properties": {"broadDelegationTurns": refs, "evasionTurns": refs}}}
    schema = {"$schema": "https://json-schema.org/draft/2020-12/schema", "title": "系统绑定引用后的考生评价",
        "description": "模型不生成quote，系统按evidenceIds绑定原文；证据存在、轮次对应和文风另由运行时校验。",
        "type": "object", "additionalProperties": False, "required": list(properties), "properties": properties,
        "allOf": [{"if": {"properties": {"mode": {"const": "normal"}}}, "then": {"properties": {
            "overview": {"type": "string", "minLength": OVERVIEW_LIMITS[0], "maxLength": OVERVIEW_LIMITS[1]},
            "points": {"minItems": 1}, "alertReason": {"const": ""}, "alertDetail": {"const": ""}, "quote": {"const": ""},
            "turnRefs": {"maxItems": 0}, "evidenceIds": {"maxItems": 0}}}, "else": {"properties": {
            "overview": {"const": ""}, "points": {"maxItems": 0},
            "alertReason": {"enum": ["outsourcing", "evasion"]}, "alertDetail": {"minLength": 30, "maxLength": 700},
            "turnRefs": {"minItems": 1}, "evidenceIds": {"minItems": 1}}}}]}
    (OUTPUT / "assessment-output.schema.json").write_text(json.dumps(schema, ensure_ascii=False, indent=2), encoding="utf-8")
    source_schema = {"$schema": "https://json-schema.org/draft/2020-12/schema", "type": "object",
        "required": ["schemaVersion", "session", "turns", "evidence", "metrics", "captureIssues", "captureNote", "inputHash"],
        "properties": {"schemaVersion": {"const": 1}, "session": {"type": "object"}, "problem": text, "metrics": {"type": "object"},
            "codeScore": {"type": "object", "required": ["submissionId", "status"],
                "properties": {"submissionId": {"type": "integer"},
                    "status": {"enum": ["pending", "judging", "failed", "review", "judged"]},
                    "score": {"type": "integer"}, "maxScore": {"type": ["integer", "null"]},
                    "verdict": text, "low": {"type": "boolean"}}},
            "turns": {"type": "array", "items": {"type": "object", "required": ["number", "userText", "action", "brief", "expanded", "callEvidenceIds"],
                "properties": {"number": {"type": "integer", "minimum": 1}, **{name: text for name in ("userText", "action", "brief", "expanded")}, "callEvidenceIds": ids}}},
            "evidence": {"type": "array", "items": {"type": "object", "required": ["id", "turn", "actor"],
                "properties": {"id": text, "turn": {"type": ["integer", "null"]}, "actor": text}}},
            "captureIssues": {"type": "array"}, "captureNote": text, "inputHash": {"type": "string", "pattern": "^[a-f0-9]{64}$"}}}
    (OUTPUT / "assessment-input.schema.json").write_text(json.dumps(source_schema, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
