import { marked } from 'marked'
import DOMPurify from 'dompurify'

marked.setOptions({
  breaks: true,
  gfm: true,
})

/**
 * 流式渲染时的代码块补全。
 *
 * 流式输出中，代码块可能只有开头的 ```，没有闭合的 ```。
 * 直接渲染会导致后续所有内容都被当成代码块。
 * 因此检测到未闭合的代码块时，自动补一个闭合标记。
 */
function patchUnclosedCodeBlock(markdown: string): string {
  const codeBlockCount = (markdown.match(/^```/gm) || []).length
  if (codeBlockCount % 2 !== 0) {
    return markdown + '\n```'
  }
  return markdown
}

/**
 * 将 Markdown 文本渲染为安全的 HTML。
 *
 * 流程：
 * 1. 补全未闭合的代码块（流式场景）
 * 2. marked 解析 Markdown → HTML
 * 3. DOMPurify 清洗 XSS 风险标签/属性
 *
 * @param markdown 原始 Markdown 文本
 * @param streaming 是否处于流式输出中（默认 true，自动补全不完整语法）
 * @returns 清洗后的 HTML 字符串
 */
export function renderMarkdown(markdown: string, streaming = true): string {
  const patched = streaming ? patchUnclosedCodeBlock(markdown) : markdown
  const rawHtml = marked.parse(patched) as string
  return DOMPurify.sanitize(rawHtml)
}
