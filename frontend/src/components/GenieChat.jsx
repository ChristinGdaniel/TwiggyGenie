
import React, { useEffect, useRef, useState } from "react";
import { clearChatHistory, streamChat } from "../services/api";

const SUGGESTIONS = [
  {
    title: "Healthy vegetarian",
    prompt: "Find healthy vegetarian food for me.",
    description: "Fresh and nutritious meals",
    image:
      "https://images.unsplash.com/photo-1512621776951-a57141f2eefd?w=600&auto=format&fit=crop",
  },
  {
    title: "Budget friendly",
    prompt: "Find delicious food under Rs. 300.",
    description: "Great food, less spending",
    image:
      "https://images.unsplash.com/photo-1568901346375-23c9450c58cd?w=600&auto=format&fit=crop",
  },
  {
    title: "Something delicious",
    prompt: "Suggest popular dishes available near me.",
    description: "Discover new flavours",
    image:
      "https://images.unsplash.com/photo-1513104890138-7c749659a591?w=600&auto=format&fit=crop",
  },
  {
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
      G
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

function CardImage({ src, alt, type }) {
  const [failed, setFailed] = useState(!src);

  if (failed || !src) {
    return (
      <div
        className="w-full h-32 bg-gradient-to-br from-orange-50 via-amber-50 to-orange-100 flex flex-col items-center justify-center text-orange-600 border-b border-orange-100"
        role="img"
        aria-label={alt || "Food placeholder"}
      >
        <span className="text-3xl leading-none">
          {type === "restaurant" ? "ðŸª" : "ðŸ½ï¸"}
        </span>
        <span className="mt-1.5 text-[10px] font-medium text-orange-700/80 uppercase tracking-wide">
          {type === "restaurant" ? "Restaurant" : "Dish"}
        </span>
      </div>
    );
  }

  return (
    <img
      src={src}
      alt={alt || "Food"}
      loading="lazy"
      onError={() => setFailed(true)}
      className="w-full h-32 object-cover block bg-slate-100"
    />
  );
}

function VisualCards({ cards = [] }) {
  if (!cards.length) return null;

  return (
    <div className="genie-visual-cards grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 mt-3 max-w-2xl">
      {cards.slice(0, 8).map((card, index) => (
        <div
          key={`${card.type}-${card.id || index}`}
          className="genie-visual-card bg-white border border-slate-200 rounded-2xl shadow-sm hover:shadow-md transition-shadow overflow-hidden flex flex-col"
        >
          <CardImage src={card.image} alt={card.name} type={card.type} />

          <div className="p-3 flex-1 flex flex-col justify-between gap-1.5">
            <div>
              <strong className="block text-sm font-semibold text-slate-800 leading-snug">
                {card.name}
              </strong>

              {card.type === "restaurant" && (
                <span
                  className={`inline-flex items-center gap-1 mt-2 px-2 py-1 rounded-full text-[11px] font-semibold border ${
                    card.is_open === true
                      ? "bg-green-50 text-green-700 border-green-200"
                      : card.is_open === false
                        ? "bg-red-50 text-red-700 border-red-200"
                        : "bg-slate-100 text-slate-600 border-slate-200"
                  }`}
                >
                  <span className="h-1.5 w-1.5 rounded-full bg-current" />
                  {card.is_open === true
                    ? "Open"
                    : card.is_open === false
                      ? "Closed"
                      : "Availability unknown"}
                </span>
              )}

              {card.subtitle && (
                <small className="block text-xs text-slate-500 mt-0.5 capitalize">
                  {card.subtitle}
                </small>
              )}
            </div>

            <div className="pt-1 flex items-center justify-between text-xs">
              {card.price != null ? (
                <span className="font-semibold text-slate-900">â‚¹{card.price}</span>
              ) : (
                <span />
              )}

              {card.rating != null && (
                <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-md bg-amber-50 text-amber-700 font-medium border border-amber-200/70">
                  â˜… {card.rating}
                </span>
              )}
            </div>

            <small className="block text-[10px] text-slate-400">
              {card.image_label || "Representative food image"}
            </small>
          </div>
        </div>
      ))}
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
      cards: [],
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
      cards: [],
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
                    cards: doneData.cards || [],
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
        cards: [],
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

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleReset}
            disabled={sending}
            className="genie-clear-button"
          >
            <span>New chat</span>
          </button>
        </div>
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
                  </div>

                  <div className="genie-food-info">
                    <strong>{item.title}</strong>
                    <small>{item.description}</small>
                  </div>
                </button>
              ))}
            </div>

            <div className="genie-trust-note">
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
              {msg.role === "assistant" && <GenieAvatar small />}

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
                            ? " - Blocked"
                            : tc.is_error
                              ? " - Error"
                              : " - Success"}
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

                {/* RESTAURANT AND DISH IMAGE CARDS */}
                {msg.role === "assistant" && (
                  <VisualCards cards={msg.cards || []} />
                )}
              </div>
            </div>
          ))}

          <div ref={messagesEndRef} />
        </div>
      </div>

      {/* MESSAGE COMPOSER */}
      <div className="genie-composer-area">
        <form onSubmit={handleSend} className="genie-composer">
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
            {sending ? "..." : "Send"}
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
