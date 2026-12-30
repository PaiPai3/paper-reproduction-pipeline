"""对输出完整函数的适配器保留原始代码，不修补错误或补写答案。"""
import re


def python_block(text):
    match = re.search(r"\x60{3}(?:python|py)?[ \t]*\r?\n(.*?)(?:\n\x60{3}|\Z)", text, re.I | re.S)
    return "\n" + (match[1] if match else text).strip()
