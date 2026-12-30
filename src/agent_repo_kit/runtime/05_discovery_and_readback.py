_MUTATING_COLLECTION_METHODS = {"append", "extend", "insert", "remove", "pop", "discard", "clear", "update", "setdefault"}
_CALLBACK_ATTR_NAMES = {"handler", "callback", "fn", "func", "hook", "listener", "sink", "observer"}
_CALLBACK_ATTR_SUFFIXES = ("_handler", "_callback", "_sink", "_hook")

_C_CPP_SUFFIXES = {".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx"}
_JAVA_SUFFIXES = {".java"}
_JS_TS_SUFFIXES = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}
_GO_SUFFIXES = {".go"}
_CONTROL_KEYWORDS = {
    "if", "else", "for", "while", "switch", "catch", "try", "finally", "do",
    "return", "sizeof", "typeof", "delete", "new", "throw", "case", "default",
    "goto", "select", "range", "defer", "go", "synchronized", "lock", "using", "assert",
}


def _hazard_language_for_suffix(suffix):
    suffix = suffix.lower()
    if suffix == ".py":
        return "python"
    if suffix in _C_CPP_SUFFIXES:
        return "c_cpp"
    if suffix in _JAVA_SUFFIXES:
        return "java"
    if suffix in _JS_TS_SUFFIXES:
        return "js_ts"
    if suffix in _GO_SUFFIXES:
        return "go"
    return None


def _is_self_attr_or_subscript(node):
    while isinstance(node, ast.Subscript):
        node = node.value
    return isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self"


def _self_attr_name(node):
    while isinstance(node, ast.Subscript):
        node = node.value
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self":
        return node.attr
    return None


def _targets_self_state(node):
    if isinstance(node, ast.Assign):
        return any(_is_self_attr_or_subscript(target) for target in node.targets)
    if isinstance(node, (ast.AnnAssign, ast.AugAssign)):
        return _is_self_attr_or_subscript(node.target)
    if isinstance(node, ast.Delete):
        return any(_is_self_attr_or_subscript(target) for target in node.targets)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in _MUTATING_COLLECTION_METHODS:
        return _is_self_attr_or_subscript(node.func.value)
    return False


def _is_callback_call(node, param_names, class_methods):
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name):
        return func.id in param_names
    if isinstance(func, ast.Attribute):
        if isinstance(func.value, ast.Name) and func.value.id == "self":
            return func.attr not in class_methods
        return func.attr in _CALLBACK_ATTR_NAMES or func.attr.endswith(_CALLBACK_ATTR_SUFFIXES)
    return False


def _norm_hazard_expr(line):
    return " ".join(line.strip().split())


def _split_top_level_params(params_str):
    parts, buf, angle, paren = [], [], 0, 0
    for ch in params_str:
        if ch == "<":
            angle += 1
        elif ch == ">" and angle:
            angle -= 1
        elif ch == "(":
            paren += 1
        elif ch == ")" and paren:
            paren -= 1
        elif ch == "," and angle == 0 and paren == 0:
            item = "".join(buf).strip()
            if item:
                parts.append(item)
            buf = []
            continue
        buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _is_callback_name(name):
    return bool(re.match(
        r"^(?:cb|fn|func|callback|handler|listener|hook|sink|observer|on[A-Z]\w*|on_[a-z]\w*|\w+(?:_callback|_handler|_hook|_sink|Callback|Handler|Listener|Hook|Sink|Observer|Fn))$",
        name,
    ))


def _extract_param_roles(lang, params_str):
    cb_params, ptr_params = set(), set()
    if not params_str or params_str.strip() in {"void", ""}:
        return cb_params, ptr_params
    if lang == "c_cpp":
        cb_params.update(re.findall(r"\(\s*\*\s*([A-Za-z_]\w*)\s*\)\s*\(", params_str))
        cb_params.update(re.findall(r"\bstd::function\s*<[^>]+>\s*(?:&+\s*)?([A-Za-z_]\w*)", params_str))
        for item in _split_top_level_params(params_str):
            m = re.search(r"\b([A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*$", item.split("=", 1)[0])
            if m and _is_callback_name(m.group(1)):
                cb_params.add(m.group(1))
    elif lang == "java":
        for item in _split_top_level_params(params_str):
            m = re.match(r"^(?:final\s+)?(.+?)\s+([A-Za-z_]\w*)\s*$", item)
            if m:
                ptype, pname = m.group(1), m.group(2)
                if re.search(r"\b(?:Runnable|Callable|Consumer|BiConsumer|Function|BiFunction|Supplier|Predicate|[A-Za-z_]\w*(?:Callback|Handler|Listener|Hook|Sink|Observer))\b", ptype) or _is_callback_name(pname):
                    cb_params.add(pname)
    elif lang == "js_ts":
        for item in _split_top_level_params(params_str):
            name_part = item.split(":", 1)[0].split("=", 1)[0].lstrip(".").strip()
            if re.match(r"^[A-Za-z_$][\w$]*$", name_part) and _is_callback_name(name_part):
                cb_params.add(name_part)
    elif lang == "go":
        cb_params.update(re.findall(r"\b([A-Za-z_]\w*)\s+func\s*\(", params_str))
        ptr_params.update(re.findall(r"\b([A-Za-z_]\w*)\s+\*(?:[A-Za-z_]\w*\.)?[A-Za-z_]\w*", params_str))
        for item in _split_top_level_params(params_str):
            m = re.match(r"^([A-Za-z_]\w*)\b", item)
            if m and _is_callback_name(m.group(1)):
                cb_params.add(m.group(1))
    return cb_params, ptr_params


