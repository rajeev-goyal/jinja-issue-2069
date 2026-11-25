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
