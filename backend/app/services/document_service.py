"""
文档解析服务模块

提供统一的文档解析与智能文本分块能力，兼容 PDF、DOCX、Markdown 三种常见格式。
采用单例模式，全局复用同一实例，避免重复初始化。

PDF 解析支持双重策略：
  1. pypdf 提取文字层（适用于文字型 PDF）
  2. OCR 回退（适用于扫描版/图片型 PDF，依赖 Tesseract + Poppler）

使用方式:
    from app.services import DocumentService

    service = DocumentService.get_instance()
    chunks = service.parse_document("report.pdf")
"""

import logging
import os
from typing import List
from pathlib import Path

logger = logging.getLogger(__name__)


class DocumentService:
    """
    文档解析服务（单例模式）

    提供多格式文档解析（PDF / DOCX / Markdown）与结构化语义分块能力。

    特性:
      - 单例模式：全局唯一实例，get_instance() 获取
      - 根据文件后缀自动分发到对应解析方法
      - Markdown: 按标题层级（# ## ###）拆分，保留章节语义完整
      - Word / PDF: 按自然段落 + 字数阈值拆分，段落不被切断
      - 超长段落: 在句子边界截断（。. ！! ？?）
      - 超长句子: 兜底回退到固定大小 + 重叠切分
      - 所有方法对空白字符做规范化处理，保证输出整洁

    使用方式:
        service = DocumentService.get_instance()
        chunks = service.parse_document("doc.pdf")        # → List[str]
        chunks = service.parse_document("doc.docx")       # → List[str]
        chunks = service.parse_document("doc.md")         # → List[str]
    """

    # ------------------------------------------------------------------
    # 单例
    # ------------------------------------------------------------------
    _instance = None

    @classmethod
    def get_instance(
        cls, chunk_size: int = 500, chunk_overlap: int = 50
    ) -> "DocumentService":
        """
        获取全局唯一实例

        首次调用时创建实例，后续调用返回同一实例。

        Args:
            chunk_size:   文本分块大小（字符数），默认 500
            chunk_overlap: 相邻文本块重叠字符数，默认 50

        Returns:
            DocumentService: 全局唯一实例
        """
        if cls._instance is None:
            cls._instance = cls(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
        return cls._instance

    # ------------------------------------------------------------------
    # 支持的文件扩展名映射
    # ------------------------------------------------------------------
    _EXTENSION_MAP = {
        ".pdf": "pdf",
        ".docx": "docx",
        ".doc": "docx",
        ".md": "md",
        ".markdown": "md",
        ".txt": "text",
    }

    # ------------------------------------------------------------------
    # 构造
    # ------------------------------------------------------------------

    def __init__(self, chunk_size: int = 500, chunk_overlap: int = 50):
        """
        初始化文档解析服务

        Args:
            chunk_size:   文本分块大小（字符数），默认 500
            chunk_overlap: 相邻文本块重叠字符数，默认 50，保证语义不因分块断裂
        """
        if chunk_size <= 0:
            raise ValueError(f"chunk_size 必须 > 0，当前值: {chunk_size}")
        if chunk_overlap < 0:
            raise ValueError(f"chunk_overlap 不能为负数，当前值: {chunk_overlap}")
        if chunk_overlap >= chunk_size:
            raise ValueError(
                f"chunk_overlap ({chunk_overlap}) 必须 < chunk_size ({chunk_size})"
            )

        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    # ==================================================================
    # 文档解析方法（返回原始全文文本）
    # ==================================================================

    def parse_pdf(self, file_path: str) -> str:
        """
        解析 PDF 文件，返回去除多余空白后的全文文本

        基于 pypdf 逐页提取文本，以双换行拼接各页内容，
        并清理段落内多余空白字符。

        Args:
            file_path: PDF 文件绝对路径

        Returns:
            str: 清理后的 PDF 全文文本

        Raises:
            FileNotFoundError: 文件不存在
            ValueError:        文件格式无效或无法解析
        """
        file_path = self._validate_path(file_path, ".pdf")

        try:
            from pypdf import PdfReader

            reader = PdfReader(str(file_path))
            page_texts: List[str] = []

            for page in reader.pages:
                page_text = page.extract_text()
                if page_text and page_text.strip():
                    page_texts.append(page_text.strip())

            if page_texts:
                full_text = "\n\n".join(page_texts)
                return self._clean_text(full_text)

            # no text found — fallback to OCR
            logger.info("pypdf 未提取到文本，尝试 OCR 识别: %s", file_path)
            return self._ocr_pdf(str(file_path))

        except ValueError:
            # 直接透传我们主动抛出的 ValueError（含友好提示）
            raise
        except Exception as e:
            raise ValueError(f"PDF 文件解析失败: {e}") from e

    # ------------------------------------------------------------------
    # OCR 回退：处理扫描版 / 图片型 PDF
    # ------------------------------------------------------------------

    def _ocr_pdf(self, file_path: str) -> str:
        """
        OCR 回退解析：将 PDF 逐页渲染为图片，通过 Tesseract 提取文字

        当 pypdf 无法从 PDF 文字层提取文本时（如扫描版、图片型 PDF），
        自动回退到此方法进行光学字符识别。

        Args:
            file_path: PDF 文件绝对路径

        Returns:
            str: OCR 识别后的全文文本

        Raises:
            ValueError: OCR 组件未安装、识别失败或图片质量过低
        """
        # -- 解析 OCR 配置 --
        tesseract_cmd = os.getenv(
            "TESSERACT_CMD",
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        )
        tessdata_dir = os.getenv(
            "TESSDATA_PREFIX",
            r"C:\Program Files\Tesseract-OCR\tessdata",
        )
        poppler_path = os.getenv("POPPLER_BIN_PATH", None)

        # -- 检查 Tesseract 可执行文件 --
        if not os.path.exists(tesseract_cmd):
            raise ValueError(
                "Tesseract OCR 未安装或路径不正确，"
                f"请确认 TESSERACT_CMD 环境变量指向 tesseract.exe: {tesseract_cmd}"
            )

        # -- 检查语言包 --
        import subprocess
        try:
            env = os.environ.copy()
            env["TESSDATA_PREFIX"] = tessdata_dir
            result = subprocess.run(
                [tesseract_cmd, "--list-langs"],
                capture_output=True, text=True, timeout=10, env=env,
            )
            installed_langs = result.stdout.strip().split("\n")[1:] if result.stdout else []
        except Exception:
            installed_langs = []

        # 优先 chi_sim+eng，其次 eng 单语言，否则报错
        if "chi_sim" in installed_langs and "eng" in installed_langs:
            ocr_lang = "chi_sim+eng"
        elif "eng" in installed_langs:
            ocr_lang = "eng"
        elif "chi_sim" in installed_langs:
            ocr_lang = "chi_sim"
        else:
            raise ValueError(
                "Tesseract 未安装中文或英文语言包，无法进行 OCR 识别。"
                "请下载 chi_sim.traineddata 和 eng.traineddata "
                f"到 {tessdata_dir} 目录"
            )

        # -- 导入 OCR 依赖 --
        try:
            import pytesseract
            from pdf2image import convert_from_path
        except ImportError as e:
            raise ValueError(
                f"OCR 组件未安装 ({e})，无法处理扫描版 PDF。"
                "请执行: pip install pytesseract pdf2image"
            ) from e

        # -- 配置 Tesseract --
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
        if tessdata_dir:
            os.environ.setdefault("TESSDATA_PREFIX", tessdata_dir)

        # -- PDF 转图片 + OCR --
        try:
            convert_kwargs = {"dpi": 300}
            if poppler_path:
                convert_kwargs["poppler_path"] = poppler_path

            images = convert_from_path(file_path, **convert_kwargs)
            if not images:
                raise ValueError("PDF 无法转换为图片（文件可能损坏或为空）")

            logger.info("OCR: 共 %d 页待识别", len(images))

            page_texts: List[str] = []
            for i, image in enumerate(images):
                try:
                    text = pytesseract.image_to_string(image, lang=ocr_lang)
                    if text and text.strip():
                        page_texts.append(text.strip())
                except Exception as page_err:
                    logger.warning("OCR 第 %d 页识别失败: %s", i + 1, page_err)
                    continue

            if not page_texts:
                raise ValueError(
                    "PDF 文件中未提取到文本内容，OCR 也无法识别"
                    "（图片质量可能过低或文字不清晰）"
                )

            logger.info(
                "OCR 成功识别 %d/%d 页文本",
                len(page_texts), len(images),
            )
            full_text = "\n\n".join(page_texts)
            return self._clean_text(full_text)

        except ValueError:
            raise
        except Exception as e:
            raise ValueError(f"OCR 识别失败 ({file_path}): {e}") from e

    def parse_docx(self, file_path: str) -> str:
        """
        解析 Word (docx) 文件，返回段落拼接后的全文文本

        基于 python-docx 提取所有段落文本与表格内容，
        以换行符拼接为完整内容，保留标题层级标记。

        Args:
            file_path: docx 文件绝对路径

        Returns:
            str: 拼接后的 Word 全文文本

        Raises:
            FileNotFoundError: 文件不存在
            ValueError:        文件格式无效或无法解析
        """
        file_path = self._validate_path(file_path, ".docx")

        try:
            from docx import Document

            doc = Document(str(file_path))
            text_parts: List[str] = []

            for para in doc.paragraphs:
                para_text = para.text.strip()
                if para_text:
                    if para.style.name.startswith("Heading"):
                        level = para.style.name.replace("Heading", "").strip()
                        text_parts.append(f"[H{level}] {para_text}")
                    else:
                        text_parts.append(para_text)

            for table in doc.tables:
                for row in table.rows:
                    row_text = " | ".join(
                        cell.text.strip() for cell in row.cells if cell.text.strip()
                    )
                    if row_text:
                        text_parts.append(row_text)

            if not text_parts:
                raise ValueError(f"Word 文件中未提取到文本内容: {file_path}")

            return "\n".join(text_parts)

        except Exception as e:
            raise ValueError(f"Word 文件解析失败 ({file_path}): {e}") from e

    def parse_md(self, file_path: str) -> str:
        """
        解析 Markdown 文件，返回原始文本内容

        直接以 UTF-8 编码读取 Markdown 文件全文，
        保留标题层级、代码块、列表等 Markdown 结构信息。

        Args:
            file_path: Markdown 文件绝对路径

        Returns:
            str: Markdown 文件原始文本内容

        Raises:
            FileNotFoundError: 文件不存在
            ValueError:        文件格式无效或无法读取
        """
        file_path = self._validate_path(file_path, ".md", ".markdown", ".txt")

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                full_text = f.read()

            if not full_text or not full_text.strip():
                raise ValueError(f"文件内容为空: {file_path}")

            return full_text.strip()

        except UnicodeDecodeError as e:
            raise ValueError(f"文件编码错误 ({file_path}): {e}") from e
        except Exception as e:
            raise ValueError(f"文件读取失败 ({file_path}): {e}") from e

    # ==================================================================
    # 文本分块方法
    # ==================================================================

    def chunk_text(self, text: str, file_type: str = "text") -> List[str]:
        """
        结构化语义分块（统一入口）

        根据文件类型选择最优分块策略，保证语义单元不被拆分到不同分块中。

        分块策略:
          - Markdown (md):             按标题层级（# ## ###）拆分，章节语义完整
          - Word / PDF (docx / pdf):   按自然段落 + 字数阈值拆分，段落不被切断
          - 超长段落:                  在句子边界截断（。. ！! ？?）
          - 超长句子:                  兜底回退到固定大小 + 重叠切分

        Args:
            text:      待分块的原始文本
            file_type: 文件类型标识（"md" | "docx" | "pdf" | "text"），
                       默认 "text"，影响分块策略选择

        Returns:
            List[str]: 分块后的文本列表，按原始顺序排列。
                       空文本返回空列表。
        """
        if not text or not text.strip():
            return []

        text = text.strip()
        if len(text) <= self.chunk_size:
            return [text]

        if file_type in ("md", "markdown"):
            return self._chunk_by_headings(text)
        else:
            return self._chunk_by_paragraphs(text)

    # ------------------------------------------------------------------
    # Markdown 标题层级分块
    # ------------------------------------------------------------------

    def _chunk_by_headings(self, text: str) -> List[str]:
        """
        按 Markdown 标题层级拆分文档，保留章节语义完整性

        策略:
          1. 识别所有 # 开头的标题行，将文档切分为若干章节
          2. 章节文本 ≤ chunk_size → 作为一个完整分块（标题 + 正文）
          3. 章节文本 > chunk_size → 标题作为上下文前缀，
             正文按段落进一步拆分，每个子块携带原标题上下文

        Args:
            text: Markdown 原始文本

        Returns:
            List[str]: 按章节顺序排列的分块列表
        """
        import re

        # 匹配 Markdown 标题行（行首 1-6 个 # 后跟空格和标题文本）
        heading_pattern = re.compile(r"^(#{1,6}\s+.+)$", re.MULTILINE)

        # 查找所有标题行的位置
        heading_matches = list(heading_pattern.finditer(text))

        if not heading_matches:
            # 无标题结构的 Markdown，回退到段落分块
            return self._chunk_by_paragraphs(text)

        chunks: List[str] = []

        for i, match in enumerate(heading_matches):
            heading_line = match.group(1)
            section_start = match.start()
            # 章节结束位置：下一个标题的起始，或文本末尾
            if i + 1 < len(heading_matches):
                section_end = heading_matches[i + 1].start()
            else:
                section_end = len(text)

            section_text = text[section_start:section_end].strip()

            if len(section_text) <= self.chunk_size:
                # 章节完整放入一个分块
                chunks.append(section_text)
            else:
                # 章节过大：标题作为上下文前缀，正文按段落拆分
                body_start = section_text.find("\n")
                if body_start > 0:
                    heading_line_clean = section_text[:body_start].strip()
                    body_text = section_text[body_start:].strip()
                    sub_chunks = self._chunk_by_paragraphs(
                        body_text, context_prefix=heading_line_clean,
                    )
                    chunks.extend(sub_chunks)
                else:
                    # 标题后无正文（单行标题），直接作为分块
                    chunks.append(section_text)

        return chunks

    # ------------------------------------------------------------------
    # 段落 / 句子级语义分块
    # ------------------------------------------------------------------

    def _chunk_by_paragraphs(
        self, text: str, context_prefix: str = "",
    ) -> List[str]:
        """
        按自然段落 + 字数阈值拆分，保证段落语义完整

        策略:
          1. 以双换行（段落边界）拆分文本
          2. 连续合并段落，直到逼近 chunk_size
          3. 单个段落超过 chunk_size → 在句子边界拆分
          4. 单个句子超过 chunk_size → 回退到固定大小 + 重叠切分

        Args:
            text:           待分块的文本
            context_prefix: 可选的上下文前缀（如所属章节标题），
                            附加到每个产出分块的开头

        Returns:
            List[str]: 按段落顺序排列的分块列表
        """
        import re

        # 按段落边界拆分（一个或多个空行）
        paragraphs = re.split(r"\n\s*\n", text)
        paragraphs = [p.strip() for p in paragraphs if p.strip()]

        if not paragraphs:
            return []

        # 上下文字首开销
        prefix_overhead = (len(context_prefix) + 2) if context_prefix else 0
        effective_limit = self.chunk_size - prefix_overhead

        chunks: List[str] = []
        current_parts: List[str] = []
        current_len = 0

        for para in paragraphs:
            para_len = len(para)

            # ── 单个段落超过有效上限 → 句子级拆分 ──
            if para_len > effective_limit:
                # 先落盘当前累积的段落
                if current_parts:
                    chunks.append(self._assemble_chunk(current_parts, context_prefix))
                    current_parts = []
                    current_len = 0

                # 在句子边界拆分超长段落
                sub_chunks = self._split_by_sentences(para, context_prefix)
                chunks.extend(sub_chunks)
                continue

            # ── 合并段落：当前累积 + 分隔符 + 新段落 ≤ 有效上限 ──
            separator_len = 2 if current_parts else 0  # 段落间的 "\n\n"
            if current_len + separator_len + para_len <= effective_limit:
                current_parts.append(para)
                current_len += separator_len + para_len
            else:
                # 落盘当前累积，开启新分块
                chunks.append(self._assemble_chunk(current_parts, context_prefix))
                current_parts = [para]
                current_len = para_len

        # 落盘最后一批段落
        if current_parts:
            chunks.append(self._assemble_chunk(current_parts, context_prefix))

        return chunks

    # ------------------------------------------------------------------
    # 句子级分块
    # ------------------------------------------------------------------

    def _split_by_sentences(
        self, text: str, context_prefix: str = "",
    ) -> List[str]:
        """
        在句子边界拆分文本，合并句子直至逼近 chunk_size

        拆分规则:
          中文句号（。）/ 英文句号（.）/ 感叹号（！!）/ 问号（？?）
          后跟空白或行尾时作为句子边界

        超长单句回退到固定大小 + 重叠的字符级切分，避免语义断裂。

        Args:
            text:           待拆分的文本
            context_prefix: 可选的上下文前缀

        Returns:
            List[str]: 按句子顺序排列的分块列表
        """
        import re

        # 在句末标点后跟空白处拆分
        sentences = re.split(r"(?<=[。.！？!?])\s+", text)
        sentences = [s.strip() for s in sentences if s.strip()]

        if not sentences:
            # 无句末标点可识别，直接回退
            fallback = self._fallback_chunk(text)
            if context_prefix:
                fallback = [f"{context_prefix}\n\n{f}" for f in fallback]
            return fallback

        prefix_overhead = (len(context_prefix) + 2) if context_prefix else 0
        effective_limit = self.chunk_size - prefix_overhead

        chunks: List[str] = []
        current_parts: List[str] = []
        current_len = 0

        for sent in sentences:
            sent_len = len(sent)

            # ── 单个句子超过有效上限 → 兜底字符级切分 ──
            if sent_len > effective_limit:
                if current_parts:
                    chunks.append(self._assemble_chunk(current_parts, context_prefix, separator=""))
                    current_parts = []
                    current_len = 0

                fallback_chunks = self._fallback_chunk(sent)
                if context_prefix:
                    fallback_chunks = [
                        f"{context_prefix}\n\n{fc}" for fc in fallback_chunks
                    ]
                chunks.extend(fallback_chunks)
                continue

            # ── 合并句子 ──
            if current_len + sent_len <= effective_limit:
                current_parts.append(sent)
                current_len += sent_len
            else:
                chunks.append(self._assemble_chunk(current_parts, context_prefix, separator=""))
                current_parts = [sent]
                current_len = sent_len

        if current_parts:
            chunks.append(self._assemble_chunk(current_parts, context_prefix, separator=""))

        return chunks

    # ------------------------------------------------------------------
    # 兜底：固定大小 + 重叠切分（保留原有逻辑）
    # ------------------------------------------------------------------

    def _fallback_chunk(self, text: str) -> List[str]:
        """
        固定大小 + 重叠长度的字符级切分（兜底策略）

        当段落和句子边界均无法有效切分时（如超长单句、无标点文本），
        回退到此逻辑，保证任何文本都能被切分。

        策略:
          1. 优先在分隔符位置切分（\\n\\n → \\n → 。 → . → 空格）
          2. 每个 chunk 长度不超过 chunk_size
          3. 相邻 chunk 之间保留 chunk_overlap 字符重叠

        Args:
            text: 待切分的原始文本

        Returns:
            List[str]: 切分后的文本列表
        """
        text = text.strip()
        if len(text) <= self.chunk_size:
            return [text]

        chunks: List[str] = []
        start = 0

        while start < len(text):
            end = start + self.chunk_size

            if end >= len(text):
                chunk = text[start:].strip()
                if chunk:
                    chunks.append(chunk)
                break

            window = text[start:end]
            split_pos = self._find_split_position(window)

            if split_pos > 0:
                end = start + split_pos

            chunk = text[start:end].strip()
            if chunk:
                chunks.append(chunk)

            step = len(chunk) - self.chunk_overlap
            start += max(step, 1)

        return chunks

    # ------------------------------------------------------------------
    # 辅助：组装分块
    # ------------------------------------------------------------------

    @staticmethod
    def _assemble_chunk(
        parts: List[str], prefix: str = "", separator: str = "\n\n",
    ) -> str:
        """
        将段落/句子片段列表组装为一个完整分块

        Args:
            parts:     文本片段列表（段落或句子）
            prefix:    可选的上下文前缀（如所属章节标题）
            separator: 片段之间的连接符，段落用 "\\n\\n"，句子用 ""

        Returns:
            str: 组装后的完整分块文本
        """
        body = separator.join(parts)
        if prefix:
            return f"{prefix}\n\n{body}"
        return body

    # ==================================================================
    # 统一入口
    # ==================================================================

    def parse_document(self, file_path: str) -> List[str]:
        """
        文档解析统一入口

        根据文件后缀自动调用对应解析方法（pdf / docx / md），
        解析后自动执行文本分块，返回分块后的文本列表。

        Args:
            file_path: 文件绝对路径

        Returns:
            List[str]: 解析并分块后的文本列表

        Raises:
            ValueError:        不支持的文件格式
            FileNotFoundError: 文件不存在
        """
        suffix = Path(file_path).suffix.lower()
        file_type = self._EXTENSION_MAP.get(suffix)

        if file_type is None:
            supported = ", ".join(self._EXTENSION_MAP.keys())
            raise ValueError(
                f"不支持的文件格式: {suffix}，支持的类型: {supported}"
            )

        if file_type == "pdf":
            full_text = self.parse_pdf(file_path)
        elif file_type == "docx":
            full_text = self.parse_docx(file_path)
        elif file_type == "md":
            full_text = self.parse_md(file_path)
        elif file_type == "text":
            full_text = self.parse_md(file_path)
        else:
            raise ValueError(f"不支持的文件类型: {file_type}")

        return self.chunk_text(full_text, file_type=file_type)

    # ==================================================================
    # 内部辅助方法
    # ==================================================================

    @staticmethod
    def _validate_path(file_path: str, *expected_suffixes: str) -> Path:
        """校验文件路径合法、存在且扩展名匹配"""
        if not file_path:
            raise ValueError("文件路径不能为空")

        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"文件不存在: {file_path}")

        suffix = path.suffix.lower()
        if expected_suffixes and suffix not in expected_suffixes:
            expected = " / ".join(expected_suffixes)
            raise ValueError(
                f"不支持的文件格式: {suffix}，期望格式: {expected}"
            )

        return path

    @staticmethod
    def _clean_text(text: str) -> str:
        """
        清理文本中的多余空白字符

        - 合并连续空格/制表符为单个空格
        - 将连续 3 个以上的换行压缩为双换行
        - 去除行首行尾空白
        """
        import re

        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        lines = [line.strip() for line in text.splitlines()]
        text = "\n".join(lines)
        return text.strip()

    @staticmethod
    def _find_split_position(window: str) -> int:
        """
        在文本窗口中查找最佳切分位置

        依次尝试按以下优先级查找可切分位置:
          双换行 → 单换行 → 中文句号 → 英文句号 → 中文感叹号/问号 → 空格

        总是返回分隔符之后的位置，确保分隔符归属到前一个 chunk。
        """
        separators = [
            "\n\n", "\n", "。", ". ", ".", "！", "？", "? ", "?", " ",
        ]

        for sep in separators:
            pos = window.rfind(sep)
            if pos > 0:
                return pos + len(sep)

        return 0