def _prescan_declarations(lang, lines):
    c_static_vars, go_pkg_vars, java_class_fields = set(), set(), {}
    depth = 0
    in_go_var_block = False
    java_classes = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        leading_closes = 0
        for ch in stripped:
            if ch == "}":
                leading_closes += 1
            else:
                break
        if leading_closes:
            depth = max(0, depth - leading_closes)
            while java_classes and java_classes[-1][0] > depth:
                java_classes.pop()
        if lang == "c_cpp" and depth == 0:
            if re.match(r"^\s*static\b", stripped):
                lhs = stripped.split("=", 1)[0].split(";", 1)[0]
                if "(" not in lhs and not re.search(r"\bconst\b", lhs):
                    m = re.search(r"\b([A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*$", lhs)
                    if m and m.group(1) not in _CONTROL_KEYWORDS:
                        c_static_vars.add(m.group(1))
        elif lang == "go" and depth == 0:
            if in_go_var_block:
                if stripped.startswith(")"):
                    in_go_var_block = False
                elif m := re.match(r"^\s*([A-Za-z_]\w*)\b", stripped):
                    go_pkg_vars.add(m.group(1))
            elif re.match(r"^\s*var\s*\(\s*$", stripped):
                in_go_var_block = True
            elif m := re.match(r"^\s*var\s+([A-Za-z_]\w*)\b", stripped):
                go_pkg_vars.add(m.group(1))
        elif lang == "java":
            if m := re.match(r"^(?:(?:public|private|protected|static|final|abstract|sealed|non-sealed)\s+)*(?:class|interface|enum|record)\s+([A-Za-z_]\w*)", stripped):
                if "{" in stripped:
                    cls_depth = depth + stripped.count("{") - stripped.count("}")
                    java_classes.append((cls_depth, m.group(1)))
                    java_class_fields.setdefault(m.group(1), {"all": set(), "non_final": set()})
            elif java_classes and depth == java_classes[-1][0]:
                lhs = stripped.split("=", 1)[0].split(";", 1)[0]
                if (stripped.endswith(";") or "=" in stripped) and "(" not in lhs:
                    m_field = re.search(r"\b([A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*$", lhs)
                    if m_field and m_field.group(1) not in _CONTROL_KEYWORDS:
                        cls_info = java_class_fields[java_classes[-1][1]]
                        cls_info["all"].add(m_field.group(1))
                        if not re.search(r"\bfinal\b", lhs):
                            cls_info["non_final"].add(m_field.group(1))
        opens = stripped[leading_closes:].count("{")
        closes = stripped[leading_closes:].count("}")
        depth = max(0, depth + opens - closes)
        while java_classes and java_classes[-1][0] > depth:
            java_classes.pop()
    return c_static_vars, go_pkg_vars, java_class_fields


def _match_class_header(lang, stripped):
    if lang == "c_cpp":
        if stripped.endswith(";"):
            return None
        m = re.match(r"^(?:template\s*<[^>]*>\s*)?(?:class|struct)\s+([A-Za-z_]\w*)\b", stripped)
        return m.group(1) if m else None
    if lang == "java":
        m = re.match(r"^(?:(?:public|private|protected|static|final|abstract|sealed|non-sealed)\s+)*(?:class|interface|enum|record)\s+([A-Za-z_]\w*)\b", stripped)
        return m.group(1) if m else None
    if lang == "js_ts":
        m = re.match(r"^(?:export\s+(?:default\s+)?)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)\b", stripped)
        return m.group(1) if m else None
    return None


def _match_func_header(lang, stripped, current_class):
    if lang == "c_cpp":
        m = re.match(
            r"^(?:template\s*<[^>]*>\s*)?(?:(?:inline|static|virtual|explicit|constexpr|extern)\s+)*(?:[A-Za-z_][\w:*&<>\s]*?\s+)?(?:([A-Za-z_]\w*)::)?([A-Za-z_~]\w*)\s*\(([^;]*)\)\s*(?:const\b|noexcept\b|override\b|final\b|\s)*(?::[^{;]*)?(?:\{|$)",
            stripped,
        )
        if not m:
            return None
        cls_prefix, name, params = m.group(1), m.group(2), m.group(3)
        if name in _CONTROL_KEYWORDS or stripped.endswith(";"):
            return None
        cls = cls_prefix or current_class
        owner = f"{cls}.{name}" if cls else name
        is_ctor = bool(cls and (name == cls or name == f"~{cls}"))
        cb_params, ptr_params = _extract_param_roles(lang, params)
        return {"owner": owner, "is_ctor": is_ctor, "receiver": "", "cb_params": cb_params, "ptr_params": ptr_params}
    if lang == "java":
        if not current_class or stripped.endswith(";"):
            return None
        m = re.match(
            r"^(?:(?:public|private|protected|static|final|synchronized|abstract|native|default)\s+)*(?:<[^>]+>\s+)?(?:[A-Za-z_][\w.<>\[\],\s]*?\s+)?([A-Za-z_]\w*)\s*\(([^)]*)\)\s*(?:throws\s+[^{;]+)?(?:\{|$)",
            stripped,
        )
        if not m:
            return None
        name, params = m.group(1), m.group(2)
        if name in _CONTROL_KEYWORDS:
            return None
        owner = f"{current_class}.{name}"
        is_ctor = name == current_class
        cb_params, ptr_params = _extract_param_roles(lang, params)
        return {"owner": owner, "is_ctor": is_ctor, "receiver": "", "cb_params": cb_params, "ptr_params": ptr_params}
    if lang == "js_ts":
        m_fn = re.match(r"^(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*\((.*)\)\s*(?::\s*[^{;]+)?\s*(?:\{|$)", stripped)
        if m_fn:
            name, params = m_fn.group(1), m_fn.group(2)
            cb_params, ptr_params = _extract_param_roles(lang, params)
            return {"owner": name, "is_ctor": False, "receiver": "", "cb_params": cb_params, "ptr_params": ptr_params}
        m_arrow = re.match(r"^(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s+)?\((.*)\)\s*(?::[^=]+)?=>\s*\{", stripped)
        if m_arrow:
            name, params = m_arrow.group(1), m_arrow.group(2)
            cb_params, ptr_params = _extract_param_roles(lang, params)
            return {"owner": name, "is_ctor": False, "receiver": "", "cb_params": cb_params, "ptr_params": ptr_params}
        if current_class:
            m_method = re.match(
                r"^(?:(?:public|private|protected|static|async|override|readonly|get|set)\s+)*([A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*\((.*)\)(?:\s*:\s*[^{;]+)?\s*(?:\{|$)",
                stripped,
            )
            if m_method and m_method.group(1) not in _CONTROL_KEYWORDS and not stripped.endswith(";"):
                name, params = m_method.group(1), m_method.group(2)
                cb_params, ptr_params = _extract_param_roles(lang, params)
                return {"owner": f"{current_class}.{name}", "is_ctor": name == "constructor", "receiver": "", "cb_params": cb_params, "ptr_params": ptr_params}
        return None
    if lang == "go":
        m_recv = re.match(r"^func\s*\(\s*([A-Za-z_]\w*)\s+\*?([A-Za-z_]\w*)\s*\)\s*([A-Za-z_]\w*)\s*\(([^)]*)\)", stripped)
        if m_recv:
            recv, typ, name, params = m_recv.group(1), m_recv.group(2), m_recv.group(3), m_recv.group(4)
            cb_params, ptr_params = _extract_param_roles(lang, params)
            return {"owner": f"{typ}.{name}", "is_ctor": False, "receiver": recv, "cb_params": cb_params, "ptr_params": ptr_params}
        m_free = re.match(r"^func\s+([A-Za-z_]\w*)\s*(?:\[[^\]]+\])?\s*\(([^)]*)\)", stripped)
        if m_free:
            name, params = m_free.group(1), m_free.group(2)
            cb_params, ptr_params = _extract_param_roles(lang, params)
            return {"owner": name, "is_ctor": False, "receiver": "", "cb_params": cb_params, "ptr_params": ptr_params}
    return None


