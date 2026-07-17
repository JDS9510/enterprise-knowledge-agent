"""
文档解析与分块模块

支持 PDF、Word (docx)、Markdown、纯文本等常见企业文档格式的解析，
并提供统一的智能文本分块能力，为后续向量化入库做准备。
"""

from typing import List, Optional
from pathlib import Path


class DocumentChunk:
    """
    文档分块数据模型

    Attributes:
        content:     分块文本内容
        metadata:    分块元数据（来源文件、页码、章节等）
        chunk_index: 分块在文档中的序号
    """

    def __init__(self, content: str, metadata: dict, chunk_index: int):
        self.content = content
        self.metadata = metadata
        self.chunk_index = chunk_index

    def __repr__(self) -> str:
        return f"DocumentChunk(index={self.chunk_index}, source={self.metadata.get('source', 'unknown')})"


class DocumentParser:
    """
    文档解析器

    将多格式的企业文档解析为结构化文本，并按可配置策略进行智能分块。
    所有文档最终统一输出为 DocumentChunk 列表，供 EmbeddingService 消费。

    使用方式:
        parser = DocumentParser(config=RAGConfig.from_env())
        chunks = parser.parse_pdf("document.pdf")
        chunks = parser.parse_docx("document.docx")
        chunks = parser.parse_markdown("document.md")
    """

    def __init__(self, config):
        """
        初始化文档解析器

        Args:
            config: RAGConfig 实例，提供分块参数（chunk_size, chunk_overlap 等）
        """
        self.config = config

    # ------------------------------------------------------------------
    # 文档解析方法
    # ------------------------------------------------------------------

    def parse_pdf(self, file_path: str | Path) -> List[DocumentChunk]:
        """
        解析 PDF 文件并分块

        基于 pypdf 提取 PDF 中的文本内容，保留页码等元数据，
        解析完成后自动调用 split_text 进行智能分块。

        Args:
            file_path: PDF 文件绝对路径

        Returns:
            List[DocumentChunk]: 按顺序排列的文档块列表

        Raises:
            FileNotFoundError:  文件不存在
            ValueError:         文件格式无效或无法解析
        """
        file_path = Path(file_path)

        # 空值判断: 文件路径不能为空
        if not file_path:
            raise ValueError("文件路径不能为空")

        # 异常处理: 文件不存在
        if not file_path.exists():
            raise FileNotFoundError(f"PDF 文件不存在: {file_path}")

        # 异常处理: 文件扩展名校验
        if file_path.suffix.lower() != ".pdf":
            raise ValueError(f"不支持的文件格式: {file_path.suffix}，期望 .pdf")

        try:
            from pypdf import PdfReader

            reader = PdfReader(str(file_path))
            full_text_parts: List[str] = []

            for page in reader.pages:
                page_text = page.extract_text()
                if page_text and page_text.strip():
                    full_text_parts.append(page_text.strip())

            if not full_text_parts:
                raise ValueError(f"PDF 文件中未提取到文本内容: {file_path}")

            full_text = "\n\n".join(full_text_parts)
        except Exception as e:
            raise ValueError(f"PDF 文件解析失败 ({file_path}): {e}") from e

        # 解析完成后自动调用 split_text 进行智能分块
        metadata = {
            "source": str(file_path),
            "file_name": file_path.name,
            "file_type": "pdf",
        }
        return self.split_text(full_text, metadata)

    def parse_docx(self, file_path: str | Path) -> List[DocumentChunk]:
        """
        解析 Word (docx) 文件并分块

        基于 python-docx 提取 .docx 文件中的段落文本、表格内容，保留标题层级，
        解析完成后自动调用 split_text 进行智能分块。

        Args:
            file_path: docx 文件绝对路径

        Returns:
            List[DocumentChunk]: 按顺序排列的文档块列表

        Raises:
            FileNotFoundError:  文件不存在
            ValueError:         文件格式无效或无法解析
        """
        file_path = Path(file_path)

        # 空值判断: 文件路径不能为空
        if not file_path:
            raise ValueError("文件路径不能为空")

        # 异常处理: 文件不存在
        if not file_path.exists():
            raise FileNotFoundError(f"Word 文件不存在: {file_path}")

        # 异常处理: 文件扩展名校验
        if file_path.suffix.lower() != ".docx":
            raise ValueError(f"不支持的文件格式: {file_path.suffix}，期望 .docx")

        try:
            from docx import Document

            doc = Document(str(file_path))
            text_parts: List[str] = []

            for para in doc.paragraphs:
                para_text = para.text.strip()
                if para_text:
                    # 保留标题层级信息作为标记
                    if para.style.name.startswith("Heading"):
                        level = para.style.name.replace("Heading", "").strip()
                        text_parts.append(f"[H{level}] {para_text}")
                    else:
                        text_parts.append(para_text)

            # 提取表格内容
            for table in doc.tables:
                for row in table.rows:
                    row_text = " | ".join(
                        cell.text.strip() for cell in row.cells if cell.text.strip()
                    )
                    if row_text:
                        text_parts.append(row_text)

            if not text_parts:
                raise ValueError(f"Word 文件中未提取到文本内容: {file_path}")

            full_text = "\n".join(text_parts)
        except Exception as e:
            raise ValueError(f"Word 文件解析失败 ({file_path}): {e}") from e

        # 解析完成后自动调用 split_text 进行智能分块
        metadata = {
            "source": str(file_path),
            "file_name": file_path.name,
            "file_type": "docx",
        }
        return self.split_text(full_text, metadata)

    def parse_markdown(self, file_path: str | Path) -> List[DocumentChunk]:
        """
        解析 Markdown 文件并分块

        原生读取 Markdown 文件文本，保留 Markdown 标题层级、代码块、列表等结构信息，
        解析完成后自动调用 split_text 进行智能分块。

        Args:
            file_path: Markdown 文件绝对路径

        Returns:
            List[DocumentChunk]: 按顺序排列的文档块列表

        Raises:
            FileNotFoundError:  文件不存在
            ValueError:         文件格式无效
        """
        file_path = Path(file_path)

        # 空值判断: 文件路径不能为空
        if not file_path:
            raise ValueError("文件路径不能为空")

        # 异常处理: 文件不存在
        if not file_path.exists():
            raise FileNotFoundError(f"Markdown 文件不存在: {file_path}")

        # 异常处理: 文件扩展名校验
        if file_path.suffix.lower() not in (".md", ".markdown"):
            raise ValueError(f"不支持的文件格式: {file_path.suffix}，期望 .md")

        try:
            # 原生读取 Markdown 文件，使用 UTF-8 编码
            with open(file_path, "r", encoding="utf-8") as f:
                full_text = f.read()

            if not full_text or not full_text.strip():
                raise ValueError(f"Markdown 文件内容为空: {file_path}")
        except UnicodeDecodeError as e:
            raise ValueError(f"Markdown 文件编码错误 ({file_path}): {e}") from e
        except Exception as e:
            raise ValueError(f"Markdown 文件读取失败 ({file_path}): {e}") from e

        # 解析完成后自动调用 split_text 进行智能分块
        metadata = {
            "source": str(file_path),
            "file_name": file_path.name,
            "file_type": "markdown",
        }
        return self.split_text(full_text, metadata)

    def parse_text(self, file_path: str | Path) -> List[DocumentChunk]:
        """
        解析纯文本文件并分块

        读取纯文本内容，自动检测编码，调用 split_text 分块。

        Args:
            file_path: 文本文件绝对路径

        Returns:
            List[DocumentChunk]: 按顺序排列的文档块列表

        Raises:
            FileNotFoundError:  文件不存在
        """
        file_path = Path(file_path)

        # 空值判断: 文件路径不能为空
        if not file_path:
            raise ValueError("文件路径不能为空")

        # 异常处理: 文件不存在
        if not file_path.exists():
            raise FileNotFoundError(f"文本文件不存在: {file_path}")

        try:
            # 尝试 UTF-8 编码读取，失败则回退到其他常见编码
            full_text = None
            for encoding in ("utf-8", "gbk", "gb2312", "latin-1"):
                try:
                    with open(file_path, "r", encoding=encoding) as f:
                        full_text = f.read()
                    break
                except UnicodeDecodeError:
                    continue

            if full_text is None:
                raise ValueError(f"无法识别文本文件编码: {file_path}")

            if not full_text.strip():
                raise ValueError(f"文本文件内容为空: {file_path}")
        except Exception as e:
            raise ValueError(f"文本文件读取失败 ({file_path}): {e}") from e

        # 自动调用 split_text 分块
        metadata = {
            "source": str(file_path),
            "file_name": file_path.name,
            "file_type": "text",
        }
        return self.split_text(full_text, metadata)

    # ------------------------------------------------------------------
    # 文本分块方法
    # ------------------------------------------------------------------

    def split_text(
        self,
        text: str,
        metadata: Optional[dict] = None,
    ) -> List[DocumentChunk]:
        """
        文本智能分块

        基于 LangChain 的 RecursiveCharacterTextSplitter，根据配置的分块策略
        （chunk_size、chunk_overlap、分隔符优先级）将长文本切分为语义连贯的段落块。

        分块策略:
        1. 优先按自然段落分隔符切分（\\n\\n → \\n → 句号等）
        2. 保证每个 chunk 不超过 chunk_size 字符
        3. 相邻 chunk 之间保留 chunk_overlap 字符重叠，避免语义断裂

        Args:
            text:     待分块的原始文本
            metadata: 附加元数据（来源文件、页码、章节等），会自动传递到每个分块

        Returns:
            List[DocumentChunk]: 按原始顺序排列的文档块列表，每个分块自动携带 source 元数据
        """
        # 空值判断: 文本不能为空
        if not text or not text.strip():
            return []

        if metadata is None:
            metadata = {}

        # 基于 LangChain 的 RecursiveCharacterTextSplitter 实现文本智能分块
        from langchain.text_splitter import RecursiveCharacterTextSplitter

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=self.config.chunk_size,
            chunk_overlap=self.config.chunk_overlap,
            separators=self.config.chunk_separators,
            length_function=len,
            is_separator_regex=False,
        )

        # 使用 splitter 将文本切分为 LangChain Document 对象列表
        # create_documents 接受文本列表和元数据列表，自动为每个分块附加元数据
        lc_documents = splitter.create_documents(
            texts=[text],
            metadatas=[metadata],
        )

        # 将 LangChain Document 转换为项目内部的 DocumentChunk 模型
        chunks: List[DocumentChunk] = []
        for idx, lc_doc in enumerate(lc_documents):
            chunk = DocumentChunk(
                content=lc_doc.page_content,
                metadata=lc_doc.metadata,
                chunk_index=idx,
            )
            chunks.append(chunk)

        return chunks

    # ------------------------------------------------------------------
    # 辅助方法
    # ------------------------------------------------------------------

    def detect_file_type(self, file_path: str | Path) -> str:
        """
        检测文件类型

        根据文件扩展名判断文档格式。

        Args:
            file_path: 文件路径

        Returns:
            str: 文件类型标识（"pdf" | "docx" | "md" | "txt" | "unknown"）
        """
        file_path = Path(file_path)

        # 空值判断: 文件路径不能为空
        if not file_path:
            return "unknown"

        suffix = file_path.suffix.lower()
        extension_map = {
            ".pdf": "pdf",
            ".docx": "docx",
            ".doc": "docx",
            ".md": "md",
            ".markdown": "md",
            ".txt": "txt",
        }
        return extension_map.get(suffix, "unknown")

    def auto_parse(self, file_path: str | Path) -> List[DocumentChunk]:
        """
        自动识别文件类型并调用对应解析方法

        适用于多格式文件统一入口场景。

        Args:
            file_path: 文件绝对路径

        Returns:
            List[DocumentChunk]: 解析并分块后的文档块列表

        Raises:
            ValueError: 不支持的文件格式
        """
        file_type = self.detect_file_type(file_path)

        parse_methods = {
            "pdf": self.parse_pdf,
            "docx": self.parse_docx,
            "md": self.parse_markdown,
            "txt": self.parse_text,
        }

        parser = parse_methods.get(file_type)
        if parser is None:
            raise ValueError(
                f"不支持的文件格式: {Path(file_path).suffix}，"
                f"支持的格式: {self.config.supported_formats}"
            )

        return parser(file_path)
