import React, { useRef, useState, useEffect } from "react";
import { clearChatHistory, streamChat } from "../services/api";

const SUGGESTIONS = [
  {
    icon: "🥗",
    title: "Healthy vegetarian",
    prompt: "Find healthy vegetarian food for me.",
    description: "Fresh and nutritious meals",
    image:
      "https://images.unsplash.com/photo-1512621776951-a57141f2eefd?w=600&auto=format&fit=crop",
  },
  {
    icon: "🍔",
    title: "Budget friendly",
    prompt: "Find delicious food under ₹300.",
    description: "Great food, less spending",
    image:
      "https://images.unsplash.com/photo-1568901346375-23c9450c58cd?w=600&auto=format&fit=crop",
  },
  {
    icon: "🍕",
    title: "Something delicious",
    prompt: "Suggest popular dishes available near me.",
    description: "Discover new flavours",
    image:
      "https://images.unsplash.com/photo-1513104890138-7c749659a591?w=600&auto=format&fit=crop",
  },
  {
    icon: "🍝",
    title: "Explore restaurants",
    prompt: "Find popular restaurants in my city.",
    description: "Explore local favourites",
    image:
      "https://images.unsplash.com/photo-1473093295043-cdd812d0e601?w=600&auto=format&fit=crop",
  },
];

function GenieAvatar({ small = false }) {
  return (
    <div className={`genie-avatar ${small ? "genie-avatar-small" : ""}`}>
      ✦
      <span className="genie-avatar-sparkle">✧</span>
    </div>
  );
}

function TypingIndicator() {
  return (
    <div className="typing-indicator">
      <span />
      <span />
      <span />
    </div>
  );
}

