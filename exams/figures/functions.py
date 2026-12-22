"""Parse and evaluate graph functions with sympy, e.g. "x^2 - 4*x + 3", "2x+1", "abs(x-2)", "sqrt(x)".

Only a whitelist of names and characters is accepted, so a figure spec cannot run arbitrary code.
"""
import math
import re
from functools import lru_cache

import sympy
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

X = sympy.Symbol('x')
_ALLOWED = re.compile(r'^[0-9x+\-*/^().,\s a-z]*$')
_NAMES = {
    'x': X, 'pi': sympy.pi, 'e': sympy.E,
    'sqrt': sympy.sqrt, 'abs': sympy.Abs, 'Abs': sympy.Abs, 'exp': sympy.exp, 'log': sympy.log, 'ln': sympy.log,
    'sin': sympy.sin, 'cos': sympy.cos, 'tan': sympy.tan, 'floor': sympy.floor, 'ceil': sympy.ceiling,
}
_TRANSFORMS = standard_transformations + (implicit_multiplication_application, convert_xor)


class FunctionError(ValueError):
    pass


@lru_cache(maxsize=512)
def compile_fn(source):
    """Return a float -> float callable for the expression `source` in x."""
    src = str(source).strip()
    if not src or len(src) > 200 or not _ALLOWED.match(src):
        raise FunctionError(f'Function "{source}" has characters that are not allowed.')
    for word in re.findall(r'[a-z]+', src):
        if word not in _NAMES:
            raise FunctionError(f'Unknown name "{word}" in function "{source}".')
    try:
        expr = parse_expr(src, local_dict=dict(_NAMES), global_dict={'__builtins__': {}, **_sympy_globals()},
                          transformations=_TRANSFORMS, evaluate=True)
    except Exception as exc:  # sympy raises many kinds of errors for bad input
        raise FunctionError(f'Function "{source}" cannot be read: {exc}') from None
    if not isinstance(expr, sympy.Expr) or expr.free_symbols - {X}:
        raise FunctionError(f'Function "{source}" must use only x.')
    f = sympy.lambdify(X, expr, modules=[{'Abs': abs, 'floor': math.floor, 'ceiling': math.ceil}, 'math'])

    def call(x):
        try:
            v = f(float(x))
            if isinstance(v, complex):
                return math.nan
            v = float(v)
            return v if math.isfinite(v) else math.nan
        except (ValueError, ZeroDivisionError, OverflowError, TypeError):
            return math.nan

    return call


@lru_cache(maxsize=1)
def _sympy_globals():
    return {'Integer': sympy.Integer, 'Float': sympy.Float, 'Rational': sympy.Rational, 'Symbol': sympy.Symbol}


def evaluate(source, x):
    return compile_fn(source)(x)


def point_on(source, x, y, tol=1e-6):
    """True when (x, y) lies on y = f(x)."""
    v = evaluate(source, x)
    return not math.isnan(v) and abs(v - float(y)) <= tol * max(1.0, abs(float(y)))