_SENTINEL_PATTERNS = {
    "c_cpp": r"\b(?:[A-Z0-9_]*_)?(?:UNSET|SENTINEL|DEFAULT_UNSET|NO_VALUE|NONE_VALUE|INVALID_[A-Z0-9_]+)\b|\bstd::nullopt\b|\.has_value\s*\(",
    "java": r"\bOptional\.empty\s*\(|\.(?:isPresent|isEmpty|orElse|orElseGet)\s*\(|\b(?:[A-Z0-9_]*_)?(?:UNSET|SENTINEL|DEFAULT_SENTINEL)\b",
    "js_ts": r"\bSymbol\s*\(|(?:===|!==|==|!=)\s*undefined\b|\?\?|\b(?:[A-Z0-9_]*_)?(?:UNSET|SENTINEL)\b",
    "go": r"\b(?:[A-Za-z_]\w*(?:Unset|Sentinel)|UNSET|SENTINEL)\b|\b(?!err\b)[A-Za-z_]\w*\.[A-Za-z_]\w*\s*[!=]=\s*nil\b",
}
_CB_MEMBER_PATTERNS = {
    "c_cpp": r"\(\s*\*\s*[A-Za-z_]\w*(?:(?:->|\.)[A-Za-z_]\w*)*\s*\)\s*\(|(?:->|\.)\s*(?:callback|handler|listener|hook|sink|observer|fn|cb|\w+(?:_callback|_handler|_listener|_hook|_sink|Callback|Handler|Listener|Hook|Sink)|on_[a-z]\w*|on[A-Z]\w*)\s*\(|\b(?:signal|sigaction)\s*\(",
    "java": r"\b[A-Za-z_]\w*(?:Callback|Handler|Listener|Hook|Sink|Observer)\s*\.\s*(?:accept|apply|run|call|invoke|handle|emit|send|notify|on[A-Z]\w*)\s*\(",
    "js_ts": r"(?:\bthis|[A-Za-z_$][\w$]*)\s*(?:\?\.)?\.\s*(?:callback|handler|listener|hook|sink|observer|fn|\w+(?:_callback|_handler|_hook|_sink|Callback|Handler|Listener|Hook|Sink|Observer)|on[A-Z]\w*)\s*(?:\?\.)?\(",
    "go": r"\b[A-Za-z_]\w*\s*\.\s*(?:callback|handler|listener|hook|sink|observer|fn|Callback|Handler|Listener|Hook|Sink|Observer|\w+(?:Callback|Handler|Listener|Hook|Sink|Observer)|On[A-Z]\w*)\s*\(",
}
_CB_PARAM_CALL_FMT = {
    "c_cpp": r"(?<![.\w>])\b{p}\s*\(",
    "java": r"\b{p}\s*\.\s*(?:accept|apply|run|call|invoke|handle|emit|send|notify|test|get|on[A-Z]\w*)\s*\(",
    "js_ts": r"(?<![.\w$])\b{p}\s*(?:\?\.)?\(",
    "go": r"(?<![.\w])\b{p}\s*\(",
}


