import json
import test_base
from pathlib import Path
import pytest
from jinja2.exceptions import SecurityError, TemplateError
from api.transactional_rendering import render_raw_transactional as render, MAX_OUTPUT, RenderingLimit

def test_real_editor_unsubscribe_and_variables_render_together_without_executing_native_tokens():
    body='<p>Hello {{ name }} — Café £5</p><a href="{{!!unsublink}}">Unsubscribe</a>'
    assert render(body,{"name":"Phil & friends"}) == '<p>Hello Phil &amp; friends — Café £5</p><a href="{{!!unsublink}}">Unsubscribe</a>'

@pytest.mark.parametrize("token",[
 "{{!!unsublink}}","{{!!unsublink|https://example.test/leave}}",
 "{{!!notrack|https://example.test/help}}","{{!!webroot}}","{{!!uid}}"])
def test_native_tokens_are_preserved_exactly(token):
    assert render(token,{})==token

def test_conditionals_loops_filters_json_fields_and_missing_default_remain_useful():
    body='{% if person.enabled %}{{ person.name|upper }}:{% for item in lines %}[{{ item }}]{% endfor %}{{ absent|default("none") }}{% endif %}'
    assert render(body,{"person":{"name":"café","enabled":True},"lines":["a&b","c"]})=="CAFÉ:[a&amp;b][c]none"
    assert render("{{ missing }}",{})==""
    assert render("{{ names|join(', ') }}",{"names":["<a>","b"]})=="&lt;a&gt;, b"
    assert render("{% for k,v in props|items %}{{k}}={{v}}{% endfor %}",{"props":{"a":"b"}})=="a=b"

@pytest.mark.parametrize("body",[
 "{{ cycler.__init__.__globals__.os.getpid() }}",
 "{{ ''.__class__.__mro__ }}",
 "{{ value.__class__ }}",
 "{{ value|attr('__class__') }}",
 "{{ '%1000000000s'|format('x') }}",
 "{{ namespace(x=1) }}",
 "{% import 'other' as x %}",
 "{% include 'other' %}",
 "{% extends 'other' %}",
 "{% macro call() %}x{% endmacro %}",
 "{% set name='changed' %}",
 "{{ 'x' ~ 'y' }}",
 "{{ value.update({'x':1}) }}",
 "{{ value|safe }}",
 "{% autoescape false %}{{ value }}{% endautoescape %}",
])
def test_untrusted_templates_cannot_inspect_python_call_code_load_templates_or_bypass_escaping(body):
    with pytest.raises(TemplateError):
        render(body,{"value":{"x":1}})

@pytest.mark.parametrize("body",[
 "{{ 'x' * 1000000000 }}","{{ 1000000000 * 'x' }}",
 "{{ 10 ** 1000000000 }}","{{ '%1000000000s' % 'x' }}",
 "{% for x in values %}{% for y in values %}x{% endfor %}{% endfor %}",
 "{% for x in values recursive %}x{% endfor %}",
])
def test_resource_expansion_is_refused_before_rendering(body):
    with pytest.raises(TemplateError):
        render(body,{"values":[1,2]})

def test_input_and_streamed_output_are_bounded():
    with pytest.raises(RenderingLimit): render("x"*(512*1024+1),{})
    with pytest.raises(RenderingLimit): render("{{x}}",{"x":"x"*65537})
    with pytest.raises(RenderingLimit): render("{{x}}",{"x":list(range(1001))})
    with pytest.raises(RenderingLimit): render("{% for x in values %}{{text}}{% endfor %}",{"values":list(range(100)),"text":"x"*65536})
    with pytest.raises(RenderingLimit): render("{{values|join}}",{"values":["x"*40000,"x"*40000]})
    with pytest.raises(RenderingLimit): render("x",{"value":object()})
    with pytest.raises(ValueError): render("x",{"value":float("nan")})

def test_variable_content_is_escaped_once_and_never_reinterpreted_as_template_code():
    value="{{ cycler.__init__.__globals__.os.getpid() }} <script> &"
    result=render("{{ value }}",{"value":value})
    assert result=="{{ cycler.__init__.__globals__.os.getpid() }} &lt;script&gt; &amp;"
    assert render("{{ first + last }} {{ 2 * 3 }}",{"first":"P","last":"hil"})=="Phil 6"

