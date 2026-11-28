# Agent Investigation Log: Jinja Issue #2069

## Overview
- **Issue**: GitHub Issue #2069 in `pallets/jinja` (regression introduced in Jinja 3.1.5, present in 3.1.6).
- **Symptom**: `jinja2.meta.find_undeclared_variables()` incorrectly flags variables assigned in every branch of a conditional (`if` / `elif` / `else`) statement as undeclared variables.
- **Reference**: https://github.com/pallets/jinja/issues/2069
- **Constraint**: STRICT CONSTRAINT followed — no source code or tests were modified or created.

---

## 1. Investigation Trace: Files and Symbols Searched

### Files Inspected
1. `src/jinja2/meta.py`
   - `find_undeclared_variables(ast)`: Entry-point introspection function.
   - `TrackingCodeGenerator`: Subclass of `compiler.CodeGenerator` overriding `enter_frame` and `write`.
2. `src/jinja2/idtracking.py`
   - `VAR_LOAD_PARAMETER`, `VAR_LOAD_RESOLVE`, `VAR_LOAD_ALIAS`, `VAR_LOAD_UNDEFINED`: Load action constants.
   - `Symbols`: Class managing identifiers (`refs`), load instructions (`loads`), and stores (`stores`) for a frame.
   - `Symbols.analyze_node(node)`: Initiates visitor traversal over an AST node.
   - `Symbols.store(name)`: Tracks variable assignment; defaults to `VAR_LOAD_UNDEFINED` if not previously referenced.
   - `Symbols.load(name)`: Tracks variable lookup; registers `VAR_LOAD_RESOLVE` if not previously defined.
   - `Symbols.branch_update(branch_symbols)`: Merges branch symbols back into parent frame symbols after conditional constructs.
   - `RootVisitor`: NodeVisitor that delegates statements to `FrameSymbolVisitor`.
   - `FrameSymbolVisitor`: Traverses expressions and statements within a frame.
   - `FrameSymbolVisitor.visit_Name(node)`: Dispatches to `symbols.store()`, `load()`, or `declare_parameter()`.
   - `FrameSymbolVisitor.visit_Assign(node)`: Traverses assign target and value.
   - `FrameSymbolVisitor.visit_If(node)`: Analyzes condition, body, elif branches, and else branch, calling `branch_update`.
3. `src/jinja2/compiler.py`
   - `CodeGenerator`: Base visitor generating Python source code for AST nodes.
   - `CodeGenerator.visit_Template(node, frame)`: Creates root `Frame`, executes `frame.symbols.analyze_node(node)`, and calls `enter_frame(frame)`.
   - `CodeGenerator.visit_If(node, frame)`: Emits Python `if`, `elif`, and `else` blocks using `frame.soft()`.
   - `CodeGenerator.enter_frame(frame)`: Emits variable initialization statements based on `frame.symbols.loads`.
   - `Frame`: Scope data structure holding `symbols: Symbols`, parent pointers, and frame flags.
4. `src/jinja2/parser.py`
   - `Parser.parse()` & `Parser.subparse()`: Parses token streams into AST nodes.
   - `Parser.parse_if()`: Parses `{% if %}`, `{% elif %}`, `{% else %}`, and `{% endif %}` into `nodes.If`.
5. `src/jinja2/nodes.py`
   - `Template`, `If`, `Assign`, `Name`, `Output`, `Compare`, `Const`: AST node structures.
6. `src/jinja2/environment.py`
   - `Environment.parse()` & `Environment._parse()`: Public and internal entry points for parsing template source into AST.
   - `Environment.lex()`: Tokenizes template source code.
7. `src/jinja2/lexer.py`
   - `Lexer.tokenize()`: Lexer generating `TokenStream`.
8. `tests/test_regression.py`
   - `test_load_parameter_when_set_in_all_if_branches`: Regression test added in commit `66587ce9` for issue #1253.
9. `tests/test_api.py`
   - Existing unit tests for `meta.find_undeclared_variables`.