def _scan_structured_brace_hazards(lang, text, masked, record):
    lines = physical_source_lines(masked)
    c_static_vars, go_pkg_vars, java_class_fields = _prescan_declarations(lang, lines)
    scopes = []
    depth = 0
    pending_scope = None
    recent_try_state = None

    def current_scope(kind):
        for item in reversed(scopes):
            if item["kind"] == kind:
                return item
        return None

    def mark_state_or_cb():
        for item in scopes:
            if item["kind"] in {"func", "try", "catch", "finally"}:
                item["has_state_or_cb"] = True

    def pop_scopes_above(target_depth):
        nonlocal recent_try_state
        while scopes and scopes[-1]["depth"] > target_depth:
            popped = scopes.pop()
            if popped["kind"] == "try":
                recent_try_state = (popped["depth"], popped["has_state_or_cb"])
            elif popped["kind"] in {"catch", "finally"}:
                if popped.get("try_had_state_or_cb") or popped["has_state_or_cb"]:
                    record(
                        popped["header_line"],
                        "exception-side-effect",
                        popped["header_expr"],
                        "Exception path around stateful or callback operations; verify which prior state writes remain committed, whether retries stop when an entry is removed, and whether the exception propagates.",
                        popped["owner"],
                    )
            elif popped["kind"] == "func" and popped["has_state_or_cb"]:
                for d_line, d_expr, d_owner in popped.get("defer_lines", []):
                    record(
                        d_line,
                        "exception-side-effect",
                        d_expr,
                        "Deferred cleanup or error path around stateful or callback operations; verify which prior state writes remain committed and whether cleanup runs on all exit paths.",
                        d_owner,
                    )

    for number, raw_line in enumerate(lines, 1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        first_code_idx = 0
        while first_code_idx < len(raw_line) and raw_line[first_code_idx] in " \t}":
            first_code_idx += 1
        leading_closes = raw_line[:first_code_idx].count("}")
        if leading_closes:
            depth = max(0, depth - leading_closes)
            pop_scopes_above(depth)

        code_tail = raw_line[first_code_idx:].strip()
        rest_opens = raw_line[first_code_idx:].count("{")
        rest_closes = raw_line[first_code_idx:].count("}")

        if pending_scope and rest_opens == 0 and ";" in code_tail:
            pending_scope = None

        cls_scope = current_scope("class")
        func_scope = current_scope("func")
        cls_name = cls_scope["name"] if cls_scope else ""

        new_scope = None
        if code_tail:
            if lang in {"c_cpp", "java", "js_ts"} and re.match(r"^(?:\}\s*)?try\b", code_tail):
                new_scope = {"kind": "try", "has_state_or_cb": False}
            elif lang in {"c_cpp", "java", "js_ts"} and re.match(r"^(?:\}\s*)?catch\b", code_tail):
                new_scope = {"kind": "catch", "has_state_or_cb": False, "try_had_state_or_cb": False, "header_line": number, "header_expr": _norm_hazard_expr(code_tail), "owner": func_scope["owner"] if func_scope else cls_name}
            elif lang in {"java", "js_ts"} and re.match(r"^(?:\}\s*)?finally\b", code_tail):
                new_scope = {"kind": "finally", "has_state_or_cb": False, "try_had_state_or_cb": False, "header_line": number, "header_expr": _norm_hazard_expr(code_tail), "owner": func_scope["owner"] if func_scope else cls_name}
            elif cls_hit := _match_class_header(lang, code_tail):
                new_scope = {"kind": "class", "name": cls_hit}
            elif not func_scope and (fn_hit := _match_func_header(lang, code_tail, cls_name)):
                new_scope = {"kind": "func", **fn_hit, "has_state_or_cb": False, "defer_lines": []}
            if new_scope is not None:
                pending_scope = new_scope

        if rest_opens > 0:
            depth += rest_opens
            if pending_scope is not None:
                pending_scope["depth"] = depth - rest_opens + 1
                if pending_scope["kind"] in {"catch", "finally"}:
                    if recent_try_state and recent_try_state[0] == pending_scope["depth"]:
                        pending_scope["try_had_state_or_cb"] = recent_try_state[1]
                    recent_try_state = None
                else:
                    recent_try_state = None
                scopes.append(pending_scope)
                pending_scope = None
            else:
                recent_try_state = None

        func_scope = current_scope("func")
        cls_scope = current_scope("class")
        owner = func_scope["owner"] if func_scope else (cls_scope["name"] if cls_scope else "")
        expr = _norm_hazard_expr(code_tail or stripped)

        if func_scope and not func_scope["is_ctor"]:
            is_state_mut = False
            mut_prompt = "Instance or module state write; verify ordering relative to input validation, callbacks, and raised exceptions."
            if lang == "c_cpp":
                if re.search(r"(?:->|\bthis\s*->\s*|\bself\s*->\s*)[A-Za-z_]\w*(?:\[[^\]]*\])?\s*(?:[+\-*/%&|^]?=(?!=)|\+\+|--)", code_tail):
                    is_state_mut = True
                elif c_static_vars and any(
                    re.search(rf"\b{re.escape(var)}\b(?:\s*\[[^\]]*\])?\s*(?:[+\-*/%&|^]?=(?!=)|\+\+|--)", code_tail)
                    for var in c_static_vars
                ):
                    is_state_mut = True
                elif re.search(r"(?:->|\.)\s*(?:push_back|emplace_back|insert|erase|pop_back|clear|assign|resize|swap)\s*\(", code_tail):
                    is_state_mut = True
                    mut_prompt = "Container mutation on state; verify duplicate, removal, and iterator invalidation behavior."
                elif re.search(r"\b(?:memcpy|memmove|memset)\s*\(", code_tail):
                    is_state_mut = True
            elif lang == "java":
                cls_info = java_class_fields.get(cls_scope["name"], {"all": set(), "non_final": set()}) if cls_scope else {"all": set(), "non_final": set()}
                if re.search(r"\bthis\.[A-Za-z_]\w*(?:\[[^\]]*\])?\s*(?:[+\-*/%&|^]?=(?!=)|\+\+|--)", code_tail):
                    is_state_mut = True
                elif cls_info["non_final"] and any(
                    re.search(rf"(?<!\.)\b{re.escape(fld)}\b(?:\s*\[[^\]]*\])?\s*(?:[+\-*/%&|^]?=(?!=)|\+\+|--)", code_tail)
                    and not re.match(r"^(?:[A-Za-z_][\w.<>\[\]]*\s+)+" + re.escape(fld) + r"\b", code_tail)
                    for fld in cls_info["non_final"]
                ):
                    is_state_mut = True
                elif re.search(r"\bthis\.[A-Za-z_]\w*\.(?:add|addAll|put|putIfAbsent|putAll|remove|removeIf|clear|set|replace|compute|computeIfAbsent|computeIfPresent|merge|offer|poll|push|pop)\s*\(", code_tail):
                    is_state_mut = True
                    mut_prompt = "Instance collection or map mutation; verify duplicate, overwrite, and absent-key behavior."
                elif cls_info["all"] and any(
                    re.search(rf"\b{re.escape(fld)}\.(?:add|addAll|put|putIfAbsent|putAll|remove|removeIf|clear|set|replace|compute|computeIfAbsent|computeIfPresent|merge|offer|poll|push|pop)\s*\(", code_tail)
                    for fld in cls_info["all"]
                ):
                    is_state_mut = True
                    mut_prompt = "Instance collection or map mutation; verify duplicate, overwrite, and absent-key behavior."
            elif lang == "js_ts":
                if re.search(r"\bthis\.[A-Za-z_$][\w$]*(?:\[[^\]]*\])?\s*(?:[+\-*/%&|^]?=(?!=)|\+\+|--)|\bdelete\s+this\.[A-Za-z_$][\w$]*", code_tail):
                    is_state_mut = True
                elif re.search(r"\bthis\.[A-Za-z_$][\w$]*\.(?:push|unshift|pop|shift|splice|sort|reverse|set|delete|clear|add)\s*\(", code_tail):
                    is_state_mut = True
                    mut_prompt = "Instance collection or map mutation; verify duplicate, overwrite, and iteration ordering."
            elif lang == "go":
                recv = func_scope["receiver"]
                if recv and (
                    re.search(rf"\b{re.escape(recv)}\.[A-Za-z_]\w*(?:\[[^\]]*\])?\s*(?:[+\-*/%&|^]?=(?!=)|\+\+|--)", code_tail)
                    or re.search(rf"\bappend\s*\(\s*{re.escape(recv)}\.[A-Za-z_]\w*\s*,", code_tail)
                    or re.search(rf"\bdelete\s*\(\s*{re.escape(recv)}\.[A-Za-z_]\w*\s*,", code_tail)
                ):
                    is_state_mut = True
                elif go_pkg_vars and any(
                    re.search(rf"\b{re.escape(var)}\b(?:\[[^\]]*\])?\s*(?:[+\-*/%&|^]?=(?!=)|\+\+|--)", code_tail)
                    or re.search(rf"\b(?:append|delete)\s*\(\s*{re.escape(var)}\b", code_tail)
                    for var in go_pkg_vars
                ):
                    is_state_mut = True
            if is_state_mut:
                record(number, "state-mutation", expr, mut_prompt, owner)
                mark_state_or_cb()

        if func_scope:
            cb_fmt = _CB_PARAM_CALL_FMT[lang]
            if re.search(_CB_MEMBER_PATTERNS[lang], code_tail) or (
                func_scope["cb_params"] and any(re.search(cb_fmt.format(p=re.escape(p)), code_tail) for p in func_scope["cb_params"])
            ):
                record(number, "callback-or-reentrancy", expr, "External or registered callable invocation; verify reentrant state changes (such as self-unregister during callback), snapshot versus live iteration, and retry conditions.", owner)
                mark_state_or_cb()

            if lang == "c_cpp" and func_scope["has_state_or_cb"] and re.search(r"\bgoto\s+(?:err|error|fail|cleanup|out)\w*\b", code_tail):
                record(number, "exception-side-effect", expr, "Error-exit jump after stateful or callback operations; verify which prior state writes remain committed or rolled back on cleanup.", owner)
            elif lang == "go":
                if re.search(r"\brecover\s*\(", code_tail):
                    record(number, "exception-side-effect", expr, "Panic recovery path; verify which prior state writes remain committed and whether the error is surfaced.", owner)
                elif re.match(r"^defer\b", code_tail):
                    func_scope["defer_lines"].append((number, expr, owner))
                elif func_scope["has_state_or_cb"] and re.search(r"\bif\s+err\s*!=\s*nil\b", code_tail):
                    record(number, "exception-side-effect", expr, "Error path after stateful or callback operations; verify which prior state writes remain committed and whether retries or rollbacks occur.", owner)

        if re.search(_SENTINEL_PATTERNS[lang], code_tail) or (
            lang == "go" and func_scope and func_scope["ptr_params"]
            and any(re.search(rf"(?<![.\w])\b{re.escape(p)}\s*[!=]=\s*nil\b", code_tail) for p in func_scope["ptr_params"])
        ):
            record(number, "default-sentinel", expr, "Sentinel or explicit-omission check; verify how omitted arguments differ from explicit null/zero/empty values when defaults apply.", owner)

        if rest_closes:
            depth = max(0, depth - rest_closes)
            pop_scopes_above(depth)

    pop_scopes_above(0)


def decision_hazards_for_source(path, text, source_sha256):
    """Surface deterministic state-mutation, reentrancy, exception and sentinel clues."""
    hazards = []
    seen = set()

    def record(line, kind, expression, prompt, owner=""):
        key = (line, kind, expression)
        if key in seen:
            return
        seen.add(key)
        hazards.append({
            "id": "HAZ-" + digest(dump([path, owner, kind, line, expression]).encode())[:20],
            "path": path,
            "reference": f"{path}:L{line}",
            "line": line,
            "owner": owner,
            "kind": kind,
            "expression": expression,
            "prompt": prompt,
            "source_sha256": source_sha256,
        })

    if Path(path).suffix == ".py":
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return []

        class HazardVisitor(ast.NodeVisitor):
            def __init__(self):
                self.owner = []
                self.class_stack = []
                self.param_stack = []
                self.func_nodes = []

            def _current_owner(self):
                return ".".join(self.owner)

            def _current_methods(self):
                return self.class_stack[-1] if self.class_stack else set()

            def _current_params(self):
                return self.param_stack[-1] if self.param_stack else set()

            def _has_membership_guard(self, attr_name):
                if not self.func_nodes or not attr_name:
                    return False
                for node in ast.walk(self.func_nodes[-1]):
                    if isinstance(node, ast.Compare) and any(isinstance(op, (ast.In, ast.NotIn, ast.Eq, ast.NotEq)) for op in node.ops):
                        for sub in ast.walk(node):
                            if _self_attr_name(sub) == attr_name:
                                return True
                return False

            def visit_ClassDef(self, node):
                methods = {item.name for item in node.body if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))}
                self.owner.append(node.name)
                self.class_stack.append(methods)
                self.generic_visit(node)
                self.class_stack.pop()
                self.owner.pop()

            def visit_FunctionDef(self, node):
                params = {
                    arg.arg
                    for arg in (*getattr(node.args, "posonlyargs", ()), *node.args.args, *node.args.kwonlyargs)
                    if arg.arg not in {"self", "cls"}
                }
                if node.args.vararg and node.args.vararg.arg not in {"self", "cls"}:
                    params.add(node.args.vararg.arg)
                if node.args.kwarg and node.args.kwarg.arg not in {"self", "cls"}:
                    params.add(node.args.kwarg.arg)
                self.owner.append(node.name)
                self.param_stack.append(params)
                self.func_nodes.append(node)
                self.generic_visit(node)
                self.func_nodes.pop()
                self.param_stack.pop()
                self.owner.pop()

            visit_AsyncFunctionDef = visit_FunctionDef

            def visit_Assign(self, node):
                if (isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name)
                        and node.value.func.id == "object" and not node.value.args and not node.value.keywords):
                    record(
                        node.lineno,
                        "default-sentinel",
                        ast.unparse(node),
                        "Sentinel identity check; verify how omitted arguments differ from explicit None and explicit values when defaults later change.",
                        self._current_owner(),
                    )
                if self.func_nodes and not self._current_owner().endswith(".__init__") and _targets_self_state(node):
                    record(
                        node.lineno,
                        "state-mutation",
                        ast.unparse(node),
                        "Instance state write; verify ordering relative to input validation, callbacks, and raised exceptions.",
                        self._current_owner(),
                    )
                self.generic_visit(node)

            def visit_AnnAssign(self, node):
                if self.func_nodes and not self._current_owner().endswith(".__init__") and _targets_self_state(node):
                    record(
                        node.lineno,
                        "state-mutation",
                        ast.unparse(node),
                        "Instance state write; verify ordering relative to input validation, callbacks, and raised exceptions.",
                        self._current_owner(),
                    )
                self.generic_visit(node)

            def visit_AugAssign(self, node):
                if self.func_nodes and not self._current_owner().endswith(".__init__") and _targets_self_state(node):
                    record(
                        node.lineno,
                        "state-mutation",
                        ast.unparse(node),
                        "Instance state write; verify ordering relative to input validation, callbacks, and raised exceptions.",
                        self._current_owner(),
                    )
                self.generic_visit(node)

            def visit_Delete(self, node):
                if self.func_nodes and not self._current_owner().endswith(".__init__") and _targets_self_state(node):
                    record(
                        node.lineno,
                        "state-mutation",
                        ast.unparse(node),
                        "Instance state write; verify ordering relative to input validation, callbacks, and raised exceptions.",
                        self._current_owner(),
                    )
                self.generic_visit(node)

            def visit_Compare(self, node):
                if any(isinstance(op, (ast.Is, ast.IsNot)) for op in node.ops):
                    operands = [node.left, *node.comparators]
                    if any(isinstance(op, ast.Name) and op.id not in {"None", "True", "False"} for op in operands):
                        record(
                            node.lineno,
                            "default-sentinel",
                            ast.unparse(node),
                            "Sentinel identity check; verify how omitted arguments differ from explicit None and explicit values when defaults later change.",
                            self._current_owner(),
                        )
                self.generic_visit(node)

            def visit_Call(self, node):
                owner = self._current_owner()
                if (self.func_nodes and not owner.endswith(".__init__")
                        and isinstance(node.func, ast.Attribute) and node.func.attr in _MUTATING_COLLECTION_METHODS
                        and _is_self_attr_or_subscript(node.func.value)):
                    method = node.func.attr
                    attr_name = _self_attr_name(node.func.value)
                    if method in {"append", "extend", "insert"}:
                        prompt = ("Guarded collection insertion on instance state; verify duplicate versus distinct entry behavior."
                                  if self._has_membership_guard(attr_name)
                                  else "Unconditional collection append on instance state; verify duplicate registration/insertion cardinality and dispatch ordering.")
                    elif method in {"remove", "pop", "discard", "clear"}:
                        prompt = "Instance collection removal/reset; verify absent-key return value and effect on in-progress iteration."
                    else:
                        prompt = "Instance mapping mutation; verify overwrite precedence and existing-key preservation."
                    record(node.lineno, "state-mutation", ast.unparse(node), prompt, owner)
                if self.func_nodes and _is_callback_call(node, self._current_params(), self._current_methods()):
                    record(
                        node.lineno,
                        "callback-or-reentrancy",
                        ast.unparse(node),
                        "External or registered callable invocation; verify reentrant state changes (such as self-unregister during callback), snapshot versus live iteration, and retry conditions.",
                        owner,
                    )
                self.generic_visit(node)

            def visit_Try(self, node):
                params = self._current_params()
                methods = self._current_methods()
                has_state_or_cb = any(
                    _targets_self_state(sub) or _is_callback_call(sub, params, methods)
                    for branch in (*node.body, *node.handlers, *node.finalbody)
                    for sub in ast.walk(branch)
                )
                if has_state_or_cb:
                    for handler in node.handlers:
                        expr = "except " + (ast.unparse(handler.type) if handler.type else "Exception")
                        record(
                            handler.lineno,
                            "exception-side-effect",
                            expr,
                            "Exception path around stateful or callback operations; verify which prior state writes remain committed, whether retries stop when an entry is removed, and whether the exception propagates.",
                            self._current_owner(),
                        )
                self.generic_visit(node)

        HazardVisitor().visit(tree)
    else:
        lang = _hazard_language_for_suffix(Path(path).suffix)
        if lang in {"c_cpp", "java", "js_ts", "go"}:
            masked = assertion_code_mask(text, Path(path).suffix.lower()) or ""
            _scan_structured_brace_hazards(lang, text, masked, record)

    hazards.sort(key=lambda item: (item["line"], item["kind"], item["expression"]))
    return hazards