@pytest.mark.parametrize("unsafe",[False,True])
def test_actual_send_entry_point_blocks_unsafe_templates_before_any_backend_or_html_action(unsafe):
    from unittest.mock import MagicMock,patch
    from api import transactional as t
    db=MagicMock()
    body="{{ cycler.__init__.__globals__.os.getpid() }}" if unsafe else '<p>{{name}}</p><a href="{{!!unsublink}}">Leave</a>'
    db.txntemplates.get.return_value={"type":"raw","rawText":body,"cid":"owned-customer"}
    db.companies.get.return_value={"id":"owner"}
    db.routes.get.return_value={"published":{}}
    db.single.return_value=None
    data={"campid":"fixture","tag":"test","template":"template","variables":{"name":"Phil & friends"},
          "to":"owned@example.invalid","subject":"Owned","route":"route","fromname":"Owned",
          "fromemail":"sender@example.invalid","returnpath":"bounce@example.invalid","replyto":"","toname":""}
    with patch.object(t,"open_db") as opened,patch.object(t,"parse_txnid",return_value=("message","tag")),\
         patch.object(t,"generate_html",side_effect=lambda db,body,*a,**k:(body["rawText"],[])) as generated,\
         patch.object(t,"send_backend_mail",return_value=True) as delivered,patch.object(t,"validate_sender_domains"):
        opened.return_value.__enter__.return_value=db
        t.send_txn.run({"id":"owned-customer","cid":"owner"},data)
    written=[call.args[-1] for call in db.execute.call_args_list]
    if unsafe:
        generated.assert_not_called();delivered.assert_not_called()
        assert len(written)==1 and written[0]["event"]=="Error" and "Template error:" in written[0]["error"]
    else:
        assert generated.call_count==1 and delivered.call_count==1
        assert delivered.call_args.args[3]=='<p>Phil &amp; friends</p><a href="{{!!unsublink}}">Leave</a>'
        assert len(written)==1 and written[0]["event"]=="Delivery"

def test_actual_template_test_endpoint_rejects_python_access_before_generation_or_send():
    from unittest.mock import MagicMock,patch
    from api import transactional as t
    import falcon
    db=MagicMock();db.get_cid.return_value="owned-customer"
    db.txntemplates.get.return_value={"cid":"owned-customer","type":"raw","rawText":"{{value.__class__}}"}
    db.companies.get.return_value={"id":"owned-customer","cid":"owner","routes":["route"]}
    db.routes.get.return_value={"published":{}}
    req=MagicMock()
    req.context={"admin":False,"api":False,"uid":"user","db":db,"doc":{"to":"owned@example.invalid","route":"route","json":json.dumps({"value":"x"})}}
    with patch.object(t,"check_test_limit"),patch.object(t,"generate_html") as generated,patch.object(t,"send_backend_mail") as sent:
        with pytest.raises(falcon.HTTPBadRequest) as error:
            t.TxnTemplateTest().on_post(req,MagicMock(),"template")
        assert error.value.title=="Template error"
    generated.assert_not_called();sent.assert_not_called()

def test_harmless_legacy_control_confirms_the_execution_boundary_is_removed(monkeypatch):
    import os
    from unittest.mock import Mock
    from jinja2 import Template
    probe=Mock(return_value=1234)
    monkeypatch.setattr(os,"getpid",probe)
    expression="{{ cycler.__init__.__globals__.os.getpid() }}"
    assert Template(expression).render()=="1234"
    assert probe.called
    probe.reset_mock()
    with pytest.raises(SecurityError):
        render(expression,{})
    probe.assert_not_called()

def test_empty_loop_work_and_derived_collections_have_independent_limits():
    loop="{% for value in values %}{% endfor %}"
    with pytest.raises(RenderingLimit):
        render(loop*11,{"values":list(range(1000))})
    assert render(loop*10+"done",{"values":list(range(1000))})=="done"
    with pytest.raises(RenderingLimit):
        render("{% for value in values * 2 %}{% endfor %}",{"values":list(range(1000))})
    # The injected iterator is the only trusted callable; user calls remain blocked.
    with pytest.raises(SecurityError):
        render("{{ function() }}",{"function":"not callable"})
