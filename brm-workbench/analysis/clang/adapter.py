"""Compiler-backed C++17 Clang AST JSON and Static Analyzer CFG adapter."""

from __future__ import annotations

from bisect import bisect_right
import json
import re
import subprocess
import uuid
from pathlib import Path
from typing import Any

from .cfg_parser import parse_clang_cfg_output
from .discovery import ClangToolchainInfo, discover_clang_toolchain
from .models import (
    CompilerDiagnostic,
    ParsedASTNode,
    ParsedFunction,
    ParsedFunctionCFG,
    ParsedParameter,
    StructuralAnalysisResult,
)

_DIAG_RE = re.compile(r"^(.+?):(\d+):(\d+):\s+(fatal error|error|warning|note):\s+(.+)$")


class ClangUnavailableError(RuntimeError):
    """Raised when no C++17 Clang compiler is available on the host."""


def _normalize_path(raw: str) -> str:
    return raw.replace("\\", "/").lower()


def _build_line_offsets(raw_bytes: bytes) -> list[int]:
    """Return sorted byte offsets where each 1-based line begins."""
    offsets = [0]
    idx = 0
    while True:
        pos = raw_bytes.find(b"\n", idx)
        if pos == -1:
            break
        offsets.append(pos + 1)
        idx = pos + 1
    return offsets


def _offset_to_line_col(line_offsets: list[int] | None, offset: int | None) -> tuple[int, int]:
    if not line_offsets or offset is None or offset < 0:
        return 0, 0
    line_idx = bisect_right(line_offsets, offset)
    col = offset - line_offsets[line_idx - 1] + 1
    return line_idx, max(1, col)


def _extract_snippet(lines: list[str], start_line: int, start_col: int, end_line: int, end_col: int) -> str:
    if not lines or start_line <= 0 or start_line > len(lines):
        return ""
    end_line = max(start_line, min(end_line, len(lines)))
    if start_line == end_line:
        line_text = lines[start_line - 1]
        s_idx = max(0, start_col - 1)
        e_idx = min(len(line_text), max(s_idx + 1, end_col))
        return line_text[s_idx:e_idx].strip() or line_text.strip()
    chunk = lines[start_line - 1 : min(end_line, start_line + 3)]
    return "\n".join(l.rstrip() for l in chunk).strip()


def _resolve_loc(
    loc: dict[str, Any] | None,
    current_file: str,
    inherited_line: int,
    line_offsets_by_file: dict[str, list[int]],
    to_rel_fn,  # type: ignore[no-untyped-def]
) -> tuple[str, int, int]:
    if not loc:
        return current_file, inherited_line, 0
    if "expansionLoc" in loc and isinstance(loc["expansionLoc"], dict):
        loc = loc["expansionLoc"]
    file_path = loc.get("file") or current_file
    rel_key = to_rel_fn(file_path) if file_path else ""
    line_val = int(loc.get("line") or 0)
    col_val = int(loc.get("col") or 0)
    offset = loc.get("offset")
    if (line_val == 0 or col_val == 0) and offset is not None and rel_key in line_offsets_by_file:
        calc_line, calc_col = _offset_to_line_col(line_offsets_by_file[rel_key], int(offset))
        if line_val == 0:
            line_val = calc_line
        if col_val == 0:
            col_val = calc_col
    if line_val == 0:
        line_val = inherited_line
    return file_path, line_val, col_val


def _parse_diagnostics(stderr_text: str, project_root: Path, tu_path: Path) -> list[CompilerDiagnostic]:
    diagnostics: list[CompilerDiagnostic] = []
    seen: set[tuple[str, str, int, int, str]] = set()
    root_norm = _normalize_path(str(project_root.resolve()))
    for raw_line in stderr_text.splitlines():
        m = _DIAG_RE.match(raw_line.strip())
        if not m:
            continue
        file_raw, line_s, col_s, severity, msg = m.groups()
        file_norm = _normalize_path(file_raw)
        rel = file_raw
        if file_norm.startswith(root_norm + "/"):
            rel = file_raw.replace("\\", "/")[len(root_norm) + 1 :]
        elif file_raw == "-" or file_norm == _normalize_path(str(tu_path)):
            rel = tu_path.name
        key = (severity, rel, int(line_s), int(col_s), msg)
        if key not in seen:
            seen.add(key)
            diagnostics.append(
                CompilerDiagnostic(
                    severity=severity,
                    file_path=rel,
                    line=int(line_s),
                    column=int(col_s),
                    message=msg,
                )
            )
    return diagnostics


