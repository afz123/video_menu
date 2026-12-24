#!/usr/bin/env python3
"""Держит memory/ в согласии с кодом.

  scripts/memory_sync.py           обновляет memory/api.md и memory/ui-flags.md
  scripts/memory_sync.py --check   ничего не пишет; код 1, если память отстала от кода

Читает исходники, приложение и базу не запускает.
"""
import ast
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MEMORY = ROOT / "memory"
API = ROOT / "backend/app/api/v1"
NOTE = "Файл собирает `scripts/memory_sync.py`. Руками не править.\n"
METHODS = {"get", "post", "put", "patch", "delete"}

# Страница памяти → код, который она описывает. Код изменился, а страница нет — напоминаем в проверке.
WATCHED = {
    "modules.md": ["backend/app/core/licensing.py", "frontend/src/context/ModuleContext.jsx"],
    "links.md": ["backend/app/services/operations/orders.py", "backend/app/services/operations/stock.py",
                 "backend/app/services/operations/kitchen.py", "backend/app/services/operations/delivery.py"],
    "money.md": ["backend/app/services/operations/analytics.py", "backend/app/services/operations/overview.py",
                 "backend/app/api/v1/backoffice/finance.py", "backend/app/services/operations/team.py"],
    "journeys.md": ["frontend/src/features/mobile_menu", "frontend/src/features/kiosk", "frontend/src/features/kds",
                    "frontend/src/features/backoffice/PosPanel.jsx"],
    "admin-ui.md": ["frontend/src/features/admin"],
}


def parse(path):
    return ast.parse(path.read_text(encoding="utf-8"))