### Git Commits & History Inspected
- `git log -S "branch_update" -p src/jinja2/idtracking.py`
- Commit `66587ce989e5a478e0bb165371fa2b9d42b7040f`:
  - Title: *"Fix bug where set would sometimes fail within if"* (Fix for issue #1253 / PR #1665 in Jinja 3.1.5).
  - Modified `src/jinja2/idtracking.py:Symbols.branch_update()`.
- Commit `86f1432cf8dc7d81cf792e8e3f7ef6394e2231cf`:
  - Reversion/historical commit displaying the original 3.1.4 implementation of `branch_update`.

---

## 2. Initial Hypotheses and Findings

### Hypothesis 1: `meta.py` implements its own custom AST traversal to discover undeclared variables
- **Initial Thought**: Variable declaration analysis was assumed to be implemented as a dedicated static analysis visitor in `src/jinja2/meta.py` (e.g., traversing AST and maintaining a scope set).
- **Finding (Dead End)**: `meta.py` does not perform AST analysis itself. Instead, it subclasses `CodeGenerator` as `TrackingCodeGenerator` ("We abuse the code generator for introspection"). It reuses the compiler's `Frame` and `Symbols` analysis in `idtracking.py`. Specifically, `TrackingCodeGenerator.enter_frame` inspects `frame.symbols.loads`: any identifier marked with load action `"resolve"` that is not in `environment.globals` is deemed undeclared.
- **Conclusion**: The bug is not in `meta.py`; it is in the symbol resolution logic inside `idtracking.py`.

### Hypothesis 2: Conditional blocks (`{% if %}`) create isolated/scoped frames that hide assignments from outer scopes
- **Initial Thought**: Variables assigned inside `{% if %}` blocks might be getting treated as scoped variables that are destroyed upon leaving the `if` block, preventing the outer scope from seeing their assignment.
- **Finding (Dead End)**: Jinja `if` blocks do NOT introduce a new Python scope or isolated `Frame`. In `compiler.py`, `visit_If` uses `frame.soft()`, which shares `frame.symbols` and context with the parent frame. Jinja explicitly intends for variables set inside `{% if %}` to persist in the template context unless shadowed or isolated by macros/blocks.

### Hypothesis 3: Commit `66587ce9` (Issue #1253) introduced a regression in `branch_update`
- **Initial Thought**: The regression in Jinja 3.1.5 occurred because `Symbols.branch_update` unconditionally marks branch-stored variables as `VAR_LOAD_RESOLVE`.
- **Finding (Confirmed)**:
  - In Jinja <= 3.1.4:
    ```python
    for name, branch_count in stores.items():
        if branch_count == len(branch_symbols):
            continue
        ...
        self.loads[target] = (VAR_LOAD_RESOLVE, name)
    ```
    If a variable was stored in all branches (`branch_count == len(branch_symbols)`), `branch_update` skipped setting `self.loads[target] = (VAR_LOAD_RESOLVE, name)`. It remained `(VAR_LOAD_UNDEFINED, None)`.
  - Issue #1253 occurred when a variable was referenced *before* assignment in one branch (`{{ a.b }}{% set a = 1 %}`) but only assigned in other branches. In 3.1.4, when `branch_symbols` were merged:
    `self.loads.update(sym.loads)`
    A subsequent branch's `VAR_LOAD_UNDEFINED` overwrote the earlier branch's `VAR_LOAD_RESOLVE`. Because `branch_count == len(branch_symbols)` caused `branch_update` to skip resetting `loads[target]`, the variable remained `VAR_LOAD_UNDEFINED` (`missing`), crashing at runtime when `a.b` was evaluated.
  - To fix #1253 in commit `66587ce9`, the author completely removed `if branch_count == len(branch_symbols): continue` and unconditionally set:
    `self.loads[target] = (VAR_LOAD_RESOLVE, name)` for all stored variables.
  - As a result, *every* variable assigned in conditional branches is forced into `VAR_LOAD_RESOLVE` (meaning "fetch from context at runtime").
  - In `TrackingCodeGenerator.enter_frame`, any variable with `action == "resolve"` is added to `undeclared_identifiers`. Thus, variables assigned in all branches are incorrectly reported as undeclared!

### Hypothesis 4: Asymmetry in `FrameSymbolVisitor.visit_If` AST handling
- **Initial Thought**: Does `branch_update` receive the right number of branches when `elif` is present or absent?
- **Finding (Confirmed)**:
  - In `src/jinja2/parser.py:parse_if()`:
    An `If` statement AST has:
    - `node.body`: statements in the `if` body.
    - `node.elif_`: list of `nodes.If` nodes (one per `elif`).
    - `node.else_`: statements in the `else` body (or empty list if no `else`).
  - In `src/jinja2/idtracking.py:visit_If()`:
    ```python
    body_symbols = inner_visit(node.body)
    elif_symbols = inner_visit(node.elif_)
    else_symbols = inner_visit(node.else_ or ())
    self.symbols.branch_update([body_symbols, elif_symbols, else_symbols])
    ```
  - `branch_update` is always passed exactly 3 symbol sets `[body_symbols, elif_symbols, else_symbols]`.
  - If a template has only `{% if %}` and `{% else %}` (no `elif`), `node.elif_` is `[]`, so `elif_symbols.stores` is empty (`set()`). In Jinja 3.1.4, `branch_count` for a variable set in both `body` and `else_` was 2, but `len(branch_symbols)` was 3. Thus, `branch_count == len(branch_symbols)` evaluated to `2 == 3` (False)!
  - This proves that even in 3.1.4, `if/else` without `elif` was already flawed, and 3.1.5 made `if/elif/else` equally flawed by removing the branch count check altogether.

---

## 3. Dead Ends Summary
1. **Searching `src/jinja2/meta.py` for AST visiting logic**:
   - `meta.py` contains only 112 lines and delegates directly to `TrackingCodeGenerator` (which wraps `compiler.CodeGenerator`). No symbol-table logic resides in `meta.py`.
2. **Looking for variable scoping bugs in `compiler.py`**:
   - `compiler.py`'s `visit_If` simply emits `if: ... elif: ... else: ...` and does not track identifiers itself; identifier tracking is entirely governed by `idtracking.py`.
3. **Assuming `find_undeclared_variables` maintains its own set of declared variables**:
   - Jinja does not maintain a "declared set" and subtract it from a "referenced set" in `find_undeclared_variables`. It checks if any identifier ended up needing a runtime `resolve` lookup action in the compiled root/block frame.


---

## 4. Reproducing Test Cases (`tests/test_meta.py`)

### Test Cases Added
Two minimal reproducing test cases (distinct from the issue description) were written in `tests/test_meta.py`:

```python
from jinja2 import meta


def test_undeclared_variable_assigned_in_if_else(env):
    template = (
        "{% if condition %}"
        "{% set result = 'active' %}"
        "{% else %}"
        "{% set result = 'inactive' %}"
        "{% endif %}"
        "{{ result }}"
    )
    ast = env.parse(template)
    assert meta.find_undeclared_variables(ast) == {"condition"}


def test_undeclared_variable_assigned_in_if_multiple_elif_else(env):
    template = (
        "{% if status == 'start' %}"
        "{% set code = 100 %}"
        "{% elif status == 'pause' %}"
        "{% set code = 200 %}"
        "{% elif status == 'stop' %}"
        "{% set code = 300 %}"
        "{% else %}"
        "{% set code = 400 %}"
        "{% endif %}"
        "{{ code }}"
    )
    ast = env.parse(template)
    assert meta.find_undeclared_variables(ast) == {"status"}
```

### Reasoning for Test Design and Expected Behavior
1. **`test_undeclared_variable_assigned_in_if_else`**:
   - Tests a 2-branch conditional (`{% if %}` / `{% else %}`).
   - Variable `result` is assigned in every possible branch (`if` body and `else` body) and is never read before being assigned.
   - When `{{ result }}` is evaluated afterward, `result` is guaranteed to have a local value.
   - Therefore, the external context only needs to supply `condition`.
   - **Expected**: `{'condition'}`.
   - **Actual failure**: `{'condition', 'result'}`. `result` is flagged as undeclared because `branch_update` marks all branch stores as `VAR_LOAD_RESOLVE`.

2. **`test_undeclared_variable_assigned_in_if_multiple_elif_else`**:
   - Tests a multi-branch conditional (`{% if %}` / `{% elif %}` / `{% elif %}` / `{% else %}`).
   - Variable `code` is assigned in each of the 4 branches.
   - When `{{ code }}` is evaluated afterward, `code` is guaranteed to be set locally.
   - Only `status` should be looked up from external context.
   - **Expected**: `{'status'}`.
   - **Actual failure**: `{'status', 'code'}`. `code` is flagged as undeclared.

### Exact Failure Output from `pytest tests/test_meta.py`

```text
============================= test session starts ==============================
platform darwin -- Python 3.14.3, pytest-9.2.0, pluggy-1.7.0
rootdir: /Users/rajeevgoyal/Codes/Projects/ASE/jinja-hw3
configfile: pyproject.toml
collecting ... collected 2 items

tests/test_meta.py FF                                                    [100%]

=================================== FAILURES ===================================
_________________ test_undeclared_variable_assigned_in_if_else _________________

env = <jinja2.environment.Environment object at 0x109b40980>

    def test_undeclared_variable_assigned_in_if_else(env):
        template = (
            "{% if condition %}"
            "{% set result = 'active' %}"
            "{% else %}"
            "{% set result = 'inactive' %}"
            "{% endif %}"
            "{{ result }}"
        )
        ast = env.parse(template)
>       assert meta.find_undeclared_variables(ast) == {"condition"}
E       AssertionError: assert {'condition', 'result'} == {'condition'}
E         
E         Extra items in the left set:
E         'result'
E         Use -v to get more diff

tests/test_meta.py:14: AssertionError
__________ test_undeclared_variable_assigned_in_if_multiple_elif_else __________

env = <jinja2.environment.Environment object at 0x109b98410>

    def test_undeclared_variable_assigned_in_if_multiple_elif_else(env):
        template = (
            "{% if status == 'start' %}"
            "{% set code = 100 %}"
            "{% elif status == 'pause' %}"
            "{% set code = 200 %}"
            "{% elif status == 'stop' %}"
            "{% set code = 300 %}"
            "{% else %}"
            "{% set code = 400 %}"
            "{% endif %}"
            "{{ code }}"
        )
        ast = env.parse(template)
>       assert meta.find_undeclared_variables(ast) == {"status"}
E       AssertionError: assert {'code', 'status'} == {'status'}
E         
E         Extra items in the left set:
E         'code'
E         Use -v to get more diff

tests/test_meta.py:31: AssertionError
=========================== short test summary info ============================
FAILED tests/test_meta.py::test_undeclared_variable_assigned_in_if_else - Ass...
FAILED tests/test_meta.py::test_undeclared_variable_assigned_in_if_multiple_elif_else
============================== 2 failed in 0.03s ===============================
```


---

## 5. Deep Root Cause Analysis & Step-by-Step Execution Trace

### A. Step-by-Step AST and Visitor Execution Trace

Consider the minimal snippet:
```jinja
{% if condition %}
    {% set result = 'active' %}
{% else %}
    {% set result = 'inactive' %}
{% endif %}
{{ result }}
```

#### 1. AST Structure
Parsing via `Environment.parse()` yields:
```text
Template(body=[
    If(
        test=Name(name='condition', ctx='load'),
        body=[Assign(target=Name(name='result', ctx='store'), node=Const(value='active'))],
        elif_=[],
        else_=[Assign(target=Name(name='result', ctx='store'), node=Const(value='inactive'))]
    ),
    Output(nodes=[Name(name='result', ctx='load')])
])
```

#### 2. Visitor Walk Trace (`FrameSymbolVisitor` & `Symbols`)
1. **Frame Initialization**:
   - `TrackingCodeGenerator.visit(ast)` invokes `visit_Template`.
   - Root `Frame` is initialized with `Symbols(level=0)`.
   - Initial state: `refs = {}`, `loads = {}`, `stores = set()`.

2. **`visit_If` Execution**:
   - **Condition Test**: `visit(node.test)`
     - Evaluates `Name(name='condition', ctx='load')`.
     - Calls `Symbols.load('condition')`.
     - Since `'condition'` is not in `refs`, `_define_ref` creates `refs['condition'] = 'l_0_condition'` with `loads['l_0_condition'] = ('resolve', 'condition')`.
     - State: `refs={'condition': 'l_0_condition'}`, `loads={'l_0_condition': ('resolve', 'condition')}`, `stores=set()`.

   - **Body Branch (`inner_visit(node.body)`)**:
     - `self.symbols` is temporarily swapped with `orig_symbols.copy()`.
     - Evaluates `Assign(target=Name('result', 'store'), node=Const('active'))`.
     - `visit_Name('result', ctx='store')` calls `Symbols.store('result')`.
     - `'result'` is added to `body_symbols.stores`.
     - Since `'result'` is not in `refs`, `_define_ref` sets `body_symbols.loads['l_0_result'] = ('undefined', None)`.
     - `body_symbols` state:
       - `refs`: `{'condition': 'l_0_condition', 'result': 'l_0_result'}`
       - `loads`: `{'l_0_condition': ('resolve', 'condition'), 'l_0_result': ('undefined', None)}`
       - `stores`: `{'result'}`

   - **Elif Branch (`inner_visit(node.elif_)`)**:
     - `node.elif_` is empty `[]`.
     - `elif_symbols` state:
       - `refs`: `{'condition': 'l_0_condition'}`
       - `loads`: `{'l_0_condition': ('resolve', 'condition')}`
       - `stores`: `set()`

   - **Else Branch (`inner_visit(node.else_)`)**:
     - `self.symbols` is swapped with another `orig_symbols.copy()`.
     - Evaluates `Assign(target=Name('result', 'store'), node=Const('inactive'))`.
     - `visit_Name('result', ctx='store')` calls `Symbols.store('result')`.
     - `else_symbols` state:
       - `refs`: `{'condition': 'l_0_condition', 'result': 'l_0_result'}`
       - `loads`: `{'l_0_condition': ('resolve', 'condition'), 'l_0_result': ('undefined', None)}`
       - `stores`: `{'result'}`

3. **`branch_update([body_symbols, elif_symbols, else_symbols])`**:
   - `stores` is computed as the union of branch stores minus current stores: `{'result'}`.
   - Dictionaries are merged:
     - `self.refs.update(...)` -> `{'condition': 'l_0_condition', 'result': 'l_0_result'}`
     - `self.loads.update(...)` -> `{'l_0_condition': ('resolve', 'condition'), 'l_0_result': ('undefined', None)}`
     - `self.stores.update(...)` -> `{'result'}`
   - **The Critical Bug (lines 136–145 of `src/jinja2/idtracking.py`)**:
     ```python
     for name in stores:
         target = self.find_ref(name)
         ...
         self.loads[target] = (VAR_LOAD_RESOLVE, name)
     ```
     `self.loads['l_0_result']` is **unconditionally overwritten** with `('resolve', 'result')`!

4. **Output Evaluation (`{{ result }}`)**:
   - `visit_Name(result, ctx='load')` calls `Symbols.load('result')`.
   - `find_ref('result')` returns `'l_0_result'` (already defined).
   - Thus, `Symbols.load()` exits without modifying `loads`.
   - `self.loads['l_0_result']` remains `('resolve', 'result')`.

5. **Undeclared Variables Collection**:
   - `TrackingCodeGenerator.enter_frame(frame)` scans `frame.symbols.loads.items()`:
     - `'l_0_condition'`: action is `'resolve'` -> added to `undeclared_identifiers`.
     - `'l_0_result'`: action is `'resolve'` -> added to `undeclared_identifiers`!
   - Result returned: `{'condition', 'result'}` instead of `{'condition'}`.

---

### B. Why the Underlying Algorithm Mishandles Control-Flow Branches

1. **Abandonment of Definite Assignment Analysis**:
   - A variable is *definitely assigned* at a program join point if it is assigned along every path reaching that join point, and no path reads it before assignment.
   - In Jinja 3.1.4, `branch_update` attempted to recognize this with `if branch_count == len(branch_symbols): continue`.
   - When Issue #1253 occurred (a variable was read before assignment in one branch, e.g. `{{ a.b }}{% set a = 1 %}`), dict overwriting during `self.loads.update(sym.loads)` erased the earlier branch's `VAR_LOAD_RESOLVE`.
   - Commit `66587ce9` in 3.1.5 "fixed" #1253 by deleting `if branch_count == len(branch_symbols): continue` and unconditionally forcing every branch-stored variable to `VAR_LOAD_RESOLVE`.
   - This effectively replaced control-flow analysis with a blanket assumption: *"if a variable was assigned anywhere in a conditional block, assume it must be looked up from the external context."*

2. **AST Representation vs. Visitor Tree Asymmetry**:
   - In `src/jinja2/parser.py`, `parse_if()` generates a flattened list `result.elif_` containing pseudo-`If` nodes. Each of these `If` nodes has `elif_ = []` and `else_ = []`.
   - In `src/jinja2/idtracking.py`, `FrameSymbolVisitor.visit_If()` treats `node.elif_` as child statements. This triggers recursive `visit_If` calls on the `elif` pseudo-`If` node, which in turn calls `branch_update([body, [], []])` with empty branches.
   - Furthermore, `visit_If()` always passes a 3-element list `[body_symbols, elif_symbols, else_symbols]`. When a template has only `if/else` (no `elif`), `elif_symbols` is an artificial, empty branch. Even in Jinja 3.1.4, this caused `branch_count == len(branch_symbols)` to compare `2 == 3` and fail.

---

### C. Identification of 4 Tricky Edge Cases

#### Edge Case 1: Variable Assigned in `if/else` vs. `if` Without `else`
- **With `else`**:
  ```jinja
  {% if a %}{% set x = 1 %}{% else %}{% set x = 2 %}{% endif %}{{ x }}
  ```
  `x` is assigned in 100% of reachable runtime paths. `x` is guaranteed to be local before `{{ x }}` runs.
  Expected undeclared: `{'a'}`.
- **Without `else`**:
  ```jinja
  {% if a %}{% set x = 1 %}{% endif %}{{ x }}
  ```
  If `a` is False, execution skips the assignment. `{{ x }}` must resolve `x` from the context.
  Expected undeclared: `{'a', 'x'}`.
- **Significance**: Any valid fix must distinguish between exhaustive branching (all paths assign) and partial branching (fallthrough paths exist).

#### Edge Case 2: Variable Read Before Assignment Inside One Branch (Issue #1253)
- **Code**:
  ```jinja
  {% if cond %}
      {{ x.foo }}
      {% set x = 1 %}
  {% else %}
      {% set x = 2 %}
  {% endif %}
  ```
- In the `if` branch, `x` is read *before* it is set.
- Even though `x` is stored in both branches, if `cond` is True, `x` MUST be available in the initial context for `{{ x.foo }}` to evaluate.
- Expected undeclared: `{'cond', 'x'}`.
- **Significance**: If `x` was loaded with `VAR_LOAD_RESOLVE` in *any* branch before being stored, it must remain `VAR_LOAD_RESOLVE` in the merged symbols.

#### Edge Case 3: Nested Conditional Blocks
- **Exhaustive Nesting**:
  ```jinja
  {% if a %}
      {% if b %}
          {% set x = 1 %}
      {% else %}
          {% set x = 2 %}
      {% endif %}
  {% else %}
      {% set x = 3 %}
  {% endif %}
  {{ x }}
  ```
  All three runtime leaf paths (`a & b`, `a & !b`, `!a`) assign `x`.
  Expected undeclared: `{'a', 'b'}`.
- **Incomplete Nesting**:
  ```jinja
  {% if a %}
      {% if b %}
          {% set x = 1 %}
      {% endif %}
  {% else %}
      {% set x = 3 %}
  {% endif %}
  {{ x }}
  ```
  The leaf path `a & !b` falls through without setting `x`.
  Expected undeclared: `{'a', 'b', 'x'}`.
- **Significance**: The branch tracking algorithm must be compositional and merge correctly when `visit_If` calls are nested inside branch bodies.

#### Edge Case 4: Non-Leaking Construct Scopes (`for`, `macro`, `block`, `with`) vs. `if`
- **`for` loop**:
  ```jinja
  {% for item in items %}
      {% set x = 1 %}
  {% endfor %}
  {{ x }}
  ```
  In Jinja, `for` loops create an isolated loop frame. Assignments inside `for` do NOT leak to the outer scope.
  `FrameSymbolVisitor.visit_For()` deliberately halts traversal into `node.body`.
  Expected undeclared: `{'items', 'x'}`.
- **`if` blocks**:
  Unlike `for`, `block`, and `macro`, Jinja `if` blocks share the enclosing frame (`frame.soft()`). Assignments inside `if` blocks *are* intended to leak to the outer scope.
- **Significance**: The solution must only adjust branch merging for constructs that share the enclosing frame (`if`), without accidentally leaking variables out of isolated scopes (`for`, `macro`, `block`).

---

### D. Hypotheses Tested and Misconceptions Clarified

| Hypothesis / Initial Assumption | Reality / Finding | Impact |
| :--- | :--- | :--- |
| **Misconception 1**: In Jinja 3.1.4, `if/else` statements without `elif` worked properly. | **False**: Jinja 3.1.4 always passed 3 branches `[body, elif, else]` to `branch_update`. Without `elif`, `branch_count` was 2, which failed `2 == 3`. `if/else` was broken even in 3.1.4! | The fix cannot simply be reverting commit `66587ce9`; `visit_If` and `branch_update` must properly handle arbitrary branch counts (including 2-branch `if/else` and multi-`elif`). |
| **Misconception 2**: `find_undeclared_variables()` maintains its own AST visitor. | **False**: `meta.py` directly subclasses the Python `CodeGenerator` and inspects `frame.symbols.loads`. | Any fix in `idtracking.py` directly fixes both template code generation and metadata introspection. |
| **Misconception 3**: The regression was caused by `TrackingCodeGenerator.enter_frame`. | **False**: `TrackingCodeGenerator.enter_frame` is correct (`resolve` implies undeclared). The bug is that `idtracking.py` assigns `VAR_LOAD_RESOLVE` to purely local variables. | The fix belongs strictly in `idtracking.py`. |


---

## 6. General Fix Implementation & Verification

### Design Choices
1. **Accurate Branch Construction in `FrameSymbolVisitor.visit_If` (`src/jinja2/idtracking.py`)**:
   - `compiler.py` processes `If` constructs by visiting:
     - `node.body`
     - Each `elif_` in `node.elif_` by evaluating `elif_.test` and `elif_.body`
     - `node.else_` if present
   - Previously, `FrameSymbolVisitor.visit_If` passed `node.elif_` to `inner_visit`, treating `elif` nodes as statements and triggering recursive `visit_If` calls with empty `else_` branches, while hardcoding a 3-element list `[body, elif, else]`.
   - The fix refactors `visit_If` so that every true branch of the `If` construct is evaluated independently:
     - `branch_symbols = [inner_visit(node.body)]`
     - For each `elif_ in node.elif_`: visits `elif_.test` and `elif_.body` on a clean copy of `original_symbols` and appends to `branch_symbols`.
     - If `node.else_` is present: visits `node.else_` on a clean copy and appends to `branch_symbols`.
     - If `node.else_` is absent: appends `original_symbols.copy()`, correctly modeling the fallthrough path where no conditional body executes.
   - This design does not hardcode any special cases for simple `if/else` and naturally handles arbitrary numbers of `elif` clauses, missing `else` blocks, and nested conditionals.

2. **Order-Independent Load Merging in `Symbols.branch_update` (`src/jinja2/idtracking.py`)**:
   - Issue #1253 occurred because dictionary merging (`self.loads.update(sym.loads)`) allowed a subsequent branch's `VAR_LOAD_UNDEFINED` to overwrite an earlier branch's `VAR_LOAD_RESOLVE` (when a variable was read before assignment).
   - In the fix, loads are merged with priority:
     - If an identifier is already marked `VAR_LOAD_RESOLVE` or `VAR_LOAD_ALIAS` in any branch, it is NEVER overwritten by `VAR_LOAD_UNDEFINED`.
     - If an identifier was previously `VAR_LOAD_UNDEFINED` and another branch needs `VAR_LOAD_RESOLVE` or `VAR_LOAD_ALIAS`, it is upgraded.
   - This preserves the fix for Issue #1253 without needing to blanket-force all variables to `VAR_LOAD_RESOLVE`.

3. **Exhaustive Assignment Check (`stores_in_all`)**:
   - `stores_in_all` is computed as the intersection of `stores` across all `branch_symbols`.
   - When iterating over newly stored variables (`stores`):
     - If `name in stores_in_all`, the variable is guaranteed to be assigned along every execution path and is not read prior to assignment (since load merging would have marked it `VAR_LOAD_RESOLVE` otherwise). It is skipped and remains `VAR_LOAD_UNDEFINED`.
     - If `name not in stores_in_all`, execution can reach downstream code along a path where `name` was not assigned; it is marked `VAR_LOAD_RESOLVE` (or `VAR_LOAD_ALIAS`).

### Failed Attempts / Rejected Alternatives
- **Rejected Alternative 1: Simply restoring Jinja 3.1.4's `branch_count == len(branch_symbols)` without fixing `visit_If` and load merging.**
  - *Why it failed*: In 3.1.4, `len(branch_symbols)` was always 3. In any `if/else` block without `elif`, `branch_count` was 2, which failed `2 == 3` and marked the variable as `VAR_LOAD_RESOLVE`. Furthermore, dict merging in 3.1.4 caused Issue #1253 where `VAR_LOAD_UNDEFINED` overwrote `VAR_LOAD_RESOLVE`.
- **Rejected Alternative 2: Filtering undeclared variables in `meta.py` directly.**
  - *Why it failed*: The root cause affects not only metadata introspection in `meta.py`, but also compiler code generation (`enter_frame` generates `l_0_var = resolve('var')` at runtime). Fixing it in `meta.py` would violate separation of concerns and leave redundant runtime context lookups in compiled templates.

### Verification Results
- `pytest tests/test_meta.py`: Both reproducing tests PASSED (100%).
- `pytest tests/test_regression.py tests/test_api.py`: All 88 tests PASSED (including regression test for Issue #1253).
- Full test suite (`pytest --ignore=tests/test_async.py --ignore=tests/test_async_filters.py`): All 786 tests PASSED.


---

## 7. Comprehensive Unit Testing & Full Suite Verification

### Comprehensive Test Suite Added to `tests/test_meta.py`
The test file [tests/test_meta.py](file:///Users/rajeevgoyal/Codes/Projects/ASE/jinja-hw3/tests/test_meta.py) was expanded to 13 comprehensive unit tests covering all required control-flow and scoping scenarios:

1. **Assigned in All Branches**:
   - `test_undeclared_variable_assigned_in_if_else`: Basic 2-branch conditional (`if / else`).
   - `test_undeclared_variable_assigned_in_if_multiple_elif_else`: 4-branch conditional (`if / elif / elif / else`).
   - `test_assigned_in_all_branches_if_elif_else`: Standard 3-branch `if / elif / else`.
   - `test_multiple_variables_assigned_in_all_branches`: Multiple variables (`x`, `y`) assigned in all branches, with unassigned variable `z` correctly flagged.

2. **Assigned in Only Some Branches (Partial Assignments)**:
   - `test_assigned_in_if_without_else`: `if` without `else`. The fallthrough path does not assign `x`, so `x` is correctly flagged as undeclared.
   - `test_assigned_in_if_and_else_missing_from_elif`: Variable is assigned in `if` and `else`, but omitted from the `elif` branch. It is correctly flagged as undeclared.
   - `test_assigned_in_if_missing_from_else`: Variable is assigned in `if` but omitted from `else`. It is correctly flagged as undeclared.

3. **Nested Conditionals**:
   - `test_nested_conditional_assigned_in_all_branches`: Nested `if / else` inside an outer `else` block. Every possible execution path assigns `x`, so `x` is recognized as local and not undeclared.
   - `test_nested_conditional_missing_in_one_inner_branch`: Nested `if` without `else` inside an outer `else` block. The inner fallthrough path leaves `x` unassigned, so `x` is correctly flagged as undeclared.

4. **Variables Used Before Being Assigned Inside a Branch**:
   - `test_used_before_assigned_in_if_branch`: Variable `x` is dereferenced (`{{ x.name }}`) before being assigned in the `if` branch. Correctly flagged as undeclared (`{'a', 'x'}`).
   - `test_used_before_assigned_in_elif_branch`: Variable `x` is used in an arithmetic expression (`{{ x + 10 }}`) before being assigned in the `elif` branch. Correctly flagged as undeclared (`{'a', 'b', 'x'}`).
   - `test_used_before_assigned_in_else_branch`: Variable `x` is output (`{{ x }}`) before being assigned in the `else` branch. Correctly flagged as undeclared (`{'a', 'x'}`).

5. **Variables Assigned in Branches and Used After the Endif Block**:
   - `test_assigned_in_branch_and_used_after_endif`: Verifies:
     - When `x` is assigned in all branches and used after `endif`, `x` is local and template rendering succeeds with expected values.
     - When `x` is assigned in only one branch and used after `endif`, `x` is correctly flagged as undeclared.
     - When `x` is assigned in branch 1 and `z` in branch 2, both are partially assigned and correctly flagged as undeclared.

### Full Test Suite Execution Results

Running `pytest` across the entire Jinja test suite:
```text
============================= test session starts ==============================
platform darwin -- Python 3.14.3, pytest-9.2.0, pluggy-1.7.0
rootdir: /Users/rajeevgoyal/Codes/Projects/ASE/jinja-hw3
configfile: pyproject.toml
testpaths: tests
collecting ... collected 922 items

tests/test_api.py ..................................                     [  3%]
tests/test_async.py .................................................... [  9%]
........................                                                 [ 11%]
tests/test_async_filters.py ............................................ [ 16%]
.....                                                                    [ 17%]
tests/test_bytecode_cache.py ...                                         [ 17%]
tests/test_compile.py ......                                             [ 18%]
tests/test_core_tags.py ................................................ [ 23%]
...............                                                          [ 25%]
tests/test_debug.py .......                                              [ 25%]
tests/test_ext.py ...................................................    [ 31%]
tests/test_filters.py .................................................. [ 36%]
........................................................................ [ 44%]
..........                                                               [ 45%]
tests/test_idtracking.py .....                                           [ 46%]
tests/test_imports.py ...............                                    [ 47%]
tests/test_inheritance.py ......................                         [ 50%]
tests/test_lexnparse.py ................................................ [ 55%]
........................................................................ [ 63%]
..............................                                           [ 66%]
tests/test_loader.py ...........................................         [ 71%]
tests/test_meta.py .............                                         [ 72%]
tests/test_nativetypes.py ...........................                    [ 75%]
tests/test_nodes.py .                                                    [ 75%]
tests/test_pickle.py .                                                   [ 75%]
tests/test_regression.py ............................................... [ 80%]
.......                                                                  [ 81%]
tests/test_runtime.py ...................                                [ 83%]
tests/test_security.py .................                                 [ 85%]
tests/test_tests.py .................................................... [ 91%]
......................................................                   [ 96%]
tests/test_utils.py ............................                         [100%]

============================= 922 passed in 1.14s ==============================
```

- **Total items**: 922
- **Passed**: 922 (100%)
- **Failed**: 0
- **Errors**: 0
- **Regressions**: 0


---

## 8. Deep Nesting Tests (3–4 Levels)

Three additional tests covering deep nesting (3–4 levels) were added to [tests/test_meta.py](file:///Users/rajeevgoyal/Codes/Projects/ASE/jinja-hw3/tests/test_meta.py):

1. **`test_deeply_nested_conditionals_assigned_in_all_branches`**:
   - 4 linear levels of nested `if/else` statements (`a -> b -> c -> d`).
   - Every single leaf path assigns variable `x`.
   - Verified that `meta.find_undeclared_variables(ast)` returns only `{"a", "b", "c", "d"}` (with `x` recognized as local).
   - Also verified runtime rendering across all 5 possible execution paths to confirm template outputs match assigned values.

2. **`test_deeply_nested_conditionals_missing_in_leaf_branch`**:
   - 4 linear levels of nested conditionals where the innermost level 4 (`d`) omits the `else` branch.
   - The execution path `a & b & c & !d` falls through without setting `x`.
   - Verified that `x` is properly flagged as undeclared: `{"a", "b", "c", "d", "x"}`.

3. **`test_multi_branch_tree_nested_conditionals`**:
   - Full 3-level binary branching tree with 8 leaf paths (`a` splits to `b`/`e`, which split to `c`/`d`/`f`/`g`).
   - All 8 leaf branches assign variable `x`.
   - Verified that `meta.find_undeclared_variables(ast)` correctly identifies all 7 condition variables `{"a", "b", "c", "d", "e", "f", "g"}` while recognizing `x` as definitely assigned.

**Full Test Suite Result**: 925 passed in 1.25s (100% pass rate).
