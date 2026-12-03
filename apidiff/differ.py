from .loader import resolve_ref
from .model import Change, Severity as S

METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")


class Differ:
    def __init__(self, old, new):
        self.old, self.new = old, new
        self.changes = []

    def add(self, sev, code, loc, msg):
        self.changes.append(Change(sev, code, loc, msg))

    # ---- helpers -------------------------------------------------------
    def deref(self, spec, node, seen=()):
        """Follow $ref chains; returns (node, ref_id or None)."""
        ref = None
        while isinstance(node, dict) and "$ref" in node:
            ref = node["$ref"]
            if ref in seen:
                return {}, ref
            seen += (ref,)
            node = resolve_ref(spec, ref)
        return (node if isinstance(node, dict) else {}), ref

    def run(self):
        op, np = self.old.get("paths") or {}, self.new.get("paths") or {}
        for path in sorted(set(op) | set(np)):
            if path not in np:
                self.add(S.BREAKING, "path-removed", path, f"Path {path} was removed")
            elif path not in op:
                self.add(S.SAFE, "path-added", path, f"Path {path} was added")
            else:
                self.diff_path(path, op[path] or {}, np[path] or {})
        self.diff_security("API", self.old.get("security"), self.new.get("security"))
        return self.changes

    # ---- paths / operations -------------------------------------------
    def diff_path(self, path, o, n):
        o, _ = self.deref(self.old, o)
        n, _ = self.deref(self.new, n)
        for m in METHODS:
            loc = f"{m.upper()} {path}"
            if m in o and m not in n:
                self.add(S.BREAKING, "operation-removed", loc, "Operation was removed")
            elif m in n and m not in o:
                self.add(S.SAFE, "operation-added", loc, "Operation was added")
            elif m in o and m in n:
                self.diff_operation(loc, o, n, m)

    def diff_operation(self, loc, op_path, np_path, m):
        oo, no = op_path[m] or {}, np_path[m] or {}
        if not oo.get("deprecated") and no.get("deprecated"):
            self.add(S.INFO, "operation-deprecated", loc, "Operation was marked deprecated")
        if oo.get("operationId") != no.get("operationId"):
            self.add(S.INFO, "operation-id-changed", loc,
                     f"operationId changed {oo.get('operationId')!r} -> {no.get('operationId')!r}")
        # parameters (path-level + operation-level, op overrides)
        self.diff_params(loc, self.params(self.old, op_path.get("parameters"), oo.get("parameters")),
                         self.params(self.new, np_path.get("parameters"), no.get("parameters")))
        self.diff_body(loc, oo.get("requestBody"), no.get("requestBody"))
        self.diff_responses(loc, oo.get("responses") or {}, no.get("responses") or {})
        if "security" in oo or "security" in no:
            self.diff_security(loc, oo.get("security", self.old.get("security")),
                               no.get("security", self.new.get("security")))

    def params(self, spec, *lists):
        out = {}
        for lst in lists:
            for p in lst or []:
                p, _ = self.deref(spec, p)
                if p.get("name"):
                    out[(p.get("in"), p["name"])] = p
        return out

    def param_schema(self, spec, p):
        s = p.get("schema")
        if s is None and "type" in p:  # swagger 2
            s = {k: v for k, v in p.items() if k in ("type", "format", "enum", "items")}
        return s or {}

    def diff_params(self, loc, o, n):
        for key in sorted(set(o) | set(n), key=str):
            l = f"{loc} > param {key[0]}:{key[1]}"
            if key not in n:
                self.add(S.BREAKING if key[0] == "path" else S.SAFE, "param-removed", l,
                         "Parameter was removed" + ("" if key[0] == "path" else " (clients sending it may be ignored)"))
            elif key not in o:
                if n[key].get("required"):
                    self.add(S.BREAKING, "param-added-required", l, "New required parameter")
                else:
                    self.add(S.SAFE, "param-added-optional", l, "New optional parameter")
            else:
                ro, rn = bool(o[key].get("required")), bool(n[key].get("required"))
                if not ro and rn:
                    self.add(S.BREAKING, "param-now-required", l, "Parameter became required")
                elif ro and not rn:
                    self.add(S.SAFE, "param-now-optional", l, "Parameter became optional")
                self.diff_schema(l, self.param_schema(self.old, o[key]),
                                 self.param_schema(self.new, n[key]), "request", ())

    # ---- bodies / responses -------------------------------------------
    def diff_body(self, loc, o, n):
        l = f"{loc} > request body"
        o = self.deref(self.old, o)[0] if o else None
        n = self.deref(self.new, n)[0] if n else None
        if o is None and n is None:
            return
        if o is None:
            sev = S.BREAKING if n.get("required") else S.SAFE
            self.add(sev, "body-added-required" if sev is S.BREAKING else "body-added-optional", l,
                     "Request body was added" + (" and is required" if n.get("required") else ""))
            return
        if n is None:
            self.add(S.SAFE, "body-removed", l, "Request body was removed")
            return
        if not o.get("required") and n.get("required"):
            self.add(S.BREAKING, "body-now-required", l, "Request body became required")
        elif o.get("required") and not n.get("required"):
            self.add(S.SAFE, "body-now-optional", l, "Request body became optional")
        self.diff_content(l, o.get("content") or {}, n.get("content") or {}, "request")

    def diff_content(self, loc, o, n, direction):
        for mt in sorted(set(o) | set(n)):
            l = f"{loc} [{mt}]"
            if mt not in n:
                # request: server stops accepting -> breaking; response: client may expect it
                self.add(S.BREAKING, "media-type-removed", l, "Media type was removed")
            elif mt not in o:
                self.add(S.SAFE, "media-type-added", l, "Media type was added")
            else:
                self.diff_schema(l, (o[mt] or {}).get("schema") or {}, (n[mt] or {}).get("schema") or {},
                                 direction, ())

    def diff_responses(self, loc, o, n):
        for code in sorted(set(map(str, o)) | set(map(str, n))):
            l = f"{loc} > response {code}"
            ro = o.get(code, o.get(int(code) if code.isdigit() else code))
            rn = n.get(code, n.get(int(code) if code.isdigit() else code))
            if ro is None:
                self.add(S.SAFE, "response-added", l, "Response was added")
            elif rn is None:
                sev = S.BREAKING if code.startswith("2") else S.INFO
                self.add(sev, "response-removed", l, "Response was removed")
            else:
                ro, rn = self.deref(self.old, ro)[0], self.deref(self.new, rn)[0]
                self.diff_content(l, ro.get("content") or {}, rn.get("content") or {}, "response")
                if ro.get("schema") or rn.get("schema"):  # swagger 2
                    self.diff_schema(l, ro.get("schema") or {}, rn.get("schema") or {}, "response", ())

    def diff_security(self, loc, o, n):
        if o is None and n is None:
            return
        def names(x):
            return {frozenset(r) for r in (x or [])}
        so, sn = names(o), names(n)
        if not o and n:
            self.add(S.BREAKING, "security-added", loc, "Authentication requirement was added")
        elif o and not n:
            self.add(S.SAFE, "security-removed", loc, "Authentication requirement was removed")
        elif o and n:
            added = sn - so
            if added and not any(a in so for a in sn):
                self.add(S.BREAKING, "security-changed", loc, "Authentication schemes changed")
            elif sn < so:
                self.add(S.BREAKING, "security-narrowed", loc, "Some accepted authentication alternatives were removed")
            elif added:
                self.add(S.SAFE, "security-widened", loc, "More authentication alternatives accepted")

    # ---- schemas -------------------------------------------------------
    def flatten(self, spec, schema, seen=()):
        """Deref and merge allOf into a single dict."""
        schema, ref = self.deref(spec, schema)
        if "allOf" in schema:
            merged = {k: v for k, v in schema.items() if k != "allOf"}
            props, req = dict(merged.get("properties") or {}), list(merged.get("required") or [])
            for sub in schema["allOf"]:
                f = self.flatten(spec, sub, seen)
                for k, v in f.items():
                    if k == "properties":
                        props.update(v)
                    elif k == "required":
                        req += v
                    else:
                        merged.setdefault(k, v)
            if props:
                merged["properties"] = props
            if req:
                merged["required"] = req
            return merged
        return schema

    def diff_schema(self, loc, o, n, d, seen):
        key = (id(o), id(n))
        if key in seen:
            return
        seen += (key,)
        # Use ref names as cycle guard too
        _, ro = self.deref(self.old, o)
        _, rn = self.deref(self.new, n)
        if ro and rn and (("ref", ro, rn) in seen):
            return
        if ro and rn:
            seen += (("ref", ro, rn),)
        o, n = self.flatten(self.old, o), self.flatten(self.new, n)
        if not o and not n:
            return
        to, tn = o.get("type"), n.get("type")
        if to != tn and (to or tn):
            if to is None:  # constraint added on previously untyped schema
                sev = S.BREAKING if d == "request" else S.SAFE
            elif tn is None:
                sev = S.SAFE if d == "request" else S.BREAKING
            elif d == "request" and to == "integer" and tn == "number":
                sev = S.SAFE
            elif d == "response" and to == "integer" and tn == "number":
                sev = S.BREAKING
            else:
                sev = S.BREAKING
            self.add(sev, "type-changed", loc, f"Type changed {to} -> {tn}")
            return
        if o.get("format") != n.get("format"):
            self.add(S.BREAKING, "format-changed", loc, f"Format changed {o.get('format')} -> {n.get('format')}")
        if bool(o.get("nullable")) != bool(n.get("nullable")):
            to_null = bool(n.get("nullable"))
            bad = (d == "response") == to_null
            self.add(S.BREAKING if bad else S.SAFE, "nullable-changed", loc,
                     "Became nullable" if to_null else "No longer nullable")
        self.diff_enum(loc, o, n, d)
        self.diff_constraints(loc, o, n, d)
        if tn == "array" or "items" in o or "items" in n:
            self.diff_schema(loc + " items", o.get("items") or {}, n.get("items") or {}, d, seen)
        self.diff_object(loc, o, n, d, seen)
        for kw in ("oneOf", "anyOf"):
            lo, ln = o.get(kw) or [], n.get(kw) or []
            if len(lo) != len(ln):
                shrunk = len(ln) < len(lo)
                bad = shrunk if d == "request" else not shrunk
                self.add(S.BREAKING if bad else S.SAFE, f"{kw}-changed", loc,
                         f"{kw} options {len(lo)} -> {len(ln)}")
            for i, (a, b) in enumerate(zip(lo, ln)):
                self.diff_schema(f"{loc} {kw}[{i}]", a, b, d, seen)

    def diff_enum(self, loc, o, n, d):
        eo, en = o.get("enum"), n.get("enum")
        if eo is None and en is None:
            return
        if eo is None:
            self.add(S.BREAKING if d == "request" else S.SAFE, "enum-added", loc, "Enum restriction added")
            return
        if en is None:
            self.add(S.SAFE if d == "request" else S.BREAKING, "enum-removed", loc, "Enum restriction removed")
            return
        removed, added = [v for v in eo if v not in en], [v for v in en if v not in eo]
        if removed:
            self.add(S.BREAKING if d == "request" else S.SAFE, "enum-value-removed", loc,
                     f"Enum value(s) removed: {removed}")
        if added:
            self.add(S.SAFE if d == "request" else S.BREAKING, "enum-value-added", loc,
                     f"Enum value(s) added: {added}")

    LIMITS = {  # keyword: True if an increase is a tightening
        "minimum": True, "minLength": True, "minItems": True, "minProperties": True,
        "exclusiveMinimum": True,
        "maximum": False, "maxLength": False, "maxItems": False, "maxProperties": False,
        "exclusiveMaximum": False,
    }

    def diff_constraints(self, loc, o, n, d):
        for kw, inc_tightens in self.LIMITS.items():
            a, b = o.get(kw), n.get(kw)
            if a == b or isinstance(a, bool) or isinstance(b, bool):
                continue
            if a is None or b is None:
                tighter = b is not None
            elif not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
                continue
            else:
                tighter = (b > a) == inc_tightens
            # request: tighter is breaking. response: looser is breaking.
            bad = tighter if d == "request" else not tighter
            self.add(S.BREAKING if bad else S.SAFE, f"{kw}-changed", loc, f"{kw} changed {a} -> {b}")
        if o.get("pattern") != n.get("pattern"):
            self.add(S.BREAKING, "pattern-changed", loc, f"pattern changed {o.get('pattern')!r} -> {n.get('pattern')!r}")

    def diff_object(self, loc, o, n, d, seen):
        po, pn = o.get("properties") or {}, n.get("properties") or {}
        ro, rn = set(o.get("required") or []), set(n.get("required") or [])
        for name in sorted(set(po) | set(pn)):
            l = f"{loc}.{name}"
            if name not in pn:
                if d == "response":
                    self.add(S.BREAKING, "property-removed", l, "Response property was removed")
                else:
                    self.add(S.BREAKING if name in ro else S.INFO, "property-removed", l,
                             "Request property was removed")
            elif name not in po:
                if d == "request" and name in rn:
                    self.add(S.BREAKING, "property-added-required", l, "New required request property")
                else:
                    self.add(S.SAFE, "property-added", l, "Property was added")
            else:
                self.diff_schema(l, po[name], pn[name], d, seen)
                if name not in ro and name in rn:
                    self.add(S.BREAKING if d == "request" else S.SAFE, "property-now-required", l,
                             "Property became required")
                elif name in ro and name not in rn:
                    self.add(S.SAFE if d == "request" else S.BREAKING, "property-now-optional", l,
                             "Property became optional")
        ao, an = o.get("additionalProperties", True), n.get("additionalProperties", True)
        if d == "request" and ao is not False and an is False:
            self.add(S.BREAKING, "additional-properties-forbidden", loc, "additionalProperties set to false")


def diff_specs(old, new):
    """Return a list of Change objects describing old -> new."""
    return Differ(old, new).run()
