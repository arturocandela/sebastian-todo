"""Generate patched Todo server source; never writes to the private installation."""
import ast
import sys
from pathlib import Path

ANCHOR = "def serve():"
OLD = ("for tool in (todo_list, todo_add, todo_complete, todo_update):\n"
       "        server.tool()(tool)")
NEW = (OLD + "\n    from mcp.types import ToolAnnotations\n"
       "    for tool in (todo_projects, todo_contexts, todo_project_summary):\n"
       "        server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))(tool)")
BIND = ("from projectes import bind as bind_projects\n"
        "todo_projects, todo_contexts, todo_project_summary = bind_projects(todo_list)\n\n\n")


def patch_source(source):
    tree = ast.parse(source)
    functions = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    if not {"todo_list", "todo_add", "todo_complete", "todo_update", "serve"} <= functions:
        raise ValueError("No s'han trobat les quatre ferramentes originals.")
    if any(n in source for n in ("bind_projects", "todo_projects", "todo_contexts", "todo_project_summary")):
        raise ValueError("El servidor ja conté l'ampliació o una versió incompatible.")
    if source.count(ANCHOR) != 1 or source.count(OLD) != 1:
        raise ValueError("Estructura privada diferent: no s'ha modificat res.")
    result = source.replace(ANCHOR, BIND + ANCHOR, 1).replace(OLD, NEW, 1)
    ast.parse(result)
    return result


if __name__ == "__main__":
    try:
        if len(sys.argv) != 2:
            raise ValueError("Indica la ruta de sebastian.py.")
        sys.stdout.write(patch_source(Path(sys.argv[1]).read_text(encoding="utf-8")))
    except (OSError, ValueError, SyntaxError) as exc:
        sys.exit(str(exc))
