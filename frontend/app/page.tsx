"use client";

import { type ReactNode, useEffect, useMemo, useState } from 'react';

type Mode = 'auto' | 'chat' | 'sql' | 'rest' | 'ingest';

type Conversation = {
  id: string;
  title?: string | null;
  updated_at?: string | null;
  created_at?: string | null;
};

type ContextSource = {
  source?: string | null;
  doc_id?: string | null;
  chunk_index?: number | null;
  total_chunks?: number | null;
  created_at?: string | null;
  similarity_score?: number | null;
  content?: string | null;
};

type HistoryMessage = {
  id: string;
  role: string;
  content: string;
  context_sources?: ContextSource[];
};

type ApiHealth = {
  status: string;
  llm_provider?: string;
};

type ApiStats = {
  documents_in_store: number;
};

type TimelineItem = {
  id: string;
  role: 'user' | 'assistant' | 'tool' | 'confirm';
  mode: Mode;
  content: string;
  messageId?: string;
  sources?: ContextSource[];
  // Only present on 'confirm' items
  pendingPrompt?: string;
  suggestedRoute?: Mode;
  routeReason?: string;
  augment?: string | null;
  pendingUserTimelineId?: string;
};

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';
const urlPattern = /(https?:\/\/[^\s]+)/i;
const CONFIDENCE_THRESHOLD = 0.80;

async function requestJson(path: string, init?: RequestInit, userId?: string) {
  const response = await fetch(`${apiBase}${path}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(userId ? { 'X-DocuChat-User-Id': userId } : {}),
      ...(init?.headers || {}),
    },
  });

  const text = await response.text();
  let payload: any = null;
  try {
    payload = text ? JSON.parse(text) : null;
  } catch {
    payload = text;
  }

  if (!response.ok) {
    const detail = typeof payload === 'string' ? payload : payload?.detail || JSON.stringify(payload);
    throw new Error(detail || `Request failed with status ${response.status}`);
  }

  return payload;
}

/** Instant slash-command detection — no API call needed. Returns null if no slash command. */
function slashCommandRoute(prompt: string): Mode | null {
  const text = prompt.trim().toLowerCase();
  if (text.startsWith('/chat')) return 'chat';
  if (text.startsWith('/sql')) return 'sql';
  if (text.startsWith('/rest')) return 'rest';
  if (text.startsWith('/ingest')) return 'ingest';
  return null;
}

/** Shown under Route while the user is still typing (before sending). */
function routePreviewHint(prompt: string, selectedMode: Mode): string {
  if (selectedMode !== 'auto') return `Manual mode — will go to ${selectedMode}.`;
  const text = prompt.trim().toLowerCase();
  if (!text) return 'Type a message to see the predicted route.';
  const slash = slashCommandRoute(text);
  if (slash) return `Slash command detected — routing to ${slash}.`;
  return 'Route will be decided by the LLM when you send.';
}

function stripSlashCommand(prompt: string): string {
  return prompt.replace(/^\/(chat|sql|rest|ingest)\s*/i, '').trim();
}

function getUrl(prompt: string): string | null {
  const match = prompt.match(urlPattern);
  return match?.[1] || null;
}

function pretty(value: unknown): string {
  if (typeof value === 'string') return value;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

function naturalLanguageFailure(message: string): string {
  return message || 'I could not complete that request. Please try again.';
}

function truncateText(value: string, maxLength = 1000): string {
  if (value.length <= maxLength) return value;
  return `${value.slice(0, maxLength)}...`;
}

function buildSqlContextSources(response: any): ContextSource[] {
  const sources: ContextSource[] = [];
  if (response?.sql) {
    sources.push({
      source: 'Generated SQL',
      content: response.sql,
    });
  }

  if (Array.isArray(response?.rows) && response.rows.length > 0) {
    const rowPreview = response.rows.slice(0, 10);
    const suffix = response.rows.length > 10 ? `\n... ${response.rows.length - 10} more rows` : '';
    sources.push({
      source: 'SQL rows',
      content: truncateText(`${pretty(rowPreview)}${suffix}`),
    });
  }

  return sources;
}

function buildRestContextSources(response: any): ContextSource[] {
  const sources: ContextSource[] = [];
  if (response?.endpoint) {
    sources.push({
      source: 'REST endpoint',
      content: response.endpoint,
    });
  }

  if (response?.data !== undefined) {
    sources.push({
      source: 'REST payload',
      content: truncateText(pretty(response.data)),
    });
  }

  return sources;
}

function renderInlineMarkdown(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let buffer = '';
  let cursor = 0;
  let keyIndex = 0;

  const flushBuffer = () => {
    if (!buffer) return;
    nodes.push(buffer);
    buffer = '';
  };

  while (cursor < text.length) {
    if (text.startsWith('**', cursor)) {
      const closing = text.indexOf('**', cursor + 2);
      if (closing > cursor + 2) {
        flushBuffer();
        nodes.push(
          <strong key={`${keyPrefix}-strong-${keyIndex++}`}>
            {text.slice(cursor + 2, closing)}
          </strong>,
        );
        cursor = closing + 2;
        continue;
      }
    }

    if (text[cursor] === '`') {
      const closing = text.indexOf('`', cursor + 1);
      if (closing > cursor + 1) {
        flushBuffer();
        nodes.push(
          <code key={`${keyPrefix}-code-${keyIndex++}`}>
            {text.slice(cursor + 1, closing)}
          </code>,
        );
        cursor = closing + 1;
        continue;
      }
    }

    if (text[cursor] === '[') {
      const linkMatch = text.slice(cursor).match(/^\[([^\]]+)\]\(([^)]+)\)/);
      if (linkMatch) {
        flushBuffer();
        nodes.push(
          <a
            key={`${keyPrefix}-link-${keyIndex++}`}
            href={linkMatch[2]}
            target="_blank"
            rel="noreferrer"
          >
            {linkMatch[1]}
          </a>,
        );
        cursor += linkMatch[0].length;
        continue;
      }
    }

    if (text[cursor] === '*' && text[cursor + 1] !== '*') {
      const closing = text.indexOf('*', cursor + 1);
      if (closing > cursor + 1) {
        flushBuffer();
        nodes.push(
          <em key={`${keyPrefix}-em-${keyIndex++}`}>
            {text.slice(cursor + 1, closing)}
          </em>,
        );
        cursor = closing + 1;
        continue;
      }
    }

    buffer += text[cursor];
    cursor += 1;
  }

  flushBuffer();
  return nodes;
}