export default function GenieChat({ token, onCartUpdated }) {
  const [messages, setMessages] = useState([
    {
      id: "welcome",
      role: "assistant",
      text: "Hi! I'm Genie. Tell me what you're craving, your budget, or spice preference, and I'll find safe options for your dietary profile.",
      toolCalls: [],
    },
  ]);

  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);

  const messagesEndRef = useRef(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({
      behavior: "smooth",
      block: "end",
    });
  }, [messages]);

  const sendMessage = async (messageText) => {
    const trimmed = messageText.trim();

    if (!trimmed || sending) return;

    const userMsg = {
      id: `u-${Date.now()}`,
      role: "user",
      text: trimmed,
    };

    const assistantId = `a-${Date.now()}`;

    const placeholder = {
      id: assistantId,
      role: "assistant",
      text: "",
      toolCalls: [],
      streaming: true,
    };

    setMessages((prev) => [...prev, userMsg, placeholder]);
    setInput("");
    setSending(true);

    try {
      await streamChat(token, trimmed, {
        onToolCall: (tool) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId
                ? {
                    ...m,
                    toolCalls: [...(m.toolCalls || []), tool],
                  }
                : m
            )
          );
        },

        onToken: (chunk) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId
                ? { ...m, text: m.text + chunk }
                : m
            )
          );
        },

        onDone: (doneData) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId
                ? {
                    ...m,
                    text: doneData.reply || m.text,
                    toolCalls: doneData.tool_calls || m.toolCalls,
                    confirmationId: doneData.confirmation_id || null,
                    streaming: false,
                  }
                : m
            )
          );

          onCartUpdated?.();
        },

        onError: (errMsg) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId
                ? {
                    ...m,
                    text: `Error: ${errMsg}`,
                    streaming: false,
                    isError: true,
                  }
                : m
            )
          );
        },
      });
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId
            ? {
                ...m,
                text: `Error: ${err.message}`,
                streaming: false,
                isError: true,
              }
            : m
        )
      );
    } finally {
      setSending(false);
    }
  };

  const handleSend = (e) => {
    e.preventDefault();
    sendMessage(input);
  };

  const handleReset = async () => {
    if (sending) return;

    try {
      await clearChatHistory(token);
    } catch (error) {
      console.error("Unable to clear chat history:", error);
    }

    setMessages([
      {
        id: "welcome-reset",
        role: "assistant",
        text: "Conversation cleared. What would you like to order?",
        toolCalls: [],
      },
    ]);

    setInput("");
  };

  const isWelcome = messages.length === 1;

  return (
    <section className="genie-chat">

      {/* HEADER */}
      <div className="genie-chat-header">
        <div className="genie-header-left">
          <GenieAvatar />

          <div>
            <h2>Genie AI Assistant</h2>

            <div className="genie-online-label">
              <span className="genie-online-dot" />
              AI powered food assistant
            </div>
          </div>
        </div>

        <button
          type="button"
          onClick={handleReset}
          disabled={sending}
          className="genie-clear-button"
        >
          ↻ <span>New chat</span>
        </button>
      </div>

      {/* CHAT BODY */}
      <div className="genie-chat-body">

        {/* WELCOME SCREEN */}
        {isWelcome && (
          <div className="genie-welcome">

            <div className="genie-welcome-icon">
              <GenieAvatar />
            </div>

            <span className="genie-eyebrow">
              YOUR PERSONAL FOOD COMPANION
            </span>

            <h1>
              What are you
              <br />
              <span>craving today?</span>
            </h1>

            <p>
              Tell me what you love, and I'll help you discover
              delicious food that fits your preferences and budget.
            </p>

            {/* FOOD DISCOVERY CARDS */}
            <div className="genie-suggestions">
              {SUGGESTIONS.map((item) => (
                <button
                  type="button"
                  key={item.title}
                  disabled={sending}
                  onClick={() => sendMessage(item.prompt)}
                  className="genie-food-card"
                >
                  <div className="genie-food-image">
                    <img
                      src={item.image}
                      alt={item.title}
                      loading="lazy"
                    />

                    <span className="genie-food-icon">
                      {item.icon}
                    </span>

                    <span className="genie-food-arrow">
                      ↗
                    </span>
                  </div>

                  <div className="genie-food-info">
                    <strong>{item.title}</strong>
                    <small>{item.description}</small>
                  </div>
                </button>
              ))}
            </div>

            <div className="genie-trust-note">
              <span>✓</span>
              Personalized recommendations with dietary guardrails
            </div>

          </div>
        )}

        {/* CHAT MESSAGES */}
        <div className="genie-messages">

          {messages.map((msg) => (
            <div
              key={msg.id}
              className={`genie-message-row ${
                msg.role === "user" ? "user-message-row" : ""
              }`}
            >

              {msg.role === "assistant" && (
                <GenieAvatar small />
              )}

              <div className="genie-message-content">

                {/* MCP TOOL ACTIVITY */}
                {msg.role === "assistant" &&
                  msg.toolCalls?.length > 0 && (
                    <div className="genie-tool-list">
                      {msg.toolCalls.map((tc, idx) => (
                        <span
                          key={`${msg.id}-tool-${idx}`}
                          className={`genie-tool-badge ${
                            tc.blocked_by_guardrail || tc.is_error
                              ? "tool-error"
                              : "tool-success"
                          }`}
                        >
                          <span className="tool-status-dot" />

                          MCP: {tc.tool_name}

                          {tc.blocked_by_guardrail
                            ? " · Blocked"
                            : tc.is_error
                              ? " · Error"
                              : " · Success"}
                        </span>
                      ))}
                    </div>
                  )}

                {/* MESSAGE BUBBLE */}
                <div
                  className={`genie-message-bubble ${
                    msg.role === "user"
                      ? "user-bubble"
                      : msg.isError
                        ? "error-bubble"
                        : "assistant-bubble"
                  }`}
                >
                  {msg.text && <p>{msg.text}</p>}

                  {msg.streaming && !msg.text && (
                    <div className="genie-thinking">
                      <TypingIndicator />
                      <span>Genie is thinking...</span>
                    </div>
                  )}

                  {msg.streaming && msg.text && (
                    <span className="genie-streaming-dot" />
                  )}
                </div>

              </div>
            </div>
          ))}

          <div ref={messagesEndRef} />

        </div>
      </div>

      {/* MESSAGE COMPOSER */}
      <div className="genie-composer-area">

        <form
          onSubmit={handleSend}
          className="genie-composer"
        >
          <span className="composer-sparkle">✦</span>

          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask Genie anything about food..."
            disabled={sending}
          />

          <button
            type="submit"
            disabled={sending || !input.trim()}
            className="genie-send-button"
            aria-label="Send message"
          >
            {sending ? "..." : "↑"}
          </button>
        </form>

        <p className="genie-disclaimer">
          Genie uses AI to personalize your food experience.
          Always verify allergen information with the restaurant.
        </p>

      </div>

    </section>
  );
}