def discovery_scan(root, p, paths=None):
    """Produce source-only candidates, without reading the author's Spec or inventory."""
    all_sources = capability_sources(root, p)
    sources = all_sources if paths is None else {name: all_sources[name] for name in paths if name in all_sources}
    candidates, imports, limitations, hazards = [], [], [], []
    for path in sorted(sources):
        content = safe(root, path).read_bytes()
        if digest(content) != sources[path]:
            limitations.append({"path": path, "reason": "Source changed during scan; rerun before reviewing clues."})
            continue
        text = content.decode("utf-8", errors="replace")
        hazards.extend(decision_hazards_for_source(path, text, sources[path]))
        counts = {}
        def add(kind, line, expression, owner=""):
            key = dump([path, owner, kind, expression])
            counts[key] = counts.get(key, 0) + 1
            candidates.append({"id": "SRC-" + digest((key + str(counts[key])).encode())[:20],
                               "path": path, "reference": f"{path}:L{line}", "kind": kind,
                               "owner": owner, "expression": expression, "source_sha256": sources[path]})
        if Path(path).suffix == ".py":
            try:
                tree = ast.parse(text)
            except SyntaxError as exc:
                limitations.append({"path": path, "reason": "Python parse failed: " + str(exc)})
                continue
            class Visitor(ast.NodeVisitor):
                def __init__(self): self.owner = []
                def visit_FunctionDef(self, node):
                    self.owner.append(node.name)
                    add("entry", node.lineno, node.name, ".".join(self.owner))
                    self.generic_visit(node)
                    self.owner.pop()
                visit_AsyncFunctionDef = visit_FunctionDef
                def visit_ClassDef(self, node):
                    self.owner.append(node.name); self.generic_visit(node); self.owner.pop()
                def visit_If(self, node):
                    for outcome in ("true", "false"):
                        add("condition-" + outcome, node.lineno, ast.unparse(node.test), ".".join(self.owner))
                    self.generic_visit(node)
                def visit_Return(self, node):
                    expression = ast.unparse(node.value) if node.value else "None"
                    if isinstance(node.value, (ast.Compare, ast.BoolOp)):
                        for outcome in ("true", "false"):
                            add("return-" + outcome, node.lineno, expression, ".".join(self.owner))
                    else:
                        add("return", node.lineno, expression, ".".join(self.owner))
                    self.generic_visit(node)
                def visit_Raise(self, node):
                    add("exception", node.lineno, ast.unparse(node), ".".join(self.owner)); self.generic_visit(node)
                def visit_Import(self, node):
                    for alias in node.names: imports.append({"consumer": path, "module": alias.name, "reference": f"{path}:L{node.lineno}"})
                def visit_ImportFrom(self, node):
                    module = node.module or ""
                    if node.level:
                        parent = Path(path).parent
                        for _ in range(node.level - 1): parent = parent.parent
                        module = (parent.as_posix().replace("/", ".").strip(".") + "." + module).strip(".")
                    imports.append({"consumer": path, "module": module, "reference": f"{path}:L{node.lineno}"})
            Visitor().visit(tree)
        else:
            suffix = Path(path).suffix.lower()
            masked = assertion_code_mask(text, suffix)
            lang = _hazard_language_for_suffix(suffix)
            if lang in {"c_cpp", "java", "js_ts", "go"}:
                limitations.append({"path": path, "reason": "Lexical candidates and structured lexical decision_hazards only; inspect runtime enablement, dynamic dispatch and omitted constructs independently."})
            else:
                limitations.append({"path": path, "reason": "Lexical candidates only; structured decision_hazards are not implemented for this language — inspect runtime enablement, dynamic dispatch and omitted constructs independently."})
            for number, line in enumerate(physical_source_lines(masked or ""), 1):
                if re.search(r"\b(?:if|switch|case|return|throw|catch|register\w*|subscribe\w*|signal)\b", line):
                    add("lexical-path", number, line.strip())
                if re.search(r"^\s*#\s*(?:if|ifdef|ifndef|elif)\b", line):
                    add("build-selection", number, line.strip())
                if re.search(r"\b\w*(?:register|subscribe|publish|callback|handler|thread|executor|timer|schedule|audit|metric|migrat)\w*\s*\(", line, re.I):
                    add("registration-or-effect", number, line.strip())
                if re.search(r"^\s*#\s*define\b|\bstatic\s+final\b|\b(?:const|constexpr)\b.*=", line):
                    add("definition-needs-consumer", number, line.strip())
        if not any(item["path"] == path for item in candidates):
            add("source-review", 1, "Inspect observable effects/configuration and justify exclusions")
    modules = {str(Path(path).with_suffix("")).replace("/", "."): path for path in all_sources if path.endswith(".py")}
    edges = [{**item, "producer": modules[item["module"]], "kind": "import-candidate"}
             for item in imports if item["module"] in modules and modules[item["module"]] != item["consumer"]]
    return {"schema_version": 1, "status": "PENDING", "sources": sources, "candidates": candidates,
            "edges": edges, "limitations": limitations, "scope_findings": source_scope_findings(root, p),
            "decision_hazards": hazards,
            "meaning": "Source-only review candidates, not exhaustive behavior discovery or a verified call graph."}


