const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8001";

function getReadableError(value) {
  if (typeof value === "string") return value;

  if (Array.isArray(value)) {
    return value.map((item) => {
      if (typeof item === "string") return item;
      return item?.msg || item?.message || JSON.stringify(item);
    }).join(", ");
  }

  if (value && typeof value === "object") {
    if (value.detail) return getReadableError(value.detail);
    if (value.message) return getReadableError(value.message);
    return JSON.stringify(value);
  }

  return "";
}
async function apiRequest(path, token = null, options = {}) {
  const headers = {
    ...(options.body ? { "Content-Type": "application/json" } : {}),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...options.headers,
  };

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  });

  const text = await response.text();
  let data = {};

  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { detail: text };
  }

  if (!response.ok) {
    throw new Error(
      getReadableError(data.detail) || getReadableError(data.message) || `Request failed: ${response.status}`
    );
  }

  return data;
}

// Authentication
export function registerUser(userData) {
  return apiRequest("/api/auth/register", null, {
    method: "POST",
    body: JSON.stringify(userData),
  });
}

export function loginUser(email, password) {
  return apiRequest("/api/auth/login", null, {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

// Profile
export function getProfile(token) {
  return apiRequest("/api/profile", token);
}

export function updateProfile(token, profileData) {
  return apiRequest("/api/profile", token, {
    method: "PUT",
    body: JSON.stringify(profileData),
  });
}
// Cart
export function getCart(token) {
  return apiRequest("/api/cart", token);
}

export function clearCart(token) {
  return apiRequest("/api/cart", token, {
    method: "DELETE",
  });
}

export function updateCartItem(token, itemId, quantity) {
  return apiRequest(`/api/cart/items/${itemId}`, token, {
    method: "PUT",
    body: JSON.stringify({ quantity }),
  });
}

export function removeCartItem(token, itemId) {
  return apiRequest(`/api/cart/items/${itemId}`, token, {
    method: "DELETE",
  });
}

// Orders
export function previewOrder(token) {
  return apiRequest("/api/orders/preview", token, {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export function confirmOrder(token, confirmationId) {
  return apiRequest("/api/orders/confirm", token, {
    method: "POST",
    body: JSON.stringify({ confirmation_id: confirmationId }),
  });
}

export function listOrders(token) {
  return apiRequest("/api/orders", token);
}

export function cancelOrder(token, orderId) {
  return apiRequest(`/api/orders/${orderId}/cancel`, token, {
    method: "POST",
  });
}

// Chat history
export function clearChatHistory(token) {
  return apiRequest("/api/chat/history", token, {
    method: "DELETE",
  });
}

// Streaming Genie chat
export async function streamChat(token, message, callbacks = {}) {
  const {
    onToolCall = () => {},
    onToken = () => {},
    onDone = () => {},
    onError = () => {},
  } = callbacks;

  try {
    const response = await fetch(`${API_BASE_URL}/api/chat/stream`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
        Accept: "text/event-stream",
      },
      body: JSON.stringify({
        message,
        conversation_id: "default",
      }),
    });

    if (!response.ok) {
      const text = await response.text();
      let detail = text;

      try {
        detail = JSON.parse(text).detail || text;
      } catch {}

      throw new Error(detail || `Chat request failed: ${response.status}`);
    }

    if (!response.body) {
      throw new Error("Streaming is not supported by this browser.");
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    function processEvent(block) {
      let eventType = "message";
      const dataLines = [];

      for (const line of block.split(/\r?\n/)) {
        if (line.startsWith("event:")) {
          eventType = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }

      if (!dataLines.length) return;

      const data = JSON.parse(dataLines.join("\n"));

      switch (eventType) {
        case "tool_call":
          onToolCall(data);
          break;
        case "token":
          onToken(data.text || "");
          break;
        case "done":
          onDone(data);
          break;
        case "error":
          onError(new Error(data.detail || "Genie encountered an error."));
          break;
      }
    }

    while (true) {
      const { value, done } = await reader.read();

      if (done) break;

      buffer += decoder.decode(value, { stream: true });

      const events = buffer.split(/\r?\n\r?\n/);
      buffer = events.pop() || "";

      for (const event of events) {
        if (event.trim()) processEvent(event);
      }
    }

    buffer += decoder.decode();

    if (buffer.trim()) {
      processEvent(buffer);
    }
  } catch (error) {
    onError(error);
  }
}


// Simulated Payment Gateway
export function processMockPayment(token, confirmationId, method, simulateOutcome = "SUCCESS") {
  return apiRequest("/api/payments/mock", token, {
    method: "POST",
    body: JSON.stringify({
      confirmation_id: confirmationId,
      method,
      simulate_outcome: simulateOutcome,
    }),
  });
}

export function getPaymentHistory(token) {
  return apiRequest("/api/payments", token);
}

export function getPayment(token, paymentId) {
  return apiRequest(`/api/payments/${paymentId}`, token);
}


// Weather, Offers & Discovery
export function getWeather(token) {
  return apiRequest("/api/weather", token);
}

export function getOffers(token, city = null) {
  const qs = city ? `?city=${encodeURIComponent(city)}` : "";
  return apiRequest(`/api/offers${qs}`, token);
}

export function getDashboardRecommendations(token) {
  return apiRequest("/api/offers/recommendations", token);
}

export function getRestaurants(token, params = {}) {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== null && v !== undefined && v !== "") qs.set(k, String(v));
  });
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return apiRequest(`/api/restaurants${suffix}`, token);
}

export function getRestaurantMenu(token, restaurantId) {
  return apiRequest(`/api/restaurants/${encodeURIComponent(restaurantId)}/menu`, token);
}

export function addToCart(token, dishId, quantity = 1, offerId = null) {
  const body = { dish_id: dishId, quantity };
  if (offerId !== null && offerId !== undefined) {
    body.offer_id = offerId;
  }
  return apiRequest("/api/cart/items", token, {
    method: "POST",
    body: JSON.stringify(body),
  });
}
