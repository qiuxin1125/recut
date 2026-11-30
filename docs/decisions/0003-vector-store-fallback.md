# ADR 0003：向量库 Chroma 可选，内置 SimpleVectorStore 兜底

日期：2026-06-11 ｜ 状态：已采纳

## 背景

PRD 选型 Chroma 本地模式。chromadb 依赖链较重（onnxruntime 等），在部分环境安装失败会阻塞整个后端。MVP 单剧目镜头量级为几百到几千条向量。

## 决策

`skills/common/vectorstore.py` 提供统一接口 `get_store()`：

- 若 `import chromadb` 成功 → ChromaStore（`data/chroma/` 持久化）
- 否则 → SimpleVectorStore：每个 collection 一个 JSON 文件（`data/vectors/`），纯 Python 余弦相似度暴力检索

接口：`add(ids, embeddings, documents, metadatas)`、`query(embedding, top_k, where)`、`count()`、`reset()`。metadata 过滤（按 show/episode）两种实现行为一致。

## 后果

- ✅ 千级向量暴力检索 <10ms，MVP 完全够用
- ✅ chromadb 写入 requirements-optional.txt，装上即自动启用
- ⚠️ SimpleVectorStore 全量载入内存，万级以上需切 Chroma