def discovery_page(root, p, source, offset, limit, expected_index_sha256=None):
    """Page one stable source-only index; no review authority or unbounded clue expressions."""
    if offset < 0 or not 1 <= limit <= 256:
        raise KitError("Discovery page needs offset >= 0 and limit 1..256")
    scan = discovery_scan(root, p, [source])
    if source not in scan["sources"]:
        raise KitError("Discovery source must be a current production input")
    cues = sorted((source_review_cue(cue) for cue in scan["candidates"] + scan["decision_hazards"]),
                  key=lambda cue: (cue["line"], cue["id"]))
    production = capability_sources(root, p)
    if production.get(source) != scan["sources"][source]:
        raise KitError("Discovery source changed between clue and dependency scans; restart at offset 0")
    edges, limitations, _ = source_review_dependency_index(root, production, [source])
    relevant = [e for e in edges if e["consumer"] == source or source in e["candidate_producers"]]
    for path in sorted({source} | {path for edge in relevant for path in [edge["consumer"], *edge["candidate_producers"]]}):
        if not safe(root, path).is_file() or digest(safe(root, path).read_bytes()) != production.get(path):
            raise KitError("Discovery source or dependency changed during page assembly; restart at offset 0")
    for edge in relevant:
        cues.append({"id": edge["id"], "kind": "cross-source-edge", "path": source, "edge": edge})
    identity = digest(dump([scan["sources"], cues, scan["limitations"], limitations]).encode())
    if (offset and not expected_index_sha256) or (expected_index_sha256 and identity != expected_index_sha256):
        raise KitError("Discovery index changed or continuation lacks expected index SHA; restart at offset 0")
    end = offset + limit
    return {"schema_version": 1, "status": "PENDING", "source": source, "source_sha256": scan["sources"][source],
            "index_sha256": identity, "cues": cues[offset:end], "total": len(cues), "offset": offset,
            "next_offset": end if end < len(cues) else None, "cross_source_edge_count": len(relevant),
            "limitations": scan["limitations"] + limitations, "meaning": "Source-only navigation, not semantic coverage or a discovery review receipt."}