function renderMarkdownText(content: string, keyPrefix: string) {
  const blocks = content.split(/\n{2,}/);

  return (
    <div className="markdown">
      {blocks.map((block, blockIndex) => (
        <p key={`${keyPrefix}-block-${blockIndex}`}>
          {block.split('\n').flatMap((line, lineIndex) => {
            const nodes = renderInlineMarkdown(line, `${keyPrefix}-block-${blockIndex}-line-${lineIndex}`);
            return lineIndex === 0
              ? nodes
              : [<br key={`${keyPrefix}-block-${blockIndex}-line-${lineIndex}-break`} />, ...nodes];
          })}
        </p>
      ))}
    </div>
  );
}

export default function Page() {
  const [userId, setUserId] = useState('');
  const [mode, setMode] = useState<Mode>('auto');
  const [prompt, setPrompt] = useState('');
  const [loading, setLoading] = useState(false);
  const [timeline, setTimeline] = useState<TimelineItem[]>([]);
  const [health, setHealth] = useState<ApiHealth | null>(null);
  const [stats, setStats] = useState<ApiStats | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [expandedContextByMessage, setExpandedContextByMessage] = useState<Record<string, boolean>>({});

  const activeMode = useMemo<Mode>(() => {
    if (mode !== 'auto') return mode;
    return slashCommandRoute(prompt) ?? 'chat';
  }, [mode, prompt]);
  const routeHint = useMemo(() => routePreviewHint(prompt, mode), [prompt, mode]);
  const scopedRequestJson = (path: string, init?: RequestInit) => requestJson(path, init, userId);

  const reloadConversation = async (id: string) => {
    const payload = await scopedRequestJson(`/api/v1/history/conversations/${id}`);
    setConversationId(id);
    const items: TimelineItem[] = (payload.messages || []).map((message: HistoryMessage) => ({
      id: message.id,
      messageId: message.id,
      role: message.role === 'assistant' ? 'assistant' : 'user',
      mode: 'chat',
      content: message.content,
      sources: message.context_sources || [],
    }));
    setTimeline(items);
  };

  const pushItem = (item: TimelineItem) => {
    setTimeline((prev) => [...prev, item]);
  };

  const toggleContext = (itemId: string) => {
    setExpandedContextByMessage((prev) => ({
      ...prev,
      [itemId]: !prev[itemId],
    }));
  };

  const refreshOverview = async () => {
    try {
      const [healthPayload, statsPayload] = await Promise.all([
        scopedRequestJson('/api/health'),
        scopedRequestJson('/api/stats'),
      ]);
      setHealth(healthPayload);
      setStats(statsPayload);
    } catch {
      setHealth((prev) => prev || { status: 'unavailable', llm_provider: 'unknown' });
    }
  };

  const refreshConversations = async () => {
    try {
      const payload = await scopedRequestJson('/api/v1/history/conversations');
      setConversations(payload.conversations || []);
    } catch {
      setConversations([]);
    }
  };

  const updateConversationTitle = async (id: string) => {
    const current = conversations.find((conversation) => conversation.id === id);
    const nextTitle = window.prompt('Rename thread', current?.title || '');
    if (nextTitle === null) return;
    await scopedRequestJson(`/api/v1/history/conversations/${id}`, {
      method: 'PATCH',
      body: JSON.stringify({ title: nextTitle.trim() || null }),
    });
    await refreshConversations();
    if (conversationId === id) {
      await reloadConversation(id);
    }
  };

  const deleteConversation = async (id: string) => {
    const confirmed = window.confirm('Delete this thread and all of its messages?');
    if (!confirmed) return;
    await scopedRequestJson(`/api/v1/history/conversations/${id}`, {
      method: 'DELETE',
    });
    await refreshConversations();
    if (conversationId === id) {
      setConversationId(null);
      setTimeline([]);
    }
  };

  const updateMessage = async (item: TimelineItem) => {
    if (item.role !== 'user') return;
    const nextContent = window.prompt('Edit message', item.content);
    if (nextContent === null) return;
    if (item.messageId) {
      await scopedRequestJson(`/api/v1/history/messages/${item.messageId}`, {
        method: 'PATCH',
        body: JSON.stringify({ content: nextContent }),
      });
      if (conversationId) {
        await reloadConversation(conversationId);
      }
      return;
    }

    setTimeline((prev) => prev.map((entry) => (entry.id === item.id ? { ...entry, content: nextContent } : entry)));
  };

  const deleteMessage = async (item: TimelineItem, index: number) => {
    if (item.role !== 'user') return;
    const confirmed = window.confirm('Delete this message?');
    if (!confirmed) return;

    const linkedAssistant = timeline[index + 1]?.role === 'assistant' ? timeline[index + 1] : null;

    if (item.messageId) {
      await scopedRequestJson(`/api/v1/history/messages/${item.messageId}`, {
        method: 'DELETE',
      });
      if (linkedAssistant?.messageId) {
        await scopedRequestJson(`/api/v1/history/messages/${linkedAssistant.messageId}`, {
          method: 'DELETE',
        });
      }
      if (conversationId) {
        await reloadConversation(conversationId);
        await refreshConversations();
      }
      return;
    }

    const idsToDelete = new Set([item.id, ...(linkedAssistant ? [linkedAssistant.id] : [])]);
    setTimeline((prev) => prev.filter((entry) => !idsToDelete.has(entry.id)));
  };

  const resendMessage = async (item: TimelineItem) => {
    if (item.role !== 'user') return;
    await sendPrompt(item.content);
  };

  useEffect(() => {
    const storedUserId = window.localStorage.getItem('docuchat-user-id') || crypto.randomUUID();
    window.localStorage.setItem('docuchat-user-id', storedUserId);
    setUserId(storedUserId);
  }, []);

  useEffect(() => {
    if (!userId) return;
    refreshOverview();
    refreshConversations().catch(() => {
      setConversations([]);
    });
  }, [userId]);

  const executeRoute = async (resolvedRoute: Mode, cleanPrompt: string, augment?: string | null, userTimelineId?: string) => {
    setLoading(true);
    try {
      if (resolvedRoute === 'chat' && urlPattern.test(cleanPrompt)) {
        pushItem({
          id: crypto.randomUUID(),
          role: 'assistant',
          mode: 'chat',
          content: `It looks like you included a URL. To ingest it use /ingest or switch to "Ingest URL" mode.\n\nExample: /ingest ${cleanPrompt.match(urlPattern)?.[1] ?? '<url>'}`,
        });
      } else if (resolvedRoute === 'chat') {
        const response = await scopedRequestJson('/api/chat', {
          method: 'POST',
          body: JSON.stringify({
            messages: [{ role: 'user', content: cleanPrompt }],
            conversation_id: conversationId,
            title: cleanPrompt.slice(0, 64),
            save_history: true,
            augment_rest: augment === 'rest',
          }),
        });
        pushItem({
          id: crypto.randomUUID(),
          role: 'assistant',
          mode: 'chat',
          content: response.content || 'No response content.',
          messageId: response.assistant_message_id,
          sources: response.sources || [],
        });
        if (response.user_message_id && userTimelineId) {
          setTimeline((prev) => prev.map((entry) => (
            entry.id === userTimelineId ? { ...entry, messageId: response.user_message_id } : entry
          )));
        }
        if (response.conversation_id) {
          setConversationId(response.conversation_id);
          await refreshConversations();
        }
      } else if (resolvedRoute === 'sql') {
        const response = await scopedRequestJson('/api/v1/sql/chat', {
          method: 'POST',
          body: JSON.stringify({ messages: [{ role: 'user', content: cleanPrompt }] }),
        });
        pushItem({
          id: crypto.randomUUID(),
          role: 'assistant',
          mode: 'sql',
          content: response.error ? naturalLanguageFailure('I could not complete that SQL request. Try rephrasing it.') : (response.response || pretty(response)),
          sources: buildSqlContextSources(response),
        });
      } else if (resolvedRoute === 'rest') {
        const response = await scopedRequestJson('/api/v1/rest/chat', {
          method: 'POST',
          body: JSON.stringify({ messages: [{ role: 'user', content: cleanPrompt }] }),
        });
        pushItem({
          id: crypto.randomUUID(),
          role: 'assistant',
          mode: 'rest',
          content: response.error ? naturalLanguageFailure('I could not complete that REST request. Try a different phrasing.') : (response.response || pretty(response)),
          sources: buildRestContextSources(response),
        });
      } else {
        const url = getUrl(cleanPrompt);
        if (!url) {
          pushItem({
            id: crypto.randomUUID(),
            role: 'assistant',
            mode: 'ingest',
            content: 'I need a URL for ingestion. Example: /ingest https://en.wikipedia.org/wiki/SQLite',
          });
          return;
        }
        const response = await scopedRequestJson('/api/ingest', {
          method: 'POST',
          body: JSON.stringify({ url }),
        });
        pushItem({
          id: crypto.randomUUID(),
          role: 'assistant',
          mode: 'ingest',
          content: `Ingested "${response.source_title || url}" — ${response.chunks_stored} chunks stored.`,
        });
        await refreshOverview();
      }
    } catch (error) {
      pushItem({
        id: crypto.randomUUID(),
        role: 'assistant',
        mode: resolvedRoute,
        content: naturalLanguageFailure('I could not complete that request right now. Please try again.'),
      });
    } finally {
      setLoading(false);
    }
  };

  const sendPrompt = async (rawPrompt: string) => {
    const raw = rawPrompt.trim();
    if (!raw || loading) return;

    const cleanPrompt = stripSlashCommand(raw);

    // Slash commands bypass LLM routing entirely
    const slash = slashCommandRoute(raw);
    if (slash || mode !== 'auto') {
      const resolved = slash ?? mode;
      const userTimelineId = crypto.randomUUID();
      pushItem({ id: userTimelineId, role: 'user', mode: resolved, content: cleanPrompt || raw });
      await executeRoute(resolved, cleanPrompt || raw, null, userTimelineId);
      return;
    }

    // Show the user message immediately, then ask the LLM to classify
    const userTimelineId = crypto.randomUUID();
    pushItem({ id: userTimelineId, role: 'user', mode: 'auto', content: cleanPrompt });
    setLoading(true);

    let route: Mode = 'chat';
    let confidence = 1.0;
    let reason = '';
    let augment: string | null = null;

    try {
      const classification = await scopedRequestJson('/api/v1/route', {
        method: 'POST',
        body: JSON.stringify({ prompt: cleanPrompt }),
      });
      route = classification.route as Mode;
      confidence = classification.confidence as number;
      reason = classification.reason as string;
      augment = classification.augment ?? null;
    } catch {
      route = 'chat';
      confidence = 0.5;
      reason = 'Route classification failed — defaulting to chat.';
    } finally {
      setLoading(false);
    }

    // High confidence — proceed directly
    if (confidence >= CONFIDENCE_THRESHOLD) {
      await executeRoute(route, cleanPrompt, augment, userTimelineId);
      return;
    }

    // Low confidence — ask user to confirm before proceeding
    pushItem({
      id: crypto.randomUUID(),
      role: 'confirm',
      mode: route,
      content: reason,
      pendingPrompt: cleanPrompt,
      suggestedRoute: route,
      routeReason: reason,
      augment: augment ?? undefined,
      pendingUserTimelineId: userTimelineId,
    });
  };

  const run = async () => {
    const raw = prompt;
    setPrompt('');
    await sendPrompt(raw);
  };

  return (
    <main className="workspace">
      <header className="topbar">
        <h1>DocuChat</h1>
        <div className="meta">
          <span className={health?.status === 'healthy' ? 'dot ok' : 'dot'}>{health?.status || '...'}</span>
          <span>{health?.llm_provider || 'provider...'}</span>
          <span>{stats?.documents_in_store ?? '-'} docs</span>
          <span>scope {userId ? userId.slice(0, 8) : '...'}</span>
        </div>
      </header>

      <section className="composer">
        <div className="controls">
          <select value={mode} onChange={(event) => setMode(event.target.value as Mode)}>
            <option value="auto">Auto route</option>
            <option value="chat">Chat</option>
            <option value="sql">SQL</option>
            <option value="rest">REST</option>
            <option value="ingest">Ingest URL</option>
          </select>
          <button type="button" onClick={refreshOverview}>Refresh</button>
          <button
            type="button"
            onClick={() => {
              setConversationId(null);
              setTimeline([]);
            }}
          >
            New thread
          </button>
        </div>

        <textarea
          value={prompt}
          onChange={(event) => setPrompt(event.target.value)}
          placeholder="Type once. I will route automatically. Try: show all users, get pokemon pikachu, or /ingest https://en.wikipedia.org/wiki/SQLite"
          onKeyDown={(event) => {
            if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
              event.preventDefault();
              run();
            }
          }}
        />

        <div className="submit-row">
          <div className="route-meta">
            <small>Route: {activeMode}</small>
            <span className="route-hint">{routeHint}</span>
          </div>
          <button type="button" onClick={run} disabled={loading}>
            {loading ? 'Running...' : 'Send'}
          </button>
        </div>
      </section>

      <section className="stream" aria-live="polite">
        {timeline.length === 0 ? (
          <div className="empty">No messages yet. Start with a question or a command.</div>
        ) : (
          timeline.map((item) => (
            <article key={item.id} className={`bubble ${item.role}`}>
              <div className="bubble-head">
                <strong>{item.role === 'confirm' ? 'routing?' : item.role}</strong>
                <div className="bubble-head-right">
                  <span>{item.mode}</span>
                  {item.role === 'user' ? (
                    <div className="message-actions">
                      <button type="button" onClick={() => updateMessage(item)}>Edit</button>
                      <button type="button" onClick={() => resendMessage(item)} disabled={loading}>Resend</button>
                      <button type="button" onClick={() => deleteMessage(item, timeline.findIndex((entry) => entry.id === item.id))}>Delete</button>
                    </div>
                  ) : null}
                </div>
              </div>
              {item.role === 'confirm' ? (
                <div className="confirm-body">
                  <p>
                    Not sure — I think this should go to <strong>{item.suggestedRoute}</strong>.
                    {item.routeReason ? ` ${item.routeReason}` : ''}
                  </p>
                  <div className="confirm-actions">
                    {(['chat', 'sql', 'rest', 'ingest'] as Mode[]).map((r) => (
                      <button
                        key={r}
                        type="button"
                        className={r === item.suggestedRoute ? 'confirm-btn suggested' : 'confirm-btn'}
                        disabled={loading}
                        onClick={() => {
                          setTimeline((prev) => prev.filter((t) => t.id !== item.id));
                          executeRoute(r, item.pendingPrompt ?? '', item.augment, item.pendingUserTimelineId);
                        }}
                      >
                        {r === item.suggestedRoute ? `→ ${r}` : r}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                <>
                  {renderMarkdownText(item.content, item.id)}
                  {item.role === 'assistant' && item.sources && item.sources.length > 0 ? (
                    <div className="context-panel-shell">
                      <button type="button" className="context-toggle" onClick={() => toggleContext(item.id)}>
                        {expandedContextByMessage[item.id] ? 'Hide context' : 'Show context'}
                        <span>{item.sources.length} chunk{item.sources.length === 1 ? '' : 's'}</span>
                      </button>
                      {expandedContextByMessage[item.id] ? (
                        <section className="context-panel">
                          <div className="context-scroll">
                            {item.sources.map((source, index) => (
                              <article key={`${item.id}-source-${index}`} className="context-card">
                                <div className="context-card-head">
                                  <strong>{source.source || source.doc_id || 'Indexed chunk'}</strong>
                                  <span>
                                    {typeof source.chunk_index === 'number' ? `chunk ${source.chunk_index + 1}` : 'chunk'}
                                    {typeof source.total_chunks === 'number' ? ` / ${source.total_chunks}` : ''}
                                    {typeof source.similarity_score === 'number' ? ` · ${(source.similarity_score * 100).toFixed(1)}% match` : ''}
                                  </span>
                                </div>
                                <p>{source.content || 'No snippet available.'}</p>
                              </article>
                            ))}
                          </div>
                        </section>
                      ) : null}
                    </div>
                  ) : null}
                </>
              )}
            </article>
          ))
        )}
      </section>

      <section className="history">
        <div className="history-head">
          <h2>Threads</h2>
          <button type="button" onClick={refreshConversations}>Reload</button>
        </div>
        <div className="history-list">
          {conversations.length === 0 ? (
            <p>No saved threads.</p>
          ) : (
            conversations.map((conversation) => (
              <div key={conversation.id} className={conversation.id === conversationId ? 'thread active' : 'thread'}>
                <button
                  type="button"
                  className="thread-main"
                  onClick={() => reloadConversation(conversation.id)}
                >
                  <strong>{conversation.title || 'Untitled thread'}</strong>
                  <span>{conversation.updated_at || conversation.created_at || conversation.id}</span>
                </button>
                <div className="thread-actions">
                  <button type="button" onClick={() => updateConversationTitle(conversation.id)}>Edit</button>
                  <button type="button" onClick={() => deleteConversation(conversation.id)}>Delete</button>
                </div>
              </div>
            ))
          )}
        </div>
      </section>
    </main>
  );
}
