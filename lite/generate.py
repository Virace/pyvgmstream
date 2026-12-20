"""在 Lite 构建目录中按上游的 C 语法节点选取注册项和分派分支。"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys
from collections.abc import Iterator

from tree_sitter import Language, Node, Parser
import tree_sitter_c

HERE = Path(__file__).resolve().parent
PARSER = Parser(Language(tree_sitter_c.language()))
DISABLED_CONDITIONS = {
    b"#ifdef VGM_USE_" + name
    for name in (b"ATRAC9", b"CELT", b"FDKAAC", b"FFMPEG", b"G719", b"G7221", b"MPEG", b"SPEEX")
}


def _walk(node: Node, kind: str) -> Iterator[Node]:
    """按源码顺序枚举节点，保留原始字节偏移。"""
    if node.type == kind:
        yield node
    for child in node.named_children:
        yield from _walk(child, kind)


def _one(nodes: list[Node], name: str) -> Node:
    if len(nodes) != 1:
        raise ValueError(f"{name}: expected one match, found {len(nodes)}")
    return nodes[0]


def _active_source(data: bytes) -> bytes:
    """只展开当前分派文件使用的开关。未知条件不假设为假，交给维护者复核。"""
    output = []
    enabled = [True]
    for number, line in enumerate(data.splitlines(keepends=True), 1):
        directive = line.strip()
        if directive == b"#ifdef VGM_USE_VORBIS":
            enabled.append(True)
        elif directive in DISABLED_CONDITIONS:
            enabled.append(False)
        elif directive in (b"#if 0", b"#if defined(VGM_USE_MP4V2) && defined(VGM_USE_FDKAAC)"):
            enabled.append(False)
        elif directive == b"#endif" and len(enabled) > 1:
            enabled.pop()
        elif re.match(rb"#\s*(if|el|endif)", directive):
            raise ValueError(f"line {number}: unknown directive {directive!r}")
        elif all(enabled):
            output.append(line)
    if len(enabled) != 1:
        raise ValueError("unclosed conditional")
    return b"".join(output)


def _parse(data: bytes) -> Node:
    root = PARSER.parse(data).root_node
    if root.has_error:
        error = next(_walk(root, "ERROR"), root)
        raise ValueError(f"C syntax error at {error.start_point}: {error.text[:100]!r}")
    return root


def _initializer(root: Node, name: str) -> Node:
    """查找具有完整定义且不为空的数组。"""
    matches = [
        n for n in _walk(root, "init_declarator")
        if n.child_by_field_name("declarator").text == f"{name}[]".encode()
    ]
    array = _one(matches, name).child_by_field_name("value")
    if not array or array.type != "initializer_list" or not array.named_children:
        raise ValueError(f"{name}: missing initializer")
    return array


def _array(root: Node, name: str, required: list[str]) -> tuple[Node, bytes]:
    """按名称筛选函数或描述表，保持上游相对顺序及字段文本。"""
    array = _initializer(root, name)
    selected = []
    found = []
    for entry in array.named_children:
        if entry.type == "comment":
            continue
        key = entry.named_children[0] if entry.type == "initializer_list" else entry
        if key.type != "identifier":
            raise ValueError(f"{name}: unexpected entry at {entry.start_point}")
        identifier = key.text.decode()
        if identifier in required:
            found.append(identifier)
            selected.append(b"    " + entry.text + b",\n")
    if not required or sorted(found) != sorted(set(required)) or len(required) != len(found):
        raise ValueError(f"{name}: expected {required}, found {found}")
    return array, b"{\n" + b"".join(selected) + b"}"


def _function(root: Node, name: str) -> Node:
    """按函数声明符定位定义，拒绝同名多处或仅有原型。"""
    matches = []
    for function in _walk(root, "function_definition"):
        declarator = function.child_by_field_name("declarator")
        while declarator.type != "identifier":
            declarator = declarator.child_by_field_name("declarator")
            if declarator is None:
                raise ValueError(f"unsupported declarator at {function.start_point}")
        if declarator.text.decode() == name:
            matches.append(function)
    return _one(matches, name)


def _compact(node: Node) -> str:
    return b"".join(node.text.split()).decode()


def _dispatch(function: Node, expression: str, keep: tuple[str, ...]) -> tuple[Node, bytes]:
    """筛选一个 switch 的直接标签，连续标签共享的语句体只保留一次。"""
    switches = [
        s for s in _walk(function, "switch_statement")
        if _compact(s.child_by_field_name("condition")) == f"({expression})"
    ]
    body = _one(switches, expression).child_by_field_name("body")
    required = {*keep, "default"}
    found = set()
    groups = []
    labels = []
    for case in body.named_children:
        if case.type == "comment":
            continue
        if case.type != "case_statement":
            raise ValueError(f"{expression}: unexpected statement at {case.start_point}")
        value = case.child_by_field_name("value")
        key = value.text.decode() if value else "default"
        if key in found:
            raise ValueError(f"{expression}: duplicate case {key}")
        found.add(key)
        colon = _one([c for c in case.children if c.type == ":"], key)
        if key in required:
            labels.append(case.text[:colon.end_byte - case.start_byte])
        statements = [s for s in case.named_children if s != value and s.type != "comment"]
        if not statements:
            continue
        # 非空语句体若落入下一个分支，单独搬移会改变控制流，必须停止。
        last = statements[-1]
        if last.type == "compound_statement":
            inner = [s for s in last.named_children if s.type != "comment"]
            if inner:
                last = inner[-1]
        if last.type not in ("break_statement", "return_statement", "goto_statement"):
            raise ValueError(f"{expression}: ambiguous fallthrough at {case.start_point}")
        if labels:
            tail = case.text[colon.end_byte - case.start_byte:]
            groups.append(b"\n        ".join(labels) + tail)
            labels = []
    if labels or not required <= found:
        raise ValueError(f"{expression}: missing {required - found} or incomplete labels {labels}")
    return body, b"{\n        " + b"\n        ".join(groups) + b"\n    }"


def _prune_guards(function: Node, field: str, enabled: list[str]) -> list[tuple[Node, bytes]]:
    """只移除明确绑定到禁用编码或布局的独立 if，不移除公共处理和 else。"""
    edits = []
    for node in function.child_by_field_name("body").named_children:
        if node.type != "if_statement":
            continue
        condition = _compact(node.child_by_field_name("condition"))
        if field not in condition:
            continue
        terms = condition[1:-1].split("||")
        matches = [re.fullmatch(rf"vgmstream->{field}==(\w+)", term) for term in terms]
        if not all(matches) or node.child_by_field_name("alternative"):
            raise ValueError(f"ambiguous guard {condition} at {node.start_point}")
        names = {m[1] for m in matches}
        if names.isdisjoint(enabled):
            edits.append((node, b""))
    if not edits:
        raise ValueError(f"missing {field} guards at {function.start_point}")
    return edits


def _reject_xma(root: Node) -> list[tuple[Node, bytes]]:
    """XMA 头在 Wwise 主分派前已解析，未编译 XMA 时沿用解析失败路径。"""
    parse = _function(root, "parse_wwise")
    edits = []
    for condition, helper in (
        ("(ww->xma2_offset)", b"xma2_parse_xma2_chunk"),
        ("(ww->format==0x0166)", b"xma2_parse_fmt_chunk_extra"),
    ):
        guards = [n for n in _walk(parse, "if_statement")
                  if _compact(n.child_by_field_name("condition")) == condition]
        branch = _one(guards, condition).child_by_field_name("consequence")
        calls = [c.child_by_field_name("function").text for c in _walk(branch, "call_expression")]
        if calls != [helper]:
            raise ValueError(f"unexpected XMA parsing calls at {branch.start_point}: {calls}")
        edits.append((branch, b"{ return false; }"))
    return edits


def _open_stream(data: bytes) -> bytes:
    """只对非分块布局省去首次块更新及 EA-MT 刷新；上游移除这两个调用后撤销。"""
    before = b"""    /* init first block for blocked layout (if not blocked this will do nothing) */
    block_update(start_offset, vgmstream);

    /* EA-MT decoder is a bit finicky and needs this when channel offsets change */
    if (vgmstream->coding_type == coding_EA_MT) {
        flush_ea_mt(vgmstream);
    }

    return true;

