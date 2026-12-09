import matplotlib

matplotlib.use('Agg')  # 无头模式，不弹窗
import matplotlib.pyplot as plt
import io
import base64
import json
import ast

# 设置中文字体，防止图表里的中文变方块
plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei']
plt.rcParams['axes.unicode_minus'] = False


def generate_chart(data, x_key: str, y_key: str, chart_type: str = "bar") -> dict:
    """
    根据数据生成图表，返回 Base64 图片字符串。
    兼容传入 JSON 字符串或 Python 列表字符串。
    """
    try:
        # 1. 安全地解析字符串数据
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except json.JSONDecodeError:
                data = ast.literal_eval(data)

        if not data:
            return {"success": False, "error": "没有数据可供绘图"}

        # 2. 提取 X 和 Y 轴的数据
        x_data = [str(row.get(x_key, '未知')) for row in data]
        y_data = [float(row.get(y_key, 0)) for row in data]

        # 3. 开始画图
        plt.figure(figsize=(8, 5))

        if chart_type == "bar":
            plt.bar(x_data, y_data, color='skyblue')
        elif chart_type == "line":
            plt.plot(x_data, y_data, marker='o', color='orange')
        elif chart_type == "pie":
            plt.pie(y_data, labels=x_data, autopct='%1.1f%%')

        plt.title("数据分析图表")
        plt.xlabel(x_key)
        plt.ylabel(y_key)

        # 4. 保存到内存并转成 Base64
        buf = io.BytesIO()
        plt.savefig(buf, format='png', bbox_inches='tight')
        buf.seek(0)
        plt.close()

        img_base64 = base64.b64encode(buf.read()).decode('utf-8')
        return {"success": True, "image_base64": img_base64}

    except Exception as e:
        return {"success": False, "error": str(e)}