class ClangCpp17Analyzer:
    """Runs real Clang C++17 parsing, AST JSON extraction, and CFG dumping."""

    def __init__(
        self,
        clang_binary_path: str | None = None,
        clang_target_triple: str | None = None,
        timeout_seconds: int = 20,
    ) -> None:
        self.toolchain: ClangToolchainInfo = discover_clang_toolchain(
            configured_path=clang_binary_path,
            configured_target=clang_target_triple,
        )
        self.timeout_seconds = timeout_seconds

    def analyze_project(
        self,
        project_root: Path,
        files: dict[str, str],
    ) -> StructuralAnalysisResult:
        """Analyze one or more C++17 files inside project_root without executing user code."""
        if not self.toolchain.available or not self.toolchain.binary_path:
            raise ClangUnavailableError(self.toolchain.error or "Clang toolchain unavailable.")

        project_root = project_root.resolve()
        project_root.mkdir(parents=True, exist_ok=True)
        source_lines_by_file: dict[str, list[str]] = {}
        line_offsets_by_file: dict[str, list[int]] = {}
        include_dirs: set[Path] = {project_root}
        tu_files: list[tuple[str, Path]] = []

        for rel_path, content in sorted(files.items()):
            target = (project_root / rel_path).resolve()
            target.parent.mkdir(parents=True, exist_ok=True)
            raw_bytes = content.encode("utf-8")
            target.write_bytes(raw_bytes)
            source_lines_by_file[rel_path] = content.splitlines()
            line_offsets_by_file[rel_path] = _build_line_offsets(raw_bytes)
            include_dirs.add(target.parent)
            ext = Path(rel_path).suffix.lower()
            if ext in {".cpp", ".cc", ".cxx"}:
                tu_files.append((rel_path, target))

        if not tu_files:
            for rel_path in sorted(files.keys()):
                tu_files.append((rel_path, (project_root / rel_path).resolve()))

        all_diagnostics: list[CompilerDiagnostic] = []
        all_functions: list[ParsedFunction] = []
        all_ast_nodes: list[ParsedASTNode] = []
        all_cfgs: dict[str, ParsedFunctionCFG] = {}
        all_call_sites: list[dict[str, Any]] = []
        seen_fn_keys: set[tuple[str, int, str]] = set()
        seen_ast_keys: set[tuple[str, int, int, str]] = set()
        seen_call_keys: set[tuple[str, str, int, int]] = set()
        used_args: list[str] = []

        for rel_path, tu_path in tu_files:
            base_args = [self.toolchain.binary_path]
            if self.toolchain.target_triple:
                base_args.append(f"--target={self.toolchain.target_triple}")
            base_args.extend(["-x", "c++", "-std=c++17", "-fsyntax-only"])
            for inc in sorted(include_dirs):
                base_args.extend(["-I", str(inc)])
            if not used_args:
                used_args = list(base_args)

            cfg_cmd = [*base_args, "-Xclang", "-analyze", "-Xclang", "-analyzer-checker=debug.DumpCFG", str(tu_path)]
            cfg_proc = subprocess.run(
                cfg_cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_seconds,
                shell=False,
                check=False,
            )
            diags = _parse_diagnostics(cfg_proc.stderr or "", project_root, tu_path)
            all_diagnostics.extend(diags)

            ast_cmd = [*base_args, "-Xclang", "-ast-dump=json", str(tu_path)]
            top_nodes, ast_stderr = self._run_streaming_ast_dump(ast_cmd, project_root)
            if not diags and ast_stderr:
                all_diagnostics.extend(_parse_diagnostics(ast_stderr, project_root, tu_path))

            tu_functions, tu_ast_nodes, tu_calls = self._extract_from_ast(
                top_nodes=top_nodes,
                project_root=project_root,
                default_rel_path=rel_path,
                source_lines_by_file=source_lines_by_file,
                line_offsets_by_file=line_offsets_by_file,
            )

            fn_uid_remap: dict[str, str] = {}
            kept_fn_uids: set[str] = set()
            existing_fn_by_key = {(f.file_path, f.start_line, f.qualified_name): f.uid for f in all_functions}
            for fn in tu_functions:
                fkey = (fn.file_path, fn.start_line, fn.qualified_name)
                if fkey in seen_fn_keys:
                    fn_uid_remap[fn.uid] = existing_fn_by_key[fkey]
                    continue
                seen_fn_keys.add(fkey)
                existing_fn_by_key[fkey] = fn.uid
                fn_uid_remap[fn.uid] = fn.uid
                kept_fn_uids.add(fn.uid)
                all_functions.append(fn)

            for node in tu_ast_nodes:
                if node.function_uid and node.function_uid not in kept_fn_uids:
                    continue
                akey = (node.file_path, node.start_line, node.start_col, node.kind)
                if akey in seen_ast_keys and node.file_path != rel_path:
                    continue
                seen_ast_keys.add(akey)
                all_ast_nodes.append(node)

            for call in tu_calls:
                mapped_fn_uid = fn_uid_remap.get(call["caller_function_uid"], call["caller_function_uid"])
                ckey = (mapped_fn_uid, call["callee_qualified"], call["line"], call["col"])
                if ckey not in seen_call_keys:
                    seen_call_keys.add(ckey)
                    call["caller_function_uid"] = mapped_fn_uid
                    all_call_sites.append(call)

            parsed_cfgs = parse_clang_cfg_output(cfg_proc.stderr or "")
            tu_fn_defs = [f for f in all_functions if f.has_body and f.uid in kept_fn_uids]
            self._match_cfgs_to_functions(parsed_cfgs, tu_fn_defs, all_ast_nodes, all_cfgs)

        has_errors = any(d.severity in ("error", "fatal error") for d in all_diagnostics)
        return StructuralAnalysisResult(
            clang_version=self.toolchain.version_text,
            compiler_args=used_args,
            diagnostics=all_diagnostics,
            has_errors=has_errors,
            functions=all_functions,
            ast_nodes=all_ast_nodes,
            cfgs=all_cfgs,
            call_sites=all_call_sites,
            source_lines_by_file=source_lines_by_file,
        )

    def _run_streaming_ast_dump(self, cmd: list[str], project_root: Path) -> tuple[list[dict[str, Any]], str]:
        root_norm = _normalize_path(str(project_root.resolve())).rstrip("/")
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
        )

        kept_nodes: list[dict[str, Any]] = []
        current_file_norm = ""
        buf: list[str] = []
        in_top_block = False
        block_touches_project = False

        assert proc.stdout is not None
        for line in proc.stdout:
            if '"file": "' in line:
                start = line.find('"file": "') + 9
                end = line.find('"', start)
                if end > start:
                    raw_f = line[start:end].replace("\\\\", "\\")
                    current_file_norm = _normalize_path(raw_f)
                    if current_file_norm.startswith(root_norm):
                        block_touches_project = True

            if line.startswith("    {"):
                in_top_block = True
                buf = [line]
                block_touches_project = current_file_norm.startswith(root_norm)
            elif in_top_block:
                buf.append(line)
                if root_norm in _normalize_path(line):
                    block_touches_project = True
                if line.startswith("    },") or line.startswith("    }"):
                    in_top_block = False
                    if block_touches_project:
                        raw_obj = "".join(buf).rstrip(",\r\n ")
                        try:
                            kept_nodes.append(json.loads(raw_obj))
                        except json.JSONDecodeError:
                            pass
                    buf = []

        stderr_text = proc.stderr.read() if proc.stderr else ""
        proc.wait(timeout=self.timeout_seconds)
        return kept_nodes, stderr_text

    def _extract_from_ast(
        self,
        top_nodes: list[dict[str, Any]],
        project_root: Path,
        default_rel_path: str,
        source_lines_by_file: dict[str, list[str]],
        line_offsets_by_file: dict[str, list[int]],
    ) -> tuple[list[ParsedFunction], list[ParsedASTNode], list[dict[str, Any]]]:
        root_norm = _normalize_path(str(project_root.resolve())).rstrip("/")
        functions: list[ParsedFunction] = []
        ast_nodes: list[ParsedASTNode] = []
        call_sites: list[dict[str, Any]] = []
        decl_id_to_name: dict[str, str] = {}

        def _to_rel_path(abs_or_rel: str) -> str:
            if not abs_or_rel:
                return default_rel_path
            norm = _normalize_path(abs_or_rel)
            if norm.startswith(root_norm + "/"):
                return abs_or_rel.replace("\\", "/")[len(root_norm) + 1 :]
            if norm == root_norm:
                return default_rel_path
            return abs_or_rel.replace("\\", "/")

        def _is_project_file(abs_or_rel: str) -> bool:
            if not abs_or_rel:
                return False
            norm = _normalize_path(abs_or_rel)
            return norm.startswith(root_norm + "/") or norm in {_normalize_path(k) for k in source_lines_by_file}

        def _walk(
            node: dict[str, Any],
            parent_uid: str | None,
            current_file: str,
            inherited_line: int,
            namespace_stack: list[str],
            class_stack: list[str],
            active_fn_uid: str | None,
            in_project_context: bool,
        ) -> None:
            kind = node.get("kind", "Unknown")
            loc_file, s_line, s_col = _resolve_loc(
                node.get("loc"), current_file, inherited_line, line_offsets_by_file, _to_rel_path
            )
            range_obj = node.get("range") or {}
            begin_obj = range_obj.get("begin") or {}
            end_obj = range_obj.get("end") or {}
            b_file, b_line, b_col = _resolve_loc(
                begin_obj, loc_file, s_line, line_offsets_by_file, _to_rel_path
            )
            _, e_line, e_col_raw = _resolve_loc(
                end_obj, b_file, b_line, line_offsets_by_file, _to_rel_path
            )
            end_tok_len = int(end_obj.get("tokLen") or 1)
            e_col = (e_col_raw + max(1, end_tok_len) - 1) if e_col_raw > 0 else 0

            effective_file = b_file if _is_project_file(b_file) else loc_file
            is_proj = _is_project_file(effective_file) or (in_project_context and not effective_file)
            if effective_file and not _is_project_file(effective_file):
                is_proj = False

            if not is_proj and kind not in ("TranslationUnitDecl", "NamespaceDecl", "LinkageSpecDecl"):
                return
            if node.get("isImplicit") and kind in ("TypedefDecl", "CXXRecordDecl"):
                return

            clang_id = str(node.get("id") or "")
            name = node.get("name")
            if clang_id and name:
                decl_id_to_name[clang_id] = name

            if kind == "NamespaceDecl":
                ns_name = name or ""
                if ns_name in ("std", "__ndk1", "__gnu_cxx", "__cxxabiv1"):
                    return
                next_ns = namespace_stack + ([ns_name] if ns_name else [])
                for child in node.get("inner") or []:
                    _walk(child, parent_uid, effective_file, s_line, next_ns, class_stack, active_fn_uid, is_proj)
                return

            if kind == "LinkageSpecDecl":
                for child in node.get("inner") or []:
                    _walk(child, parent_uid, effective_file, s_line, namespace_stack, class_stack, active_fn_uid, is_proj)
                return

            if not is_proj:
                return

            rel_path = _to_rel_path(effective_file)
            lines = source_lines_by_file.get(rel_path, [])
            start_l = b_line or s_line
            start_c = b_col or s_col or 1
            end_l = e_line or start_l
            end_c = e_col or start_c

            qual_type = None
            if isinstance(node.get("type"), dict):
                qual_type = node["type"].get("qualType")

            op_code = node.get("opcode")
            val_lit = node.get("value")
            if val_lit is not None:
                val_lit = str(val_lit)

            ref_decl = node.get("referencedDecl") or {}
            ref_decl_id = str(ref_decl.get("id") or "") or None
            if ref_decl_id and ref_decl.get("name"):
                decl_id_to_name[ref_decl_id] = ref_decl["name"]

            uid = str(uuid.uuid4())
            snippet = _extract_snippet(lines, start_l, start_c, end_l, end_c)

            next_class_stack = class_stack
            if kind == "CXXRecordDecl" and name:
                next_class_stack = class_stack + [name]

            next_fn_uid = active_fn_uid
            if kind in ("FunctionDecl", "CXXMethodDecl", "CXXConstructorDecl", "CXXDestructorDecl"):
                fn_name = name or "<anonymous>"
                cls_name = class_stack[-1] if class_stack else None
                prefix_parts = [*namespace_stack, *class_stack]
                qual_name = "::".join([*prefix_parts, fn_name]) if prefix_parts else fn_name
                children = node.get("inner") or []
                params: list[ParsedParameter] = []
                has_body = False
                for ch in children:
                    if ch.get("kind") == "ParmVarDecl":
                        _, pl, pc = _resolve_loc(
                            ch.get("loc"), effective_file, start_l, line_offsets_by_file, _to_rel_path
                        )
                        ptype = (ch.get("type") or {}).get("qualType", "")
                        params.append(ParsedParameter(name=ch.get("name") or "", qual_type=ptype, line=pl, col=pc))
                    elif ch.get("kind") == "CompoundStmt":
                        has_body = True

                ret_type = (qual_type or "").split("(", 1)[0].strip()
                sig_line = lines[start_l - 1].strip() if 0 < start_l <= len(lines) else f"{ret_type} {qual_name}()"
                fn_uid = str(uuid.uuid4())
                next_fn_uid = fn_uid
                functions.append(
                    ParsedFunction(
                        uid=fn_uid,
                        clang_node_id=clang_id,
                        file_path=rel_path,
                        name=fn_name,
                        qualified_name=qual_name,
                        return_type=ret_type,
                        signature=sig_line,
                        parameters=params,
                        start_line=start_l,
                        start_col=start_c,
                        end_line=end_l,
                        end_col=end_c,
                        is_method=kind in ("CXXMethodDecl", "CXXConstructorDecl", "CXXDestructorDecl"),
                        class_name=cls_name,
                        has_body=has_body,
                    )
                )

            ast_node = ParsedASTNode(
                uid=uid,
                clang_node_id=clang_id,
                parent_uid=parent_uid,
                kind=kind,
                name=name or ref_decl.get("name"),
                qual_type=qual_type,
                operator_code=op_code,
                value_literal=val_lit,
                file_path=rel_path,
                start_line=start_l,
                start_col=start_c,
                end_line=end_l,
                end_col=end_c,
                source_snippet=snippet,
                referenced_decl_id=ref_decl_id,
                is_implicit=bool(node.get("isImplicit")),
            )
            setattr(ast_node, "function_uid", next_fn_uid)
            ast_nodes.append(ast_node)

            if kind in ("CallExpr", "CXXMemberCallExpr", "CXXConstructExpr") and next_fn_uid:
                callee_name, callee_qual = self._extract_callee_info(node, decl_id_to_name)
                if callee_name:
                    call_sites.append(
                        {
                            "caller_function_uid": next_fn_uid,
                            "callee_name": callee_name,
                            "callee_qualified": callee_qual or callee_name,
                            "line": start_l,
                            "col": start_c,
                            "expr_text": snippet,
                            "callee_decl_id": self._find_callee_decl_id(node),
                        }
                    )

            for child in node.get("inner") or []:
                _walk(
                    child,
                    uid,
                    effective_file,
                    start_l,
                    namespace_stack,
                    next_class_stack,
                    next_fn_uid,
                    is_proj,
                )

        current_file = ""
        for top in top_nodes:
            loc_f, _, _ = _resolve_loc(top.get("loc"), current_file, 1, line_offsets_by_file, _to_rel_path)
            if loc_f:
                current_file = loc_f
            _walk(top, None, current_file, 1, [], [], None, _is_project_file(current_file))

        return functions, ast_nodes, call_sites

    @staticmethod
    def _find_callee_decl_id(call_node: dict[str, Any]) -> str | None:
        inner = call_node.get("inner") or []
        for ch in inner:
            if ch.get("kind") == "DeclRefExpr" and isinstance(ch.get("referencedDecl"), dict):
                return str(ch["referencedDecl"].get("id") or "") or None
            if ch.get("kind") == "MemberExpr" and ch.get("referencedDecl"):
                return str(ch["referencedDecl"].get("id") or "") or None
            if ch.get("kind") == "ImplicitCastExpr":
                sub_id = ClangCpp17Analyzer._find_callee_decl_id(ch)
                if sub_id:
                    return sub_id
        return None

    @staticmethod
    def _extract_callee_info(call_node: dict[str, Any], decl_lookup: dict[str, str]) -> tuple[str | None, str | None]:
        kind = call_node.get("kind")
        if kind == "CXXConstructExpr":
            qt = (call_node.get("type") or {}).get("qualType")
            if qt:
                return qt.split("::")[-1], qt
            return None, None

        inner = call_node.get("inner") or []
        if not inner:
            return None, None

        def _inspect_target(n: dict[str, Any]) -> tuple[str | None, str | None]:
            nk = n.get("kind")
            if nk == "DeclRefExpr":
                ref = n.get("referencedDecl") or {}
                nm = ref.get("name") or decl_lookup.get(str(ref.get("id") or ""))
                return nm, nm
            if nk == "MemberExpr":
                nm = n.get("name")
                base_type = ""
                sub = n.get("inner") or []
                if sub and isinstance(sub[0].get("type"), dict):
                    base_type = sub[0]["type"].get("qualType", "").replace("class ", "").replace("struct ", "").strip()
                qual = f"{base_type}::{nm}" if base_type and nm else nm
                return nm, qual
            if nk == "ImplicitCastExpr":
                for c in n.get("inner") or []:
                    res = _inspect_target(c)
                    if res[0]:
                        return res
            return None, None

        return _inspect_target(inner[0])

    @staticmethod
    def _match_cfgs_to_functions(
        parsed_cfgs: list[ParsedFunctionCFG],
        functions: list[ParsedFunction],
        ast_nodes: list[ParsedASTNode],
        out_cfgs: dict[str, ParsedFunctionCFG],
    ) -> None:
        ast_by_fn: dict[str, list[ParsedASTNode]] = {}
        for node in ast_nodes:
            fuid = getattr(node, "function_uid", None)
            if fuid:
                ast_by_fn.setdefault(fuid, []).append(node)

        used_fn_uids: set[str] = set()
        for cfg in parsed_cfgs:
            matched: ParsedFunction | None = None
            for fn in functions:
                if fn.uid in used_fn_uids:
                    continue
                if fn.qualified_name == cfg.qualified_name or fn.name == cfg.function_name:
                    matched = fn
                    break
            if matched is None:
                continue

            used_fn_uids.add(matched.uid)
            cfg.function_uid = matched.uid
            cfg.qualified_name = matched.qualified_name
            fn_nodes = [
                n
                for n in ast_by_fn.get(matched.uid, [])
                if n.start_line > 0
                and not n.is_implicit
                and n.kind not in ("FunctionDecl", "CXXMethodDecl", "CompoundStmt", "ParmVarDecl")
            ]

            for blk in cfg.blocks:
                if blk.node_type == "entry":
                    blk.start_line = matched.start_line
                    blk.end_line = matched.start_line
                    blk.terminator_line = matched.start_line
                    continue
                if blk.node_type == "exit":
                    blk.start_line = matched.end_line
                    blk.end_line = matched.end_line
                    blk.terminator_line = matched.end_line
                    continue

                matched_lines: list[int] = []
                search_texts: list[str] = []
                for st in blk.statements:
                    res = st.get("resolved", "").strip().rstrip(";")
                    if res and not res.startswith("["):
                        search_texts.append(res)

                term_matched_lines: list[int] = []
                if blk.terminator_text:
                    term = blk.terminator_text.removeprefix("if ").removeprefix("switch ").strip()
                    if term and term != "break;":
                        search_texts.append(term)
                        for node in fn_nodes:
                            snip = " ".join(node.source_snippet.strip().rstrip(";").split())
                            clean_t = " ".join(term.split())
                            if snip and (clean_t == snip or (len(clean_t) >= 3 and clean_t in snip and node.kind in ("IfStmt", "SwitchStmt", "WhileStmt", "ForStmt"))):
                                term_matched_lines.append(node.start_line)

                for txt in search_texts:
                    clean_txt = " ".join(txt.split())
                    for node in fn_nodes:
                        if node.kind == "IfStmt" and not blk.terminator_text:
                            continue
                        snip = " ".join(node.source_snippet.strip().rstrip(";").split())
                        if not snip:
                            continue
                        if clean_txt == snip or (len(clean_txt) >= 3 and clean_txt in snip and node.start_line == node.end_line):
                            matched_lines.append(node.start_line)
                            matched_lines.append(node.end_line)

                if matched_lines:
                    blk.start_line = min(matched_lines)
                    blk.end_line = max(matched_lines)
                else:
                    blk.start_line = matched.start_line
                    blk.end_line = matched.end_line

                if term_matched_lines:
                    blk.terminator_line = min(term_matched_lines)
                else:
                    blk.terminator_line = blk.end_line

            out_cfgs[matched.uid] = cfg
