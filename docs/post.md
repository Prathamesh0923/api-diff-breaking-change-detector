Adding an enum value is safe in a request and breaking in a response. Most API diff tools miss that.

I built a small Python CLI that compares two OpenAPI specs and labels every change as breaking, safe, or info. Run it as `python -m apidiff old.yaml new.yaml`. It can also be a CI gate: `--fail-on-breaking` exits 1, and output can be text, JSON or Markdown.

The interesting part was direction. A schema change means different things depending on who sends the data. Tightening a `maxLength` breaks clients sending requests, but loosening it breaks clients reading responses. So the schema differ takes a request/response flag, and each rule (enums, nullable, min/max limits, oneOf/anyOf, required properties) flips severity based on it.

The other problem was `$ref` and `allOf`. The differ follows local refs, merges allOf into one flat schema, and tracks visited ref pairs so recursive schemas don't loop forever.

It covers paths, parameters, request bodies, responses and security requirements, and has 13 unittest cases. Limits: local refs only, no remote ones.

Code is on my GitHub: github.com/Prathamesh0923

#OpenAPI #Python #APIDesign #DevTools #CI