def source_slice_path(root, p, source):
    path = safe(root, source)
    if (repository_path(source).as_posix() != source or excluded(source, p) or not is_behavior(source, p)
            or not any(under(source, prefix) for prefix in p["source_paths"])
            or any(under(source, prefix) for prefix in p["test_paths"]) or not path.is_file()):
        raise KitError("Source slice must name a current production input")
    if not isinstance(root, LegacyFingerprintTree):
        listing = git(root, "ls-files", "-co", "--exclude-standard", "-z", "--", ":(literal)" + source, optional=True)
        if listing is None and git(root, "rev-parse", "--is-inside-work-tree", optional=True):
            raise KitError("Could not establish Git visibility for source slice")
        if listing is not None and source.encode("utf-8") not in listing.split(b"\0"):
            raise KitError("Source slice must name a Git-visible production input")
    return path


def source_slice_branches(source, text, start, end):
    """Pair syntactic alternatives without claiming dynamic reachability."""
    rows = []
    limitations = []
    if source.endswith(".py") and len(text.encode("utf-8")) <= 262144:
        try:
            tree = ast.parse(text)
        except (SyntaxError, RecursionError):
            tree = None
            limitations.append("Python AST unavailable; inspect source directly.")
        if tree is not None:
            for owner in ast.walk(tree):
                for label, statements in ast.iter_fields(owner):
                    if not isinstance(statements, list) or not all(isinstance(stmt, ast.stmt) for stmt in statements):
                        continue
                    for index, stmt in enumerate(statements):
                        if not isinstance(stmt, ast.If) or not start <= stmt.lineno <= end:
                            continue
                        def span(block):
                            return [block[0].lineno, block[-1].end_lineno] if block else None
                        guard = ast.get_source_segment(text, stmt.test) or ast.unparse(stmt.test)
                        rows.append({"kind": "python-guard-pair", "line": stmt.lineno,
                                     "guard": work_packet_text(guard, 256),
                                     "true_body": span(stmt.body), "false_body": span(stmt.orelse),
                                     "following_in_same_block": span(statements[index+1:index+2]),
                                     "meaning": "Syntactic ranges only; trace both alternatives, returns, raises, calls and effects, then record distinct reachable cases."})
    else:
        limitations.append("Lexical branch clues only; trace braces, build selection, callers and effects manually.")
    # These are strictly local textual navigation cues, not inferred branch outcomes.
    physical = physical_source_lines(text)
    for number in range(start, end + 1):
        line = physical[number-1]
        if re.search(r"\b(?:if|else|switch|case|return|raise|throw|catch|except|finally|for|while)\b", line):
            rows.append({"kind": "lexical-control", "line": number, "expression": work_packet_text(line, 256)})
    return sorted(rows, key=lambda row: (row["line"], row["kind"])), limitations


