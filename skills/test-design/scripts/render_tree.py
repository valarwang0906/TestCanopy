"""将用例数据或上次的用例树生成可交互的会话片段。仅依赖 Python 标准库。"""
import argparse
import html
import hashlib
import json
from pathlib import Path
import re
import sys
import uuid


TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "tree.html"


def read_data(text):
    if text.lstrip().startswith("<"):
        block = re.search(r"<template data-case-tree>(.*?)</template>", text, re.S)
        if not block:
            raise ValueError("Missing case tree data")
        text = html.unescape(block[1])
    return json.loads(text)


def require(value, message):
    if not value:
        raise ValueError(message)


def string(value):
    return isinstance(value, str) and bool(value.strip())


def valid_subset(values, targets):
    return (isinstance(values, list) and bool(values) and all(string(i) and i in targets for i in values)
            and len(set(values)) == len(values))


def verification(data, rows, ids):
    checks = data.get("checks")
    if checks is None:
        # 旧树沿用各用例已有的验证方式，不猜测额外环境。
        groups = {}
        for row in rows:
            groups.setdefault(row.get("method", "按用例步骤验证"), []).append(row["id"])
        checks = [dict(name=k, ids=v, detail="复用已有测试，补齐缺失断言。") for k, v in groups.items()]
    by_name, covered = {}, set()
    require(isinstance(checks, list) and checks, "Expected checks")
    for item in checks:
        require(isinstance(item, dict) and string(item.get("name")) and string(item.get("detail")),
                "Invalid verification check")
        name, targets = item["name"], item.get("ids")
        require(name not in by_name and valid_subset(targets, ids),
                f"Duplicate check or invalid case IDs: {name}")
        rec = item.get("recommended", False)
        require(isinstance(item.get("optional", False), bool)
                and (isinstance(rec, bool) or valid_subset(rec, targets))
                and all(k not in item or string(item[k]) for k in ("level", "method", "blocked")),
                f"Invalid check options: {name}")
        tests = item.get("tests", {})
        require(isinstance(tests, dict) and all(i in targets and string(t) for i,t in tests.items()),
                "Invalid test mapping")
        by_name[name] = targets
        if not item.get("optional"):
            covered.update(targets)
    require(covered == ids, "Every case needs a primary check")
    if "selected" in data:
        picked = data["selected"]
        require(isinstance(picked, list), "Invalid verification selection")
        seen = set()
        for entry in picked:
            name = entry.get("name") if isinstance(entry, dict) else entry
            require(string(name) and name in by_name and name not in seen, "Unknown or repeated selection")
            if isinstance(entry, dict):
                require(valid_subset(entry.get("ids"), by_name[name]), "Invalid selected case IDs")
            seen.add(name)
    return checks


def prepare(data, adjustments=()):
    require(isinstance(data, dict) and string(data.get("root")), "Missing root")
    rows = data.get("cases")
    require(isinstance(rows, list) and rows, "Expected at least one case")
    ids, depths = set(), set()
    for row in rows:
        require(isinstance(row, dict), "Invalid case")
        for key in ("id", "title", "group", "steps", "expect"):
            require(string(row.get(key)), f"Missing {key} in case {row.get('id')}")
        cid = row["id"]
        require(cid not in ids and cid == cid.strip(), f"Duplicate or invalid case ID: {cid}")
        ids.add(cid)
        path = row.get("path")
        require("flow" not in row or string(row["flow"]), "Invalid case flow")
        require(isinstance(path, list) and len(path) in (2, 3) and all(map(string, path)),
                f"Expected behavior, factor and optional leading feature: {cid}")
        depths.add(len(path))
        extra = row.get("also", [])
        require(isinstance(extra, list) and all(isinstance(item, list) and len(item) in (2, 3)
                and all(map(string, item)) for item in extra), f"Invalid extra factor: {cid}")
        for key in ("pre", "method", "actual", "status", "evidence", "value"):
            require(key not in row or string(row[key]), f"Invalid {key}: {cid}")
    require(len(depths) == 1, "Use the same path depth within a tree")
    require("focus" not in data or data["focus"] in ids, "Unknown focus case")
    require("scope" not in data or string(data["scope"]), "Invalid scope")
    notes = data.get("notes", {})
    require(isinstance(notes, dict) and all(map(string, notes.values())), "Invalid notes")

    # 从原始用例和调整记录重建范围，恢复时不重排用例或清除验证证据。
    removed = {}
    for changes in (data.get("cuts", []), adjustments):
        require(isinstance(changes, (list, tuple)), "Expected an array of adjustments")
        touched = set()
        for change in changes:
            require(isinstance(change, dict), "Invalid adjustment")
            targets, reason = change.get("ids"), change.get("reason")
            restore = change.get("kind") == "恢复"
            require(restore or string(reason), "Missing reason for pruning")
            require(isinstance(targets, list) and targets, "Empty adjustment")
            for cid in targets:
                require(string(cid) and cid in ids and cid not in touched,
                        f"Unknown or repeated adjustment ID: {cid}")
                touched.add(cid)
                if restore:
                    removed.pop(cid, None)
                else:
                    removed[cid] = reason.strip()
    grouped = {}
    for cid, reason in removed.items():
        grouped.setdefault(reason, []).append(cid)
    checks = verification(data, rows, ids)
    for field in ("results", "history"):
        records = data.get(field, [])
        require(isinstance(records, list), "Expected result array")
        pairs = set()
        for record in records:
            require(isinstance(record, dict) and string(record.get("id")) and string(record.get("check"))
                    and record.get("status") in ("pass","fail","skip","blocked")
                    and string(record.get("evidence")), "Invalid result record")
            pair = record["id"], record["check"]
            require(pair not in pairs and pair[0] in ids and (field == "history" or any(
                pair[0] in c["ids"] and c["name"] == pair[1] for c in checks)), "Unknown or duplicate result")
            pairs.add(pair)
    # 回填结果不改变原树的选择范围。
    design = [{k: v for k, v in row.items() if k not in ("status", "evidence", "actual")} for row in rows]
    signature = json.dumps([data["root"], data.get("scope"), design, checks], sort_keys=True)
    version = hashlib.sha256(signature.encode()).hexdigest()[:24]
    allowed = ("root","scope","cases","focus","notes","selected","results","history","changes")
    return {**{k: data[k] for k in allowed if k in data}, "checks": checks, "version": version,
            "cuts": [dict(ids=targets, reason=reason) for reason, targets in grouped.items()]}


