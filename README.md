# Jinja

Jinja is a fast, expressive, extensible templating engine. Special
placeholders in the template allow writing code similar to Python
syntax. Then the template is passed data to render the final document.

It includes:

-   Template inheritance and inclusion.
-   Define and import macros within templates.
-   HTML templates can use autoescaping to prevent XSS from untrusted
    user input.
-   A sandboxed environment can safely render untrusted templates.
-   AsyncIO support for generating templates and calling async
    functions.
-   I18N support with Babel.
-   Templates are compiled to optimized Python code just-in-time and
    cached, or can be compiled ahead-of-time.
-   Exceptions point to the correct line in templates to make debugging
    easier.
-   Extensible filters, tests, functions, and even syntax.

---

## Issue #2069: Undeclared Variable Tracking in Conditional Branches

### Background
Starting in Jinja 3.1.5, `jinja2.meta.find_undeclared_variables()` began incorrectly reporting variables that are assigned across **every branch** of a conditional (`if` / `elif` / `else`) statement as undeclared context variables.

For example, in a template where `output` is set in all branches:
```jinja
{% if control == 'something' %}
    {% set output = 1 %}
{% elif control == 'something else' %}
    {% set output = 2 %}
{% else %}
    {% set output = 3 %}
{% endif %}
{{ output }}
```
- **Expected result**: `{'control'}` (`output` is guaranteed to be set locally before being evaluated).
- **Buggy behavior in 3.1.5 / 3.1.6**: Returns `{'control', 'output'}`.

---

## Environment Setup

### 1. Prerequisites
- Python 3.8+ (tested up to Python 3.14)
- `pip` and `virtualenv` / `venv`

### 2. Create and Activate Virtual Environment
From the repository root (`jinja-hw3`):

```bash
# Create virtual environment
python3 -m venv .venv

# Activate virtual environment
source .venv/bin/activate
```

### 3. Install Dependencies
Install the package in editable mode along with testing dependencies:

```bash
# Install Jinja in editable mode
pip install -e .

# Install testing dependencies (pytest and trio for async test support)
pip install pytest trio
```

*(Optional) For full development requirements:*
```bash
pip install -r requirements/dev.txt
```

---

## Reproducing the Original Failure

### Method A: Standalone Python Reproduction
With `.venv` active, run:

```bash
python -c "
from jinja2 import Environment, meta
env = Environment()
template = '''
{% if condition %}
    {% set result = 'active' %}
{% else %}
    {% set result = 'inactive' %}
{% endif %}
{{ result }}
'''
ast = env.parse(template)
undeclared = meta.find_undeclared_variables(ast)
print('Undeclared variables:', undeclared)
assert undeclared == {'condition'}, f'BUG: expected {\"condition\"}, got {undeclared}'
"
```

- **Before fix (Jinja 3.1.6)**: Raises `AssertionError: BUG: expected {'condition'}, got {'condition', 'result'}`.
- **After fix**: Exits cleanly and prints `Undeclared variables: {'condition'}`.

---

### Method B: Running Tests on the Unpatched Commit
The reproducing tests were committed at `c7f095f7` prior to applying the fix to `src/jinja2/idtracking.py`. To view the exact pytest failure output:

```bash
# 1. Checkout the reproduction commit (before source fix)
git checkout c7f095f7

# 2. Run the reproducing test suite
pytest tests/test_meta.py
```

**Expected Failure Output on Unpatched Code**:
```text
=================================== FAILURES ===================================
_________________ test_undeclared_variable_assigned_in_if_else _________________
    def test_undeclared_variable_assigned_in_if_else(env):
        ...
>       assert meta.find_undeclared_variables(ast) == {"condition"}
E       AssertionError: assert {'condition', 'result'} == {'condition'}
E         Extra items in the left set:
E         'result'

__________ test_undeclared_variable_assigned_in_if_multiple_elif_else __________
    def test_undeclared_variable_assigned_in_if_multiple_elif_else(env):
        ...
>       assert meta.find_undeclared_variables(ast) == {"status"}
E       AssertionError: assert {'code', 'status'} == {'status'}
E         Extra items in the left set:
E         'code'
============================== 2 failed in 0.03s ===============================
```

To switch back to the patched branch:
```bash
git checkout fix/issue-2069
```

---

## Running Relevant Tests

### 1. Run the Issue #2069 Test Suite
The comprehensive unit test suite in `tests/test_meta.py` covers 16 edge cases including:
- Variables assigned in all branches (`if/else`, `if/elif/else`, multi-`elif`).
- Multiple variables assigned across branches.
- Partial assignments (`if` without `else`, branch missing assignment).
- Multi-level nested conditionals (up to 4 levels deep and full binary branching trees).
- Variables read before assignment inside branches (Issue #1253).
- Variables assigned inside branches and evaluated after the `endif` block.

```bash
pytest tests/test_meta.py
```
*Expected result: 16 passed.*

### 2. Run Related Regression and API Tests
```bash
pytest tests/test_regression.py tests/test_api.py
```
*Expected result: 88 passed (including test_load_parameter_when_set_in_all_if_branches for Issue #1253).*

### 3. Run the Entire Project Test Suite
```bash
pytest
```
*Expected result: 925 passed in ~1.2s across the entire project (100% pass rate).*

---

## Summary of the Fix

The fix is implemented in [src/jinja2/idtracking.py](src/jinja2/idtracking.py):

1. **`FrameSymbolVisitor.visit_If()`**:
   - Refactored to independently evaluate each true branch (`node.body`, each `elif_.test` + `elif_.body`, and `node.else_`).
   - If `node.else_` is omitted or empty, an untouched copy of `original_symbols` is added as the fallthrough path to model execution when all conditions evaluate to False.

2. **`Symbols.branch_update()`**:
   - Computes `stores_in_all` via set intersection across all branch paths.
   - Employs priority load merging: if any branch recorded `VAR_LOAD_RESOLVE` (variable read before assignment), it is never overwritten by `VAR_LOAD_UNDEFINED`.
   - Only variables that are **not** assigned in all branches are marked as `VAR_LOAD_RESOLVE`. Variables assigned in every branch remain local (`VAR_LOAD_UNDEFINED`).

For a detailed step-by-step investigation trace, AST dump, and design choices, see [AGENT_LOG.md](AGENT_LOG.md).

---

## In A Nutshell

```jinja
{% extends "base.html" %}
{% block title %}Members{% endblock %}
{% block content %}
  <ul>
  {% for user in users %}
    <li><a href="{{ user.url }}">{{ user.username }}</a></li>
  {% endfor %}
  </ul>
{% endblock %}
```

## Donate

The Pallets organization develops and supports Jinja and other popular
packages. In order to grow the community of contributors and users, and
allow the maintainers to devote more time to the projects, [please
donate today][].

[please donate today]: https://palletsprojects.com/donate

## Contributing

See our [detailed contributing documentation][contrib] for many ways to
contribute, including reporting issues, requesting features, asking or answering
questions, and making PRs.

[contrib]: https://palletsprojects.com/contributing/
