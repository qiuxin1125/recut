# ADR 0001：所有 AI Provider 支持离线降级（Mock 模式）

日期：2026-06-11 ｜ 状态：已采纳

## 背景

PRD 依赖 4 类外部 AI 能力：LLM（脚本生成/角度推荐）、多模态视觉（镜头打标）、TTS（配音）、Embedding（向量检索）。开发与演示环境经常没有 API Key，且 PRD 风险章节要求"本地缓存所有 LLM 结果"以对抗限流。

## 决策

`backend/skills/common/` 中每个 provider 实现统一接口并暴露 `available` 属性，按以下优先级降级：

| 能力 | 首选 | 降级 |
|---|---|---|
| LLM | Claude API（`claude-opus-4-8`，自适应思考） | 豆包方舟 API → 模板规则生成器 |
| 视觉打标 | 豆包视觉理解（帧图 base64） | 规则打标（FFmpeg 转场切分 + 确定性标签），结果标记 `provider:"mock"` |
| TTS | 豆包 TTS | macOS `say` 或逐段导入录音。测试可显式使用静音轨验证合成 |
| Embedding | 豆包 doubao-embedding | 字符 n-gram（1/2-gram）哈希到 512 维 + L2 归一化 |

降级产物在元数据中标记来源，UI 可提示"离线模式"。配置 Key 后无需改代码即切换真实 provider。

## 后果

- ✅ 全链路（打标→脚本→检索→配音→合成）零 Key 可端到端跑通，便于 CI 与演示
- ✅ 哈希 Embedding 对中文短文本的字面匹配召回尚可，语义召回弱 → 配 Key 后自动变好
- ⚠️ mock 打标的描述无真实语义，仅用于验证管线；验收指标（Top5 命中率 ≥70%）必须在真实 provider 下测
