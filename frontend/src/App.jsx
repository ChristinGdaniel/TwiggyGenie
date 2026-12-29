import React, { useCallback, useEffect, useState } from "react";

import AuthPanel from "./components/AuthPanel";
import CartSidebar from "./components/CartSidebar";
import DashboardSections from "./components/DashboardSections";
import GenieChat from "./components/GenieChat";
import ProfileEditor from "./components/ProfileEditor";

import {
  getCart,
  getProfile,
  listOrders,
} from "./services/api";

export default function App() {
  const [token, setToken] = useState(
    () => sessionStorage.getItem("twiggy_token") || ""
  );

  const [profile, setProfile] = useState(null);
  const [cart, setCart] = useState(null);
  const [orders, setOrders] = useState([]);
  const [activeTab, setActiveTab] = useState("assistant");

  const refreshData = useCallback(async () => {
    if (!token) return;

    try {
      const [p, c, o] = await Promise.all([
        getProfile(token),
        getCart(token),
        listOrders(token),
      ]);

      setProfile(p);
      setCart(c);
      setOrders(o);
    } catch (error) {
      console.error("Dashboard refresh failed:", error);
    }
  }, [token]);

  useEffect(() => {
    refreshData();
  }, [refreshData]);

  const handleAuthenticated = (newToken) => {
    sessionStorage.setItem("twiggy_token", newToken);
    setToken(newToken);
  };

  const handleLogout = () => {
    sessionStorage.removeItem("twiggy_token");
    setToken("");
    setProfile(null);
    setCart(null);
    setOrders([]);
  };

  if (!token) {
    return <AuthPanel onAuthenticated={handleAuthenticated} />;
  }

  const firstName = profile?.full_name?.split(" ")[0] || "Food Lover";
  const initial = profile?.full_name?.charAt(0)?.toUpperCase() || "U";

  return (
    <div className="tg-app">

      {/* LEFT NAVIGATION */}
      <aside className="tg-sidebar">

        <div className="tg-brand">
          <div className="tg-brand-mark">
            T<span>✦</span>
          </div>

          <div>
            <h1>TwiggyGenie</h1>
            <p>FOOD, MADE MAGICAL</p>
          </div>
        </div>

        <div className="tg-nav-group">
          <span className="tg-nav-heading">MENU</span>

          <button
            className={`tg-nav-link ${activeTab === "assistant" ? "selected" : ""}`}
            onClick={() => setActiveTab("assistant")}
          >
            <span>⌂</span>
            Discover
          </button>

          <button
            className={`tg-nav-link ${activeTab === "profile" ? "selected" : ""}`}
            onClick={() => setActiveTab("profile")}
          >
            <span>◎</span>
            My Preferences
          </button>
        </div>

        <div className="tg-sidebar-promo">
          <div className="tg-promo-sparkle">✦</div>
          <p className="tg-promo-label">YOUR FOOD COMPANION</p>
          <h3>Good food starts with a little magic.</h3>
          <p>
            Let Genie find meals that match your taste, budget and dietary
            preferences.
          </p>
          <div className="tg-promo-decoration">🍜</div>
        </div>

        <div className="tg-sidebar-bottom">
          <div className="tg-user-profile">
            <div className="tg-user-avatar">{initial}</div>

            <div className="tg-user-info">
              <strong>{profile?.full_name || "User"}</strong>
              <span>{profile?.city || "Your location"}</span>
            </div>

            <button
              className="tg-logout"
              onClick={handleLogout}
              title="Logout"
            >
              ↗
            </button>
          </div>

          <p className="tg-sidebar-version">TWIGGYGENIE · 2026</p>
        </div>

      </aside>

      {/* MAIN AREA */}
      <main className="tg-main">

        {/* TOP HEADER */}
        <header className="tg-topbar">

          <div className="tg-breadcrumb">
            <span>Workspace</span>
            <span>/</span>
            <strong>
              {activeTab === "assistant" ? "Discover" : "Preferences"}
            </strong>
          </div>

          <div className="tg-topbar-right">
            <div className="tg-location">
              <span>⌖</span>
              <div>
                <small>DELIVERING TO</small>
                <strong>{profile?.city || "Your city"}</strong>
              </div>
            </div>

            <div className="tg-topbar-divider" />

            <div className="tg-online-status">
              <span />
              Genie is online
            </div>

            <div className="tg-topbar-avatar">{initial}</div>
          </div>

        </header>

        {/* CONTENT */}
        <div className="tg-content">

          {/* HERO BANNER */}
          {activeTab === "assistant" && (
            <section className="tg-hero">

              <div className="tg-hero-content">
                <span className="tg-hero-eyebrow">
                  ✦ YOUR PERSONAL FOOD EXPERIENCE
                </span>

                <h2>
                  Hello, {firstName}.<br />
                  What's cooking <span>today?</span>
                </h2>

                <p>
                  Discover delicious food, explore new flavours and let
                  Genie find something wonderful for you.
                </p>

                <button
                  className="tg-hero-button"
                  onClick={() =>
                    document.querySelector(".genie-composer input")?.focus()
                  }
                >
                  Ask Genie <span>→</span>
                </button>
              </div>

              <div className="tg-hero-image" />

              <div className="tg-hero-decoration">✦</div>

            </section>
          )}

          {/* PAGE HEADING */}
          <div className="tg-section-heading">
            <div>
              <span className="tg-section-eyebrow">
                {activeTab === "assistant"
                  ? "YOUR AI FOOD COMPANION"
                  : "PERSONALISE YOUR EXPERIENCE"}
              </span>

              <h2>
                {activeTab === "assistant"
                  ? "Discover with Genie"
                  : "Your preferences"}
              </h2>

              <p>
                {activeTab === "assistant"
                  ? "Tell Genie what you're craving. We'll take it from here."
                  : "Make every food recommendation feel like yours."}
              </p>
            </div>

            {activeTab === "assistant" && (
              <div className="tg-ai-badge">
                <span>✦</span> AI POWERED
              </div>
            )}
          </div>

          {/* MAIN GRID */}
          <div className="tg-workspace">

            <section className="tg-chat-column">
              {activeTab === "assistant" ? (
                <GenieChat
                  token={token}
                  onCartUpdated={refreshData}
                />
              ) : (
                <ProfileEditor
                  token={token}
                  profile={profile}
                  onSaved={(updatedProfile) => {
                    setProfile(updatedProfile);
                    refreshData();
                  }}
                />
              )}
            </section>

            <aside className="tg-cart-column">
              <CartSidebar
                token={token}
                cart={cart}
                orders={orders}
                onRefresh={refreshData}
              />
            </aside>

          </div>

          {activeTab === "assistant" && (
            <DashboardSections
              token={token}
              profile={profile}
              onCartUpdated={refreshData}
            />
          )}

          {/* FOOTER */}
          <footer className="tg-footer">
            <span>© 2026 TwiggyGenie</span>
            <span>Made with ✦ for people who love good food.</span>
          </footer>

        </div>
      </main>

    </div>
  );
}