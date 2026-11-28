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


def test_assigned_in_all_branches_if_elif_else(env):
    template = (
        "{% if a %}"
        "{% set x = 1 %}"
        "{% elif b %}"
        "{% set x = 2 %}"
        "{% else %}"
        "{% set x = 3 %}"
        "{% endif %}"
        "{{ x }}"
    )
    ast = env.parse(template)
    assert meta.find_undeclared_variables(ast) == {"a", "b"}


def test_multiple_variables_assigned_in_all_branches(env):
    template = (
        "{% if a %}"
        "{% set x = 1 %}"
        "{% set y = 2 %}"
        "{% else %}"
        "{% set x = 3 %}"
        "{% set y = 4 %}"
        "{% endif %}"
        "{{ x + y + z }}"
    )
    ast = env.parse(template)
    assert meta.find_undeclared_variables(ast) == {"a", "z"}


def test_assigned_in_if_without_else(env):
    template = "{% if a %}{% set x = 1 %}{% endif %}{{ x }}"
    ast = env.parse(template)
    assert meta.find_undeclared_variables(ast) == {"a", "x"}


def test_assigned_in_if_and_else_missing_from_elif(env):
    template = (
        "{% if a %}"
        "{% set x = 1 %}"
        "{% elif b %}"
        "{{ other }}"
        "{% else %}"
        "{% set x = 2 %}"
        "{% endif %}"
        "{{ x }}"
    )
    ast = env.parse(template)
    assert meta.find_undeclared_variables(ast) == {"a", "b", "other", "x"}


def test_assigned_in_if_missing_from_else(env):
    template = (
        "{% if a %}"
        "{% set x = 1 %}"
        "{% else %}"
        "{{ fallback }}"
        "{% endif %}"
        "{{ x }}"
    )
    ast = env.parse(template)
    assert meta.find_undeclared_variables(ast) == {"a", "fallback", "x"}


def test_nested_conditional_assigned_in_all_branches(env):
    template = (
        "{% if a %}"
        "{% set x = 1 %}"
        "{% else %}"
        "{% if b %}"
        "{% set x = 2 %}"
        "{% else %}"
        "{% set x = 3 %}"
        "{% endif %}"
        "{% endif %}"
        "{{ x }}"
    )
    ast = env.parse(template)
    assert meta.find_undeclared_variables(ast) == {"a", "b"}


def test_nested_conditional_missing_in_one_inner_branch(env):
    template = (
        "{% if a %}"
        "{% set x = 1 %}"
        "{% else %}"
        "{% if b %}"
        "{% set x = 2 %}"
        "{% endif %}"
        "{% endif %}"
        "{{ x }}"
    )
    ast = env.parse(template)
    assert meta.find_undeclared_variables(ast) == {"a", "b", "x"}


def test_used_before_assigned_in_if_branch(env):
    template = (
        "{% if a %}"
        "{{ x.name }}"
        "{% set x = 1 %}"
        "{% else %}"
        "{% set x = 2 %}"
        "{% endif %}"
    )
    ast = env.parse(template)
    assert meta.find_undeclared_variables(ast) == {"a", "x"}


def test_used_before_assigned_in_elif_branch(env):
    template = (
        "{% if a %}"
        "{% set x = 1 %}"
        "{% elif b %}"
        "{{ x + 10 }}"
        "{% set x = 2 %}"
        "{% else %}"
        "{% set x = 3 %}"
        "{% endif %}"
    )
    ast = env.parse(template)
    assert meta.find_undeclared_variables(ast) == {"a", "b", "x"}


def test_used_before_assigned_in_else_branch(env):
    template = (
        "{% if a %}"
        "{% set x = 1 %}"
        "{% else %}"
        "{{ x }}"
        "{% set x = 2 %}"
        "{% endif %}"
    )
    ast = env.parse(template)
    assert meta.find_undeclared_variables(ast) == {"a", "x"}


def test_assigned_in_branch_and_used_after_endif(env):
    # x is assigned in all branches, then used after endif
    t1 = "{% if a %}{% set x = 1 %}{% else %}{% set x = 2 %}{% endif %}{{ x + y }}"
    assert meta.find_undeclared_variables(env.parse(t1)) == {"a", "y"}
    assert env.from_string(t1).render(a=True, y=10) == "11"
    assert env.from_string(t1).render(a=False, y=10) == "12"

    # x is assigned in only one branch, then used after endif
    t2 = "{% if a %}{% set x = 1 %}{% endif %}{{ x }}"
    assert meta.find_undeclared_variables(env.parse(t2)) == {"a", "x"}

    # x is assigned in branch 1, z is assigned in branch 2; both are partially assigned
    t3 = "{% if a %}{% set x = 1 %}{% else %}{% set z = 2 %}{% endif %}{{ x }}"
    assert meta.find_undeclared_variables(env.parse(t3)) == {"a", "x", "z"}


def test_deeply_nested_conditionals_assigned_in_all_branches(env):
    # 4 levels of nested if/else statements, all paths assign x
    template = (
        "{% if a %}"
        "  {% if b %}"
        "    {% if c %}"
        "      {% if d %}"
        "        {% set x = 1 %}"
        "      {% else %}"
        "        {% set x = 2 %}"
        "      {% endif %}"
        "    {% else %}"
        "      {% set x = 3 %}"
        "    {% endif %}"
        "  {% else %}"
        "    {% set x = 4 %}"
        "  {% endif %}"
        "{% else %}"
        "  {% set x = 5 %}"
        "{% endif %}"
        "{{ x }}"
    )
    ast = env.parse(template)
    assert meta.find_undeclared_variables(ast) == {"a", "b", "c", "d"}

    # verify runtime execution across paths
    tmpl = env.from_string(template)
    assert tmpl.render(a=True, b=True, c=True, d=True).strip() == "1"
    assert tmpl.render(a=True, b=True, c=True, d=False).strip() == "2"
    assert tmpl.render(a=True, b=True, c=False, d=False).strip() == "3"
    assert tmpl.render(a=True, b=False, c=False, d=False).strip() == "4"
    assert tmpl.render(a=False, b=False, c=False, d=False).strip() == "5"


def test_deeply_nested_conditionals_missing_in_leaf_branch(env):
    # 4 levels of nested if/else statements, but leaf branch (d) has no else
    template = (
        "{% if a %}"
        "  {% if b %}"
        "    {% if c %}"
        "      {% if d %}"
        "        {% set x = 1 %}"
        "      {% endif %}"
        "    {% else %}"
        "      {% set x = 3 %}"
        "    {% endif %}"
        "  {% else %}"
        "    {% set x = 4 %}"
        "  {% endif %}"
        "{% else %}"
        "  {% set x = 5 %}"
        "{% endif %}"
        "{{ x }}"
    )
    ast = env.parse(template)
    assert meta.find_undeclared_variables(ast) == {"a", "b", "c", "d", "x"}


def test_multi_branch_tree_nested_conditionals(env):
    # Full 3-level binary branching tree (8 leaf paths), all assigning x
    template = (
        "{% if a %}"
        "  {% if b %}"
        "    {% if c %}{% set x = 1 %}{% else %}{% set x = 2 %}{% endif %}"
        "  {% else %}"
        "    {% if d %}{% set x = 3 %}{% else %}{% set x = 4 %}{% endif %}"
        "  {% endif %}"
        "{% else %}"
        "  {% if e %}"
        "    {% if f %}{% set x = 5 %}{% else %}{% set x = 6 %}{% endif %}"
        "  {% else %}"
        "    {% if g %}{% set x = 7 %}{% else %}{% set x = 8 %}{% endif %}"
        "  {% endif %}"
        "{% endif %}"
        "{{ x }}"
    )
    ast = env.parse(template)
    assert meta.find_undeclared_variables(ast) == {"a", "b", "c", "d", "e", "f", "g"}