def restore_selection(data, selection):
    require(isinstance(selection, dict) and selection.get("version") == data["version"],
            "Selection belongs to a different tree")
    require(isinstance(selection.get("cuts"), list) and isinstance(selection.get("selected"), list),
            "Incomplete selection")
    return prepare(dict(data, cuts=selection["cuts"], selected=selection["selected"]))


def translations(lang, path=None):
    require(re.fullmatch(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*", lang), "Invalid language tag")
    if lang == "zh" and not path:
        return {}
    base = json.loads(TEMPLATE.with_name("en.json").read_text(encoding="utf-8"))
    if not path:
        require(lang == "en", "Provide --labels for this language")
        return base
    labels = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(labels, dict) and labels.keys() == base.keys()
            and all(string(v) and "CASE_TREE_DATA" not in v for v in labels.values()),
            "Expected translated values for all en.json keys")
    return labels


def render(data, lang="zh", standalone=False, labels=None):
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    source = TEMPLATE.read_text(encoding="utf-8")
    if labels is None:
        labels = translations(lang)
    if labels:
        pattern = re.compile("|".join(map(re.escape, sorted(labels, key=len, reverse=True))))
        markup, script = source.split("<script>", 1)
        # 文案分别进入 HTML 和单引号脚本字符串，翻译结果只替换一次。
        def js_label(match):
            text = json.dumps(labels[match[0]])[1:-1]
            return text.replace("'", r"\u0027").replace("<", r"\u003c")
        source = (pattern.sub(lambda m: html.escape(labels[m[0]]), markup)
                  + "<script>" + pattern.sub(js_label, script))
    if standalone:
        css = TEMPLATE.with_name("standalone.css").read_text(encoding="utf-8")
        source = (f'<!doctype html><html lang="{html.escape(lang)}" dir="auto"><meta charset="utf-8">'
                  '<meta name="viewport" content="width=device-width,initial-scale=1">'
                  '<title>TestCanopy</title><style>' + css + '</style><body>' + source + '</body></html>')
    # 先替换模板标识，再填入转义过的纯数据。用例中的代码和特殊字符不参与执行。
    result = source.replace("case-tree-uid", "tree-" + uuid.uuid4().hex[:12])
    result = result.replace("CASE_TREE_DATA", html.escape(payload, quote=False))
    require(len(result.encode("utf-8")) < 1_000_000, "Split this tree by feature before rendering")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="JSON, an earlier fragment, or - for stdin")
    parser.add_argument("output", type=Path)
    parser.add_argument("--adjust", action="store_true", help="Read scope decisions from stdin")
    parser.add_argument("--format", choices=["fragment","html","json","md"], default="fragment")
    parser.add_argument("--lang", default="zh")
    parser.add_argument("--labels", type=Path, help="Translated copy of assets/en.json")
    prior = parser.add_mutually_exclusive_group()
    prior.add_argument("--selection", type=Path)
    prior.add_argument("--previous", type=Path)
    results = parser.add_mutually_exclusive_group()
    results.add_argument("--results", type=Path)
    results.add_argument("--junit", type=Path)
    args = parser.parse_args()
    if args.previous or args.junit or args.format == "md":
        if __package__:
            from . import reports
        else:
            import reports
    if args.adjust and args.source == "-":
        parser.error("Supply an input file when using --adjust")
    try:
        text = sys.stdin.read() if args.source == "-" else Path(args.source).read_text(encoding="utf-8")
        data = prepare(read_data(text))
        if args.selection:
            data = restore_selection(data, json.loads(args.selection.read_text(encoding="utf-8")))
        if args.previous:
            old = prepare(read_data(args.previous.read_text(encoding="utf-8")))
            reports.carry(data, old)
        if args.results:
            data["results"] = json.loads(args.results.read_text(encoding="utf-8"))
        if args.junit:
            data["results"] = reports.junit(args.junit, data)
        if args.previous or args.results or args.junit or args.adjust:
            data = prepare(data, json.load(sys.stdin) if args.adjust else [])
        labels = translations(args.lang, args.labels)
        if args.format == "json":
            result = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        elif args.format == "md":
            result = reports.markdown(data, labels)
        else:
            result = render(data, args.lang, args.format == "html", labels)
        with args.output.open("x", encoding="utf-8") as out:
            out.write(result)
    except (ValueError, OSError, TypeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