fail:"""
    after = b"""    if (vgmstream->layout_type != layout_none && vgmstream->layout_type != layout_interleave)
        goto fail;

    return true;

fail:"""
    # 文件其他函数中有由 #if 0 隔开的 else if，只要求被修改的函数能完整解析。
    function = _function(PARSER.parse(data).root_node, "vgmstream_open_stream_bf")
    if function.has_error or function.text.count(before) != 1:
        raise ValueError("vgmstream_open_stream_bf: block_update/EA-MT context mismatch")
    replacement = function.text.replace(before, after)
    _parse(replacement)
    return data[:function.start_byte] + replacement + data[function.end_byte:]


def _indexed_seek(root: Node) -> tuple[Node, bytes]:
    """在上游准备逐帧丢弃之前尝试定位，保留原有重置、循环和播放状态处理。"""
    function = _function(root, "seek_force_render")
    body = function.child_by_field_name("body")
    statements = [node for node in body.named_children if node.type != "comment"]
    if (
        _compact(function.child_by_field_name("declarator")) != "seek_force_render(VGMSTREAM*vgmstream,intsamples)"
        or len(statements) < 2
        or _compact(statements[0]) != "if(!samples)return;"
        or _compact(statements[1]) != "vgmstream_state_t*state=vgmstream->state;"
    ):
        raise ValueError(f"seek_force_render: unexpected discard path at {function.start_point}")
    guard = statements[0]
    offset = guard.end_byte - function.start_byte
    return function, (
        b'#include "indexed_seek.h"\n'
        + function.text[:offset]
        + b"\n    if (try_indexed_seek(vgmstream, samples)) return;"
        + function.text[offset:]
    )


PCM = ("coding_PCM16LE", "coding_PCM16BE")
VORBIS = ("coding_OGG_VORBIS", "coding_VORBIS_custom")
SWITCHES = {
    "base/codec_info.c": [("codec_get_info", "v->coding_type", VORBIS)],
    "base/decode.c": [
        ("decode_get_samples_per_frame", "vgmstream->coding_type", PCM),
        ("decode_get_frame_size", "vgmstream->coding_type", PCM),
        ("decode_vgmstream", "vgmstream->coding_type", PCM),
    ],
    "base/render.c": [("render_layout", "vgmstream->layout_type", ("layout_none", "layout_interleave"))],
    "meta/wwise.c": [("init_vgmstream_wwise_bnk", "ww.codec", ("PCM", "VORBIS"))],
    "coding/vorbis_custom_decoder.c": [
        ("init_vorbis_custom", "data->type", ("VORBIS_WWISE",)),
        ("read_packet", "data->type", ("VORBIS_WWISE",)),
    ],
}
GUARDS = {
    "base/decode.c": ("coding_type", ["decode_free", "decode_seek", "decode_reset"]),
    "base/info.c": ("coding_type", ["get_vgmstream_average_bitrate_channel_streamfile"]),
    "base/render.c": ("layout_type", ["render_free", "render_reset"]),
    "base/seek.c": ("layout_type", ["seek_layout"]),
}


def _check_codebooks(src: Path, required: dict[str, str | None]) -> None:
    """保留整套码本，核对 Wwise 版本选择与预编译表之间的实际映射。"""
    root = _parse((src / "coding/vorbis_custom_utils_wwise.c").read_bytes())
    setup = _function(root, "setup_version_config")
    modes = {
        _compact(node.child_by_field_name("right"))
        for node in _walk(setup, "assignment_expression")
        if _compact(node.child_by_field_name("left")) == "data->setup_type"
    }
    if modes != set(required):
        raise ValueError(f"setup_version_config: unexpected setup types {sorted(modes)}")

    loader = _function(root, "load_codebooks")
    tables = _parse((src / "coding/libs/vorbis_codebooks_wwise.h").read_bytes())
    for mode, table in required.items():
        if table is None:
            continue
        _initializer(tables, table)
        cases = [
            case for case in _walk(loader, "case_statement")
            if case.child_by_field_name("value") and _compact(case.child_by_field_name("value")) == mode
        ]
        branch = _one(cases, mode)
        calls = [
            call for call in _walk(branch, "call_expression")
            if _compact(call.child_by_field_name("function")) == "vcb_load_codebook_array"
        ]
        args = _one(calls, mode).child_by_field_name("arguments").named_children
        if len(args) != 5 or _compact(args[3]) != table:
            raise ValueError(f"{mode}: expected {table} at {branch.start_point}")


def _loop_owner(src: Path) -> str:
    """旧版在解码循环中分派布局，新版将两个回调交给定位函数。"""
    callbacks = {b"loop_layout_segmented", b"loop_layout_layered"}
    owners = []
    for filename, function in (("decode.c", "decode_do_loop"), ("seek.c", "seek_layout")):
        root = _parse(_active_source((src / "base" / filename).read_bytes()))
        body = _function(root, function)
        names = [node.text for node in _walk(body, "identifier") if node.text in callbacks]
        if names:
            if sorted(names) != sorted(callbacks):
                raise ValueError(f"{filename}: missing or duplicate layout loop handlers in {function}")
            owners.append(filename)
    if len(owners) != 1:
        raise ValueError(f"base: ambiguous layout loop handlers in {owners}")
    return owners[0]


def _generate(path: str, data: bytes, profile: dict[str, list[str]], loop_owner: str) -> bytes:
    """只替换目标节点，从后往前应用不相交的字节区间。"""
    if path == "vgmstream.c":
        return _open_stream(data)
    data = _active_source(data)
    root = _parse(data)
    edits = []
    if path == "vgmstream_init.c":
        name = "init_vgmstream_functions"
        edits.append(_array(root, name, profile[name]))
    elif path == "formats.c":
        for name in ("coding_info_list", "layout_info_list", "meta_info_list"):
            edits.append(_array(root, name, profile[name]))
    elif path == "meta/wwise.c":
        edits.extend(_reject_xma(root))
    elif path == "base/seek.c":
        edits.append(_indexed_seek(root))
    elif path == "base/decode.c" and loop_owner == "decode.c":
        edits.append(_dispatch(_function(root, "decode_do_loop"), "vgmstream->layout_type", ()))
    for function, expression, keep in SWITCHES.get(path, []):
        edits.append(_dispatch(_function(root, function), expression, keep))
    if path in GUARDS:
        field, functions = GUARDS[path]
        enabled = profile[field.replace("_type", "_info_list")]
        for function in functions:
            edits.extend(_prune_guards(_function(root, function), field, enabled))
    end = len(data)
    for node, replacement in sorted(edits, key=lambda edit: edit[0].start_byte, reverse=True):
        if node.end_byte > end:
            raise ValueError(f"overlapping edits at {node.start_point}")
        data = data[:node.start_byte] + replacement + data[node.end_byte:]
        end = node.start_byte
    _parse(data)
    return data


def main() -> None:
    """为指定源码树生成 Lite 编译副本，将实际使用的源文件名交给 CMake。"""
    src, out = (Path(arg).resolve() for arg in sys.argv[1:])
    if out.is_relative_to(src.parent):
        raise SystemExit("The generated directory must be outside the upstream checkout")
    profile = json.loads((HERE / "profile.json").read_text(encoding="utf-8"))
    files = sorted({"vgmstream_init.c", "formats.c", "vgmstream.c", *SWITCHES, *GUARDS})
    try:
        _check_codebooks(src, profile.pop("wwise_codebooks"))
        owner = _loop_owner(src)
    except (KeyError, ValueError, OSError) as error:
        raise SystemExit(f"Lite codebooks or layout callbacks in {src}: {error}") from error
    for path in files:
        try:
            data = _generate(path, (src / path).read_bytes(), profile, owner)
        except (KeyError, ValueError, OSError) as error:
            raise SystemExit(f"{path}: {error}") from error
        target = out / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists() or target.read_bytes() != data:
            target.write_bytes(data)
    print(";".join(files))


if __name__ == "__main__":
    main()
