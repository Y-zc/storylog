<!-- Generated from docs/check-codes.md by scripts/snippets.py. Do not edit: change the page or the usage tests, then run `python scripts/snippets.py sync`. -->

# Check codes

The taxonomy and flow codes are raised by `EventRegistry` when it is built, as a `TaxonomyError` listing every finding. The call-site and coverage codes come from `check_package` and `storylog check`, which read source code without running it. Findings print as `path:line: CODE severity: message`.

| Code | Severity | Finding | Usual fix |
| --- | --- | --- | --- |
| EL100 | error | A class's annotations cannot be resolved | Import the dimension types the class uses |
| EL101 | error | An event name does not match the naming pattern | Use dotted lowercase: `namespace.thing.happened` |
| EL102 | error | Two event classes share a name | Rename one; names are unique across the taxonomy |
| EL103 | error | A field is not annotated with a `Dimension` | Declare a dimension and use it |
| EL104 | error | A field's name differs from its dimension's name | Rename the field to the dimension's name |
| EL105 | error | A dimension is used with a different type or definition elsewhere | Reuse the one declared dimension |
| EL106 | error | Two dimensions are written under the same key | Change a name or an alias |
| EL201 | error | A logger receives a plain string | Log an event instead |
| EL202 | error | A logged event is not defined under the taxonomy package | Move the event into the taxonomy |
| EL203 | warning | The logged message cannot be verified | Construct the event in the logger call, or in a local name that only ever holds that one event class, such as `event = OrderPlaced(...)` |
| EL204 | error | Positional arguments follow the event | Make them event fields |
| EL205 | error | An event is logged at another level than its own | Use the declared level, or split the event |
| EL206 | error | An abstract event is logged | Log a named subclass |
| EL301 | warning | An event is never logged in the package | Log it, delete it, or list it in `unlogged` with a reason |
| EL302 | warning | An `unlogged` entry is unknown or the event is logged after all | Remove the entry |
| EL401 | error | A flow mentions an event outside the taxonomy | Register the event, or fix the flow |
| EL402 | error | A flow's case dimension is declared by no event or context | Use a dimension the taxonomy declares |
| EL403 | error | An event in a flow lacks the case field and no context provides it | Add the field, or a context with it |
| EL404 | error | Two flows share a name | Rename one |

`report.ok` is false when there are errors; warnings are reported but pass, unless the command line runs with `--strict`. How to run the checks from a test and from the command line is in the testing recipe. To run them on every commit and pull request, see Pre-commit and CI.
