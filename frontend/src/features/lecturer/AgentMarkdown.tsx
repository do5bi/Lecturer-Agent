import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

const plugins = [remarkGfm]

export default function AgentMarkdown({ message }: { message: string }) {
  return <Markdown skipHtml remarkPlugins={plugins} components={{
    a: ({ children }) => <>{children}</>,
    img: ({ alt }) => <>{alt}</>,
    h1: ({ children }) => <h4>{children}</h4>,
    h2: ({ children }) => <h4>{children}</h4>,
    h3: ({ children }) => <h4>{children}</h4>,
    table: ({ children }) => <div className="agent-table" tabIndex={0} role="region" aria-label="Answer table"><table>{children}</table></div>,
  }}>{message}</Markdown>
}
