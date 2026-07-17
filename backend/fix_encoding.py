"""修复 audit_logs.json 中 GBK→Latin-1 乱码的条目"""
import json
import os
import re

LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "audit_logs.json")

# 需要修复的前缀（UTF-8 正确部分）+ 后缀（GBK→Latin-1 乱码部分）
COMMON_PREFIXES = [
    "上传文档: ",
    "删除文档: ",
    "[RAG问答] 用户提问: ",
]


def try_fix_gbk_garbled(text: str) -> str:
    """检测并修复 GBK 字节被当作 Latin-1 存储的乱码"""
    if not text:
        return text

    # 尝试检测字符串中是否包含 Latin-1 范围内的可疑序列
    # GBK 首字节: 0x81-0xFE, 在 Latin-1 中映射为 \x81-\xfe
    # GBK 次字节: 0x40-0xFE, 在 Latin-1 中映射为 @
    # (部分拉丁-1 字符)
    fixed_parts = []
    i = 0
    while i < len(text):
        c = text[i]
        cp = ord(c)
        # GBK 首字节范围: 0x81-0xFE (129-254)
        # 在 Latin-1 中这些对应 characters U+0081 to U+00FE
        if 0x80 <= cp <= 0xFE and i + 1 < len(text):
            c2 = text[i + 1]
            cp2 = ord(c2)
            # GBK 次字节: 0x40-0x7E, 0x80-0xFE
            if 0x40 <= cp2 <= 0x7E or 0x80 <= cp2 <= 0xFE:
                # 这可能是 GBK 字节对
                # 收集连续的 GBK 双字节序列
                gbk_bytes = bytearray()
                while i < len(text):
                    cp_ = ord(text[i])
                    if 0x81 <= cp_ <= 0xFE and i + 1 < len(text):
                        cp2_ = ord(text[i + 1])
                        if 0x40 <= cp2_ <= 0x7E or 0x80 <= cp2_ <= 0xFE:
                            gbk_bytes.append(cp_)
                            gbk_bytes.append(cp2_)
                            i += 2
                            continue
                    break

                try:
                    decoded = gbk_bytes.decode("gbk")
                    # 检查解码后是否是合理的中文/文件名字符
                    if any('一' <= ch <= '鿿' or '　' <= ch <= '〿' for ch in decoded):
                        fixed_parts.append(decoded)
                        continue
                except Exception:
                    pass

                # 解码失败，保留原文
                fixed_parts.append(chr(cp_))
                # 回退，让外循环处理
                # 但已经消耗了 gbk_bytes 的前两个字节
                # 这是一个复杂的回退场景，简化处理

        fixed_parts.append(c)
        i += 1

    return "".join(fixed_parts)


def main():
    if not os.path.exists(LOG_FILE):
        print(f"File not found: {LOG_FILE}")
        return

    with open(LOG_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    fixed_count = 0
    for i, item in enumerate(data):
        text = item.get("operation_content", "")
        if not text:
            continue

        # 检查是否有乱码（包含 Latin-1 高字节序列）
        has_garbled = any(0x80 <= ord(c) <= 0xFE for c in text)
        if not has_garbled:
            continue

        # 对于已知前缀的模式，只修复前缀之后的部分
        fixed_text = None
        for prefix in COMMON_PREFIXES:
            if text.startswith(prefix):
                suffix = text[len(prefix):]
                fixed_suffix = try_fix_gbk_garbled(suffix)
                if fixed_suffix != suffix:
                    fixed_text = prefix + fixed_suffix
                    break

        if fixed_text is None:
            fixed_text = try_fix_gbk_garbled(text)

        if fixed_text != text:
            old = text
            item["operation_content"] = fixed_text
            print(f"[{i}] FIXED: {old[:50]}... -> {fixed_text[:80]}...")
            fixed_count += 1

    if fixed_count > 0:
        with open(LOG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(f"\nTotal fixed: {fixed_count} entries")
    else:
        print("No garbled entries found.")


if __name__ == "__main__":
    main()
