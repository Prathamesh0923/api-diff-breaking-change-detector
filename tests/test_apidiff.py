import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from apidiff import diff_specs, Severity  # noqa: E402
from apidiff.cli import main  # noqa: E402

B, S, I = Severity.BREAKING, Severity.SAFE, Severity.INFO


def spec(paths=None, schemas=None):
    return {"openapi": "3.0.0", "paths": paths or {}, "components": {"schemas": schemas or {}}}


def op(params=None, body=None, resp=None, **kw):
    o = {"responses": resp or {"200": {"description": "ok"}}, **kw}
    if params:
        o["parameters"] = params
    if body:
        o["requestBody"] = body
    return o


def json_resp(schema, code="200"):
    return {code: {"description": "x", "content": {"application/json": {"schema": schema}}}}


def codes(changes, sev=None):
    return {c.code for c in changes if sev is None or c.severity is sev}


class DiffTests(unittest.TestCase):
    def test_path_and_operation(self):
        old = spec({"/a": {"get": op(), "post": op()}, "/b": {"get": op()}})
        new = spec({"/a": {"get": op(), "put": op()}, "/c": {"get": op()}})
        ch = diff_specs(old, new)
        self.assertEqual(codes(ch, B), {"path-removed", "operation-removed"})
        self.assertEqual(codes(ch, S), {"path-added", "operation-added"})

    def test_identical_has_no_changes(self):
        s = spec({"/a": {"get": op()}})
        self.assertEqual(diff_specs(s, s), [])

    def test_parameters(self):
        q = lambda n, r=False, t="string": {"name": n, "in": "query", "required": r, "schema": {"type": t}}
        old = spec({"/a": {"get": op([q("x"), q("y"), q("z", True)])}})
        new = spec({"/a": {"get": op([q("x", True), q("z", False), q("w", True), q("v")])}})
        ch = diff_specs(old, new)
        self.assertEqual(codes(ch, B), {"param-now-required", "param-added-required"})
        self.assertEqual(codes(ch, S), {"param-now-optional", "param-added-optional", "param-removed"})

    def test_param_type_change_breaking(self):
        q = lambda t: {"name": "x", "in": "query", "schema": {"type": t}}
        ch = diff_specs(spec({"/a": {"get": op([q("string")])}}), spec({"/a": {"get": op([q("integer")])}}))
        self.assertEqual(codes(ch, B), {"type-changed"})

    def test_request_vs_response_direction_for_enum(self):
        old_s = {"type": "string", "enum": ["a", "b"]}
        new_s = {"type": "string", "enum": ["a", "b", "c"]}
        body = lambda s: {"content": {"application/json": {"schema": s}}}
        req = diff_specs(spec({"/a": {"post": op(body=body(old_s))}}), spec({"/a": {"post": op(body=body(new_s))}}))
        self.assertEqual(codes(req, S), {"enum-value-added"})
        res = diff_specs(spec({"/a": {"get": op(resp=json_resp(old_s))}}),
                         spec({"/a": {"get": op(resp=json_resp(new_s))}}))
        self.assertEqual(codes(res, B), {"enum-value-added"})

    def test_response_property_removed_and_ref(self):
        old = spec({"/a": {"get": op(resp=json_resp({"$ref": "#/components/schemas/P"}))}},
                   {"P": {"type": "object", "required": ["id"],
                          "properties": {"id": {"type": "integer"}, "n": {"type": "string"}}}})
        new = spec({"/a": {"get": op(resp=json_resp({"$ref": "#/components/schemas/P"}))}},
                   {"P": {"type": "object", "properties": {"id": {"type": "string"}}}})
        ch = diff_specs(old, new)
        self.assertEqual(codes(ch, B), {"property-removed", "type-changed", "property-now-optional"})

    def test_request_new_required_property(self):
        mk = lambda props, req: {"content": {"application/json": {"schema": {
            "type": "object", "required": req, "properties": props}}}}
        old = spec({"/a": {"post": op(body=mk({"a": {"type": "string"}}, ["a"]))}})
        new = spec({"/a": {"post": op(body=mk({"a": {"type": "string"}, "b": {"type": "string"}}, ["a", "b"]))}})
        self.assertEqual(codes(diff_specs(old, new), B), {"property-added-required"})

    def test_constraints_direction(self):
        mk = lambda m: {"content": {"application/json": {"schema": {"type": "string", "maxLength": m}}}}
        ch = diff_specs(spec({"/a": {"post": op(body=mk(10))}}), spec({"/a": {"post": op(body=mk(5))}}))
        self.assertEqual(codes(ch, B), {"maxLength-changed"})
        ch = diff_specs(spec({"/a": {"post": op(body=mk(5))}}), spec({"/a": {"post": op(body=mk(10))}}))
        self.assertEqual(codes(ch, S), {"maxLength-changed"})

    def test_response_removed_and_deprecated(self):
        old = spec({"/a": {"get": op(resp={"200": {"description": "x"}, "404": {"description": "x"}})}})
        new = spec({"/a": {"get": op(resp={"404": {"description": "x"}}, deprecated=True)}})
        ch = diff_specs(old, new)
        self.assertIn("response-removed", codes(ch, B))
        self.assertIn("operation-deprecated", codes(ch, I))

    def test_security_added(self):
        old = spec({"/a": {"get": op()}})
        new = spec({"/a": {"get": op(security=[{"key": []}])}})
        self.assertEqual(codes(diff_specs(old, new), B), {"security-added"})

    def test_recursive_schema_terminates(self):
        sch = {"Node": {"type": "object", "properties": {"next": {"$ref": "#/components/schemas/Node"},
                                                         "v": {"type": "string"}}}}
        s = spec({"/a": {"get": op(resp=json_resp({"$ref": "#/components/schemas/Node"}))}}, sch)
        self.assertEqual(diff_specs(s, s), [])


class CliTests(unittest.TestCase):
    ex = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples")

    def test_exit_codes(self):
        v1, v2 = os.path.join(self.ex, "v1.yaml"), os.path.join(self.ex, "v2.yaml")
        self.assertEqual(main([v1, v1, "--fail-on-breaking"]), 0)
        self.assertEqual(main([v1, v2, "--fail-on-breaking", "-f", "json"]), 1)
        self.assertEqual(main([v1, "/nonexistent.yaml"]), 2)

    def test_json_spec_and_bad_doc(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.json")
            open(p, "w").write('{"foo": 1}')
            self.assertEqual(main([p, p]), 2)


if __name__ == "__main__":
    unittest.main()