def text(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def called(node):
    return getattr(node.func, "id", getattr(node.func, "attr", "")) if isinstance(node, ast.Call) else ""


def modules():
    """Ключи модулей по имени константы ModuleAccess."""
    cls = next(n for n in parse(ROOT / "backend/app/core/licensing.py").body
               if isinstance(n, ast.ClassDef) and n.name == "ModuleAccess")
    return {n.targets[0].id: text(n.value) for n in cls.body if isinstance(n, ast.Assign)}


def module_key(node, keys):
    return keys.get(node.attr, "") if isinstance(node, ast.Attribute) else text(node) or ""


def routes():
    """(раздел, метод, путь, описание, модуль, право) каждого адреса API."""
    keys, out = modules(), []
    for path in sorted(API.rglob("*.py")):
        tree = parse(path)
        prefix, tag, grants = None, path.stem, {}
        for node in tree.body:
            if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
                continue
            if called(node.value) == "APIRouter":
                for kw in node.value.keywords:
                    if kw.arg == "prefix":
                        prefix = text(kw.value)
                    elif kw.arg == "tags":
                        tag = text(kw.value.elts[0])
            elif called(node.value) == "access":
                args = node.value.args
                grants[node.targets[0].id] = (module_key(args[0], keys), " или ".join(text(a) for a in args[1:]))
        base = "/api/v1" + ("/backoffice/{slug}" if path.parent.name == "backoffice" else "") + (prefix or "")
        for fn in tree.body:
            if not isinstance(fn, (ast.AsyncFunctionDef, ast.FunctionDef)):
                continue
            heads = [d for d in fn.decorator_list if isinstance(d, ast.Call) and called(d) in METHODS and d.args]
            if not heads:
                continue
            module, right = "", ""
            for default in [*fn.args.defaults, *fn.args.kw_defaults]:
                if called(default) == "Depends" and default.args and isinstance(default.args[0], ast.Name):
                    name = default.args[0].id
                    if name in grants:
                        module, right = grants[name]
                    elif name != "get_db" and not right:
                        right = "вход сотрудника"
            for node in ast.walk(fn):
                if called(node) == "require_module" and len(node.args) > 1:
                    found = module_key(node.args[1], keys)
                    if found and found not in module.split(", "):
                        module = ", ".join(filter(None, [module, found]))
                elif called(node) == "check_permission" and len(node.args) > 1 and text(node.args[1]):
                    right = text(node.args[1])
            about = (ast.get_docstring(fn) or "").strip().split("\n")[0].replace("|", "/") or f"`{fn.name}`"
            for head in heads:
                out.append((tag, called(head).upper(), base + (text(head.args[0]) or ""), about, module, right))
    return out


def api_page():
    rows = routes()
    lines = ["# API", "", NOTE,
             f"Всего адресов: {len(rows)}. «Модуль» — лицензия, без которой ответ `403`. "
             "«Право» — что проверяет сервер у сотрудника; у управляющего есть все права, кроме смены тарифа. "
             "Право не указано — обычно адрес вызывает меню гостя, уличный экран или форма входа.", ""]
    for tag in dict.fromkeys(r[0] for r in rows):
        lines += [f"## {tag}", "", "| Метод | Адрес | Что делает | Модуль | Право |", "|---|---|---|---|---|"]
        lines += [f"| {m} | `{p}` | {a} | {mod} | {r} |" for t, m, p, a, mod, r in rows if t == tag] + [""]
    return "\n".join(lines).rstrip() + "\n"


def ui_config():
    """{секция: [(флаг, значение, комментарий)]} из DEFAULT_UI_CONFIG."""
    source = (ROOT / "backend/app/core/config.py").read_text(encoding="utf-8")
    node = next(n for n in ast.parse(source).body
                if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "DEFAULT_UI_CONFIG")
    source_lines, out = source.splitlines(), {}
    for section, flags in zip(node.value.keys, node.value.values):
        out[text(section)] = []
        for key, value in zip(flags.keys, flags.values):
            comment = re.search(r"#\s*(.+)$", source_lines[key.lineno - 1])
            shown = {True: "включено", False: "выключено"}.get(getattr(value, "value", None)) \
                if isinstance(getattr(value, "value", None), bool) else ast.unparse(value)
            out[text(section)].append((text(key), shown, comment.group(1).replace("|", "/") if comment else ""))
    return out


def flags_page():
    lines = ["# Флаги интерфейса", "", NOTE,
             "Значения по умолчанию из `DEFAULT_UI_CONFIG`. Ресторан меняет их на странице «Конструктор интерфейса». "
             "Отсутствующий флаг означает «включено».", ""]
    for section, flags in ui_config().items():
        lines += [f"## {section}", "", "| Флаг | По умолчанию | Что это |", "|---|---|---|"]
        lines += [f"| `{k}` | {v} | {c} |" for k, v, c in flags] + [""]
    return "\n".join(lines).rstrip() + "\n"


def admin_tabs():
    source = (ROOT / "frontend/src/features/admin/navigation.js").read_text(encoding="utf-8")
    return re.findall(r"'(\w+)'", " ".join(re.findall(r"tabs: \[([^\]]*)\]", source)))


def problems():
    found = []
    pages = {p.name: p.read_text(encoding="utf-8") for p in sorted(MEMORY.glob("*.md"))}
    for name, expected in (("api.md", api_page()), ("ui-flags.md", flags_page())):
        if pages.get(name) != expected:
            found.append(f"memory/{name} отстал от кода. Запустите scripts/memory_sync.py")
    for page, names, what in (("modules.md", modules().values(), "модуль"),
                              ("admin-ui.md", admin_tabs(), "страница админки")):
        found += [f"memory/{page}: не описан {what} `{n}`" for n in names if f"`{n}`" not in pages.get(page, "")]
    for name, body in pages.items():
        if name != "README.md" and f"({name})" not in pages.get("README.md", ""):
            found.append(f"memory/README.md: нет ссылки на {name}")
        for ref in set(re.findall(r"`((?:backend|frontend|scripts|deploy|docs|memory|\.claude)/[^`\s*{}:]+)`", body)):
            if not (ROOT / ref).exists():
                found.append(f"memory/{name}: нет файла {ref}")
    return found


def reminders():
    """Страницы, чей код изменён в этой ветке, а текст нет. Нужна ли правка, решает человек."""
    try:
        diff = subprocess.run(["git", "-C", str(ROOT), "diff", "--name-only", "origin/main...HEAD"],
                              capture_output=True, text=True, timeout=10, check=True).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return []
    return [f"проверьте memory/{page}: менялся {hit}" for page, paths in WATCHED.items() if f"memory/{page}" not in diff
            for hit in [next((f for f in diff for p in paths if f == p or f.startswith(p + "/")), None)] if hit]


def main():
    if "--check" not in sys.argv:
        (MEMORY / "api.md").write_text(api_page(), encoding="utf-8")
        (MEMORY / "ui-flags.md").write_text(flags_page(), encoding="utf-8")
    found = problems()
    print("\n".join(found) if found else f"memory/ совпадает с кодом: passed, адресов API {len(routes())}")
    for line in reminders():
        print("Напоминание:", line)
    return bool(found)


if __name__ == "__main__":
    sys.exit(main())
