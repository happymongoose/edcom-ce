"""Bounded, sandboxed rendering for customer-authored transactional HTML."""
import json
import math
import re
import secrets
from jinja2 import nodes
from jinja2.exceptions import SecurityError
from jinja2.sandbox import ImmutableSandboxedEnvironment

MAX_SOURCE = 512 * 1024
MAX_OUTPUT = 1024 * 1024
MAX_VARIABLES = 256 * 1024
MAX_VALUE = 65536
MAX_ITEMS = 1000
NATIVE_TOKEN = re.compile(r"\{\{!![a-zA-Z][a-zA-Z0-9_]*(?:\|[^{}]{0,4096})?\}\}")

class RenderingLimit(SecurityError):
    pass

class EmailEnvironment(ImmutableSandboxedEnvironment):
    # Intercept before Jinja's constant folding can allocate oversized strings.
    intercepted_binops = frozenset(("+", "-", "*", "/", "//", "%", "**"))
    def is_safe_callable(self, obj):
        return obj is getattr(self, '_render_iterator', None)
    def call_binop(self, context, operator, left, right):
        if operator == "%" and isinstance(left, str):
            raise RenderingLimit("String formatting expressions are not supported")
        for value in (left, right):
            if isinstance(value, (int, float)) and (not math.isfinite(value) or abs(value) > 10**9):
                raise RenderingLimit("Numeric expression exceeds its limit")
        if operator == "*" and isinstance(left, (str, list, tuple)) and isinstance(right, int):
            if len(left) * max(0, right) > (MAX_VALUE if isinstance(left,str) else MAX_ITEMS):
                raise RenderingLimit("Repeated value exceeds its limit")
        if operator == "*" and isinstance(right, (str, list, tuple)) and isinstance(left, int):
            if len(right) * max(0, left) > (MAX_VALUE if isinstance(right,str) else MAX_ITEMS):
                raise RenderingLimit("Repeated value exceeds its limit")
        if operator == "+" and isinstance(left, (str, list, tuple)) and isinstance(right, type(left)):
            if len(left) + len(right) > (MAX_VALUE if isinstance(left,str) else MAX_ITEMS):
                raise RenderingLimit("Combined value exceeds its limit")
        if operator == "**" and (not isinstance(right, (int,float)) or abs(right) > 16):
            raise RenderingLimit("Power expression exceeds its limit")
        value = super().call_binop(context, operator, left, right)
        if isinstance(value, (int,float)) and (not math.isfinite(value) or abs(value) > 10**12):
            raise RenderingLimit("Numeric result exceeds its limit")
        return value

def _variables(value, depth=0, budget=None):
    budget = [10000] if budget is None else budget
    budget[0] -= 1
    if depth > 10 or budget[0] < 0:
        raise RenderingLimit("Variables exceed their structural limit")
    if value is None or type(value) in (bool,int,float):
        return
    if isinstance(value,str):
        if len(value) > MAX_VALUE:
            raise RenderingLimit("Variable value exceeds its limit")
        return
    if type(value) not in (dict,list) or len(value)>MAX_ITEMS:
        raise RenderingLimit("Only bounded JSON variables are supported")
    if isinstance(value,dict):
        if any(not isinstance(k,str) or len(k)>MAX_VALUE for k in value):
            raise RenderingLimit("Invalid variable name")
        value = value.values()
    for child in value:
        _variables(child,depth+1,budget)

def _join(values, delimiter=""):
    values=list(values)
    if len(values)>MAX_ITEMS or not isinstance(delimiter,str):
        raise RenderingLimit("Joined value exceeds its limit")
    strings=[str(x) for x in values]
    if sum(map(len,strings))+max(0,len(strings)-1)*len(delimiter)>MAX_VALUE:
        raise RenderingLimit("Joined value exceeds its limit")
    return delimiter.join(strings)

def render_raw_transactional(source, variables):
    if not isinstance(source,str) or len(source.encode("utf-8"))>MAX_SOURCE or not isinstance(variables,dict):
        raise RenderingLimit("Invalid template or variables")
    _variables(variables)
    if len(json.dumps(variables,ensure_ascii=False,allow_nan=False).encode("utf-8"))>MAX_VARIABLES:
        raise RenderingLimit("Variables exceed their size limit")
    environment=EmailEnvironment(autoescape=True)
    environment.globals.clear()
    allowed={"escape","e","upper","lower","capitalize","title","trim","default","d",
             "length","int","float","round","first","last","items"}
    environment.filters={k:v for k,v in environment.filters.items() if k in allowed}
    environment.filters["join"]=_join
    # Editor/native tokens are literal instructions for the later HTML/link
    # stage, not Jinja expressions. Random markers cannot collide with input.
    prefix="EDCOM_NATIVE_"+secrets.token_hex(24)+"_"
    tokens=[]
    def protect(match):
        tokens.append(match.group())
        return prefix+str(len(tokens)-1)+"_END"
    prepared=NATIVE_TOKEN.sub(protect,source)
    tree=environment.parse(prepared)
    all_nodes=list(tree.find_all(nodes.Node))
    if len(all_nodes)>2000:
        raise RenderingLimit("Template exceeds its structural limit")
    disallowed=(nodes.Call,nodes.Import,nodes.FromImport,nodes.Include,nodes.Extends,
                nodes.Macro,nodes.CallBlock,nodes.Assign,nodes.AssignBlock,nodes.FilterBlock,nodes.Concat,
                nodes.EvalContextModifier,nodes.ScopedEvalContextModifier)
    for node in all_nodes:
        if isinstance(node,nodes.Getattr) and node.attr.startswith("_"):
            raise SecurityError("Private attributes are not supported")
        if isinstance(node,disallowed):
            raise SecurityError("This template operation is not supported")
        if isinstance(node,nodes.For) and (node.recursive or any(isinstance(n,nodes.For) for n in node.find_all(nodes.Node))):
            raise RenderingLimit("Nested or recursive loops are not supported")
    # Count iterations across every loop, including empty bodies. Output
    # limits alone cannot bound a template which does lots of work silently.
    iteration_budget=[10000]
    def bounded_iter(values):
        for value in values:
            iteration_budget[0]-=1
            if iteration_budget[0]<0:
                raise RenderingLimit("Template exceeds its iteration limit")
            yield value
    iterator_name="_edcom_iter_"+secrets.token_hex(24)
    environment._render_iterator=bounded_iter
    environment.globals[iterator_name]=bounded_iter
    for node in all_nodes:
        if isinstance(node,nodes.For):
            node.iter=nodes.Call(nodes.Name(iterator_name,"load"),[node.iter],[],None,None).set_lineno(node.lineno)
    template=environment.from_string(tree)
    output=[];size=0
    for chunk in template.generate(**variables):
        size+=len(chunk.encode("utf-8"))
        if size>MAX_OUTPUT:
            raise RenderingLimit("Rendered email exceeds its size limit")
        output.append(chunk)
    result="".join(output)
    for index,token in enumerate(tokens):
        result=result.replace(prefix+str(index)+"_END",token)
    if len(result.encode("utf-8"))>MAX_OUTPUT:
        raise RenderingLimit("Rendered email exceeds its size limit")
    return result
