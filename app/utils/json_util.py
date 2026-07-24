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
                return content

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
        return str(content)+"\n"

def format_json_markdown(content,tool_name = "") -> str:
    obj = content

    if isinstance(content, str):
        try:
            obj = ast.literal_eval(content)
        except Exception:
            try:
                obj = json.loads(content)
            except Exception:
                return tool_name+"："+content+"\n"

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
        return tool_name+"："+str(content)+"\n"