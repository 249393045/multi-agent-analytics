import ast
import sys
import io
from typing import Any

# 黑名单：包含这些模块或函数的代码一律拒绝
FORBIDDEN_MODULES = {"os", "sys", "subprocess", "shutil", "socket", "requests", "urllib", "importlib"}
FORBIDDEN_FUNCTIONS = {"eval", "exec", "open", "compile", "__import__", "globals", "locals"}


class SecurityVisitor(ast.NodeVisitor):
    """AST 安全检查器"""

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
        # 拦截被禁止的函数调用
        if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_FUNCTIONS:
            raise ValueError(f"安全拦截：禁止调用函数 {node.func.id}")
        # 拦截 getattr(obj, 'system') 这种绕过手段
        if isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_FUNCTIONS:
            raise ValueError(f"安全拦截：禁止调用方法 {node.func.attr}")
        self.generic_visit(node)


def execute_python(code: str, data_context: str = "") -> dict:
    """
    执行 Python 代码并返回 stdout 的结果。
    支持通过 data_context 传入预定义数据（比如 SQL 查询结果）。
    """
    try:
        # 1. 语法树安检
        tree = ast.parse(code)
        SecurityVisitor().visit(tree)

        # 2. 准备受限的执行环境
        # 只允许最基础的内置函数，连 __builtins__ 都尽量剥离
        safe_builtins = {
            "print": print, "len": len, "range": range, "sum": sum, "min": min, "max": max,
            "abs": abs, "round": round, "str": str, "int": int, "float": float, "list": list,
            "dict": dict, "set": set, "tuple": tuple, "zip": zip, "enumerate": enumerate
        }

        env = {
            "__builtins__": safe_builtins,
            "data": data_context  # 把前端传来的数据塞进变量
        }

        # 3. 重定向标准输出，捕获 print 的内容
        old_stdout = sys.stdout
        sys.stdout = io.StringIO()

        # 4. 执行代码
        exec(code, env)
        output = sys.stdout.getvalue()

        # 5. 恢复标准输出
        sys.stdout = old_stdout

        return {"success": True, "output": output.strip()}

    except SyntaxError as e:
        return {"success": False, "error": f"语法错误: {e}"}
    except ValueError as e:
        return {"success": False, "error": str(e)}
    except Exception as e:
        return {"success": False, "error": f"执行出错: {type(e).__name__}: {e}"}