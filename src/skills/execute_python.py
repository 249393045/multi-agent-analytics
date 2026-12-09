import ast
import sys
import io
import builtins
import json

# 严格的黑名单：绝对禁止的模块和函数
FORBIDDEN_MODULES = {"os", "sys", "subprocess", "shutil", "socket", "requests", "urllib", "importlib"}
FORBIDDEN_FUNCTIONS = {"eval", "exec", "open", "compile", "globals", "locals"}


class SecurityVisitor(ast.NodeVisitor):
    def visit_Import(self, node):
        for alias in node.names:
            if alias.name.split('.')[0] in FORBIDDEN_MODULES:
                raise ValueError(f"安全拦截：禁止导入模块 {alias.name}")
        self.generic_visit(node)

    def visit_ImportFrom(self, node):
        if node.module and node.module.split('.')[0] in FORBIDDEN_MODULES:
            raise ValueError(f"安全拦截：禁止导入模块 {node.module}")
        self.generic_visit(node)

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_FUNCTIONS:
            raise ValueError(f"安全拦截：禁止调用函数 {node.func.id}")
        if isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_FUNCTIONS:
            raise ValueError(f"安全拦截：禁止调用方法 {node.func.attr}")
        self.generic_visit(node)


def safe_import(name, *args, **kwargs):
    """自定义的安全导入函数，只拦截黑名单里的模块"""
    root_module = name.split('.')[0]
    if root_module in FORBIDDEN_MODULES:
        raise ImportError(f"安全沙箱拦截：禁止导入模块 {name}")
    return __import__(name, *args, **kwargs)


def execute_python(code: str, data_context: str = "", extra_globals: dict = None) -> dict:
    try:
        # 1. AST 静态安检
        tree = ast.parse(code)
        SecurityVisitor().visit(tree)

        # 2. 准备安全的全局环境
        safe_builtins = {
            "print": print, "len": len, "range": range, "sum": sum, "min": min, "max": max,
            "abs": abs, "round": round, "str": str, "int": int, "float": float, "list": list,
            "dict": dict, "set": set, "tuple": tuple, "zip": zip, "enumerate": enumerate,
            "__import__": safe_import,  # 放行自定义的安全导入函数
            "__build_class__": builtins.__build_class__,  # 允许定义类
            "Exception": Exception, "ValueError": ValueError, "TypeError": TypeError,
            "True": True, "False": False, "None": None
        }

        env = {
            "__builtins__": safe_builtins,
            "data": data_context
        }

        if extra_globals:
            env.update(extra_globals)

        # 3. 捕获标准输出
        old_stdout = sys.stdout
        sys.stdout = io.StringIO()

        exec(code, env)
        output = sys.stdout.getvalue()

        sys.stdout = old_stdout
        return {"success": True, "output": output.strip()}

    except SyntaxError as e:
        return {"success": False, "error": f"语法错误: {e}"}
    except ValueError as e:
        return {"success": False, "error": str(e)}
    except Exception as e:
        return {"success": False, "error": f"执行出错: {type(e).__name__}: {e}"}