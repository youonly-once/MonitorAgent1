import ast
import json


def format_json(content) -> str:
    obj = content

    if isinstance(content, str):
        try:
            obj = ast.literal_eval(content)
        except Exception:
            try:
                obj = json.loads(content)
            except Exception:
                return "\n```json\n"+content+"\n```\n"

    try:
        return (
            "\n```json\n"
            +json.dumps(
                obj,
                ensure_ascii=False,
                indent=4
            )
            + "\n```\n"
        )

    except (TypeError, ValueError):
        return "\n```json\n"+str(content)+"\n```\n"

def format_json_markdown(content,tool_name = "") -> str:
    obj = content

    if isinstance(content, str):
        try:
            obj = ast.literal_eval(content)
        except Exception:
            try:
                obj = json.loads(content)
            except Exception:
                return "\n```json\n"+tool_name+"："+content+"\n```\n"

    try:
        return (
            "\n```json\n"
        +"//"+tool_name+"\n"
            + json.dumps(
                obj,
                ensure_ascii=False,
                indent=4
            )
            + "\n```\n"
        )

    except (TypeError, ValueError):
        return "\n```json\n" + tool_name + "：" + str(content) + "\n```\n"