def baseline_source_slice(root, p, source, start=1, lines=80, expected_sha256=None):
    """Contiguous source-first walkthrough; no full-inventory rescan per page."""
    if start < 1 or not 1 <= lines <= 200:
        raise KitError("Source slice needs start >= 1 and lines 1..200")
    path = source_slice_path(root, p, source)
    data = path.read_bytes()
    identity = digest(data)
    if (start > 1 and not expected_sha256) or (expected_sha256 and identity != expected_sha256):
        raise KitError("Source changed or continuation lacks SHA; restart from line 1")
    try:
        if b"\0" in data: raise ValueError("binary")
        text = data.decode("utf-8")
    except (UnicodeDecodeError, ValueError):
        raise KitError("Source is not UTF-8; inspect with the appropriate local encoding")
    rows = physical_source_lines(text)
    if start > max(1, len(rows)):
        raise KitError("Source slice starts beyond EOF")
    selected = []
    budget = 32768
    for line in rows[start - 1:start - 1 + lines]:
        size = len(json.dumps(line, ensure_ascii=True).encode("utf-8")) + 64
        if size > budget:
            break
        selected.append(line)
        budget -= size
    end = start + len(selected) - 1
    hints, limitations = source_slice_branches(source, text, start, end)
    if digest(source_slice_path(root, p, source).read_bytes()) != identity:
        raise KitError("Source changed while assembling slice; restart from line 1")
    blocked = not selected and start <= len(rows)
    return {"status": "PENDING", "source": source, "source_sha256": identity,
            "start": start, "end": end, "total_lines": len(rows),
            "lines": [{"line": start + i, "text": value} for i, value in enumerate(selected)],
            "next_start": end + 1 if end < len(rows) and not blocked else None,
            "oversized_line": start if blocked else None,
            "decision_hints": hints[:64], "unshown_hint_count": max(0, len(hints) - 64),
            "limitations": limitations,
            "meaning": "Contiguous authoring context, not a review receipt. Compare each reachable guard and alternative; trace call/return and state changes before extracting a concrete case. If a line exceeds budget inspect it directly."}


def baseline_case_drafts(root, p, capability, offset=0, limit=32, expected_index_sha256=None):
    """Losslessly expose recorded source stimuli/outcomes as editable Scenario candidates."""
    if offset < 0 or not 1 <= limit <= 64:
        raise KitError("Case drafts need offset >= 0 and limit 1..64")
    record = read_json(safe(root, ".ai/capability-coverage-review.json"), {})
    # Require the same current reviewed map authority as frozen reader questions.
    questions = {q["id"]: q for q in readback_source_questions(root, p)}
    if not record:
        raise KitError("Record the current capability map before drafting cases")
    raw = safe(root, record["document"]).read_bytes()
    identity = digest(raw)
    index_identity = digest(dump([record, capability]).encode())
    if (identity != record.get("sha256") or (offset and not expected_index_sha256)
            or (expected_index_sha256 and expected_index_sha256 != index_identity)):
        raise KitError("Case draft map changed or continuation lacks SHA; restart at offset 0")
    items = json.loads(raw)["capabilities"]
    item = next((row for row in items if row["id"] == capability), None)
    if item is None:
        raise KitError("Unknown capability ID")
    def literal(value):
        # JSON strings keep explicit null/false/zero, empty and whitespace fields.
        # A backtick in an input cannot close the enclosing Markdown code span.
        return json.dumps(value, ensure_ascii=True, sort_keys=True).replace(chr(96), r"\u0060")
    result = []
    cases = item.get("source_cases", [])
    budget = 32768
    for case in cases[offset:offset+limit]:
        qid = "source-" + digest(dump([capability, case["id"]]).encode())[:24]
        question = questions[qid]
        fields = question.get("outcome_fields")
        if not fields:
            row = {"id": case["id"], "question": qid, "status": "SEMANTIC_REVIEW_REQUIRED",
                   "reason": "Legacy case: inspect this recorded map case and separate observable fields before drafting."}
            cost = len(json.dumps(row, ensure_ascii=True).encode()) + 32
            if cost > budget:
                break
            result.append(row)
            budget -= cost
            continue
        outcome = case["source_outcome"]
        check_readback_outcome_fields(question, outcome, "source_outcome")
        scenario = "Source case " + qid.removeprefix("source-")
        # Candidates are not emitted into native files or considered independently reviewed.
        body = [f"#### Scenario: {scenario}", f"- **WHEN** `{literal(question['stimulus'])}`"]
        for index, field in enumerate(fields):
            body.append(f"- **{'THEN' if index == 0 else 'AND'}** `{literal(field)}` is `{literal(outcome[field])}`")
        row = {"id": case["id"], "question": qid, "status": "AUTHOR_REVIEW_REQUIRED",
               "scenario": scenario, "scenario_candidate": "\n".join(body) + "\n",
               "source_reference": case["reference"]}
        cost = len(json.dumps(row, ensure_ascii=True).encode()) + 32
        if cost > budget:
            if not result:
                raise KitError(f"Case draft at offset {offset} exceeds output budget; inspect the registered case directly")
            break
        budget -= cost
        result.append(row)
    # The readback-question validation precedes rendering; recheck the independent
    # production snapshot as well as receipt and map after assembling this page.
    final_sources = capability_sources(root, p)
    if (final_sources != record.get("sources")
            or read_json(safe(root, ".ai/capability-coverage-review.json"), {}) != record
            or digest(safe(root, record["document"]).read_bytes()) != identity):
        raise KitError("Case draft source, review or map changed during assembly; restart at offset 0")
    end = offset + len(result)
    if not result and offset < len(cases):
        raise KitError(f"Case draft at offset {offset} exceeds output budget; inspect the registered case directly")
    requirements = item.get("requirements", [])
    response = {"status": "PENDING", "capability": capability, "requirements": requirements[:32],
            "unshown_requirement_count": max(0,len(requirements)-32),
            "map_sha256": identity, "index_sha256": index_identity, "offset": offset, "total": len(cases),
            "next_offset": end if end < len(cases) else None, "cases": result,
            "meaning": "Source-side authoring candidates, not inferred truth or semantic coverage. Preserve every decisive premise and observable field in the owning Spec; generalize only with separately checked source evidence. Do not give this output to the blind reader."}
    if len(dump(response).encode("utf-8")) > 65536:
        raise KitError("Case draft response exceeds total output budget; lower limit or inspect the registered capability map directly")
    return response


