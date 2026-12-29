import React, { useCallback, useEffect, useState } from "react";
import {
  addToCart,
  getDashboardRecommendations,
  getOffers,
  getRestaurantMenu,
  getRestaurants,
  getWeather,
} from "../services/api";

function SafeFoodImage({ src, alt, fallbackIcon = "🍽️", className = "w-full h-36 object-cover" }) {
  const [failed, setFailed] = useState(!src);

  useEffect(() => {
    setFailed(!src);
  }, [src]);

  if (failed || !src) {
    return (
      <div
        className="w-full h-36 bg-gradient-to-br from-orange-50 via-amber-50 to-orange-100 flex flex-col items-center justify-center text-orange-600 border-b border-orange-100"
        role="img"
        aria-label={alt || "Food placeholder"}
      >
        <span className="text-3xl leading-none">{fallbackIcon}</span>
        <span className="mt-1 text-[10px] font-medium uppercase tracking-wide text-orange-700/80">
          TwiggyGenie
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
      className={`${className} bg-slate-100 block`}
    />
  );
}

function formatExpiry(isoStr) {
  if (!isoStr) return "";
  const d = new Date(isoStr);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export default function DashboardSections({ token, profile, onCartUpdated }) {
  const [weather, setWeather] = useState(null);
  const [offers, setOffers] = useState([]);
  const [recommended, setRecommended] = useState([]);
  const [popular, setPopular] = useState([]);
  const [restaurants, setRestaurants] = useState([]);
  const [busyId, setBusyId] = useState(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [selectedOffer, setSelectedOffer] = useState(null);
  const [menuModal, setMenuModal] = useState(null);

  const loadDashboard = useCallback(async () => {
    if (!token) return;
    const city = profile?.city || "";
    try {
      const [w, o, rec, rest] = await Promise.all([
        getWeather(token).catch(() => null),
        getOffers(token, city).catch(() => []),
        getDashboardRecommendations(token).catch(() => null),
        getRestaurants(token, city ? { city } : {}).catch(() => []),
      ]);
      if (w) setWeather(w);
      else if (rec?.weather) setWeather(rec.weather);
      setOffers(Array.isArray(o) ? o : []);
      setRecommended(rec?.recommended_for_you || []);
      setPopular(rec?.popular_food || []);
      setRestaurants(Array.isArray(rest) ? rest : []);
    } catch {
      // Keep dashboard resilient if any non-critical feed fails
    }
  }, [token, profile?.city]);

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  const handleAddDish = async (dishId, qty = 1, offerId = null, key = dishId) => {
    setError("");
    setNotice("");
    setBusyId(key);
    try {
      await addToCart(token, dishId, qty, offerId);
      setNotice("Added to your cart!");
      onCartUpdated?.();
    } catch (err) {
      setError(err.message || "Could not add item to cart.");
    } finally {
      setBusyId(null);
    }
  };

  const handleOpenMenu = async (restaurant) => {
    setError("");
    setMenuModal({ restaurant, dishes: [], loading: true });
    try {
      const dishes = await getRestaurantMenu(token, restaurant.id);
      setMenuModal({ restaurant, dishes: Array.isArray(dishes) ? dishes : [], loading: false });
    } catch (err) {
      setMenuModal(null);
      setError(err.message || "Failed to load restaurant menu.");
    }
  };

  return (
    <div className="space-y-6 mt-6">
      {notice && (
        <div className="rounded-xl bg-emerald-50 border border-emerald-200 px-4 py-2.5 text-xs font-medium text-emerald-800">
          {notice}
        </div>
      )}
      {error && (
        <div className="rounded-xl bg-red-50 border border-red-200 px-4 py-2.5 text-xs font-medium text-red-700">
          {error}
        </div>
      )}

      {/* 1. WEATHER TODAY */}
      {weather && (
        <section className="rounded-2xl border border-amber-200/80 bg-gradient-to-r from-amber-50 via-orange-50/70 to-white p-4 sm:p-5 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3.5">
              <div className="w-12 h-12 rounded-2xl bg-white border border-amber-200 shadow-sm flex items-center justify-center text-2xl">
                {weather.icon || "🌤️"}
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-orange-600">
                    Weather Today
                  </span>
                  <span className="text-xs text-slate-500">· {weather.city}</span>
                </div>
                <h3 className="text-base sm:text-lg font-bold text-slate-900">
                  {weather.available && weather.temperature_c != null
                    ? `${weather.temperature_c}°C · ${weather.condition}`
                    : weather.condition}
                </h3>
                <p className="text-xs text-slate-600">{weather.description}</p>
              </div>
            </div>

            {weather.suggested_foods?.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {weather.suggested_foods.map((item) => (
                  <span
                    key={item}
                    className="px-2.5 py-1 rounded-full bg-white border border-orange-200 text-xs font-medium text-orange-800 shadow-sm"
                  >
                    {item}
                  </span>
                ))}
              </div>
            )}
          </div>
        </section>
      )}

      {/* 2. SPECIAL OFFERS */}
      {offers.length > 0 && (
        <section>
          <div className="flex items-center justify-between mb-3">
            <div>
              <span className="text-[11px] font-semibold uppercase tracking-wider text-orange-600">
                Limited Deals
              </span>
              <h3 className="text-lg font-bold text-slate-900">Special Offers</h3>
            </div>
            <span className="text-xs text-slate-500">{offers.length} active deals</span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {offers.slice(0, 6).map((offer) => {
              const addQty = offer.offer_type === "BOGO" ? 2 : 1;
              return (
                <div
                  key={offer.id}
                  className="bg-white rounded-2xl border border-slate-200 shadow-sm hover:shadow-md transition-shadow overflow-hidden flex flex-col"
                >
                  <div className="relative">
                    <SafeFoodImage src={offer.image_url} alt={offer.dish_name} />
                    <span className="absolute top-2.5 left-2.5 px-2.5 py-1 rounded-full bg-orange-600 text-white text-[11px] font-bold shadow">
                      {offer.offer_type === "BOGO"
                        ? "Buy 1 Get 1"
                        : `${Math.round(offer.discount_percent)}% OFF`}
                    </span>
                    <span className="absolute bottom-2 right-2 px-2 py-0.5 rounded-md bg-white/95 text-[10px] font-medium text-slate-700 border border-slate-200">
                      Valid till {formatExpiry(offer.expires_at)}
                    </span>
                  </div>

                  <div className="p-3.5 flex-1 flex flex-col justify-between gap-2.5">
                    <div>
                      <p className="text-[11px] font-medium text-orange-600 truncate">
                        {offer.restaurant_name}
                      </p>
                      <h4 className="font-semibold text-sm text-slate-900 truncate">
                        {offer.dish_name}
                      </h4>
                      <p className="text-xs text-slate-500 mt-0.5 line-clamp-2">
                        {offer.description}
                      </p>
                    </div>

                    <div className="flex items-center justify-between pt-1">
                      <div className="flex items-baseline gap-1.5">
                        <span className="text-base font-bold text-slate-900">
                          ₹{offer.discounted_price.toFixed(0)}
                        </span>
                        <span className="text-xs text-slate-400 line-through">
                          ₹{offer.original_price.toFixed(0)}
                        </span>
                      </div>
                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          onClick={() => setSelectedOffer(offer)}
                          className="px-2.5 py-1.5 rounded-lg border border-slate-200 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                          View
                        </button>
                        <button
                          type="button"
                          disabled={busyId === `offer-${offer.id}`}
                          onClick={() =>
                            handleAddDish(offer.dish_id, addQty, offer.id, `offer-${offer.id}`)
                          }
                          className="px-3 py-1.5 rounded-lg bg-orange-600 hover:bg-orange-700 text-white text-xs font-medium disabled:opacity-50"
                        >
                          {busyId === `offer-${offer.id}` ? "Adding..." : "Add"}
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* 3. RECOMMENDED FOR YOU */}
      {recommended.length > 0 && (
        <section>
          <div className="mb-3">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-orange-600">
              Tailored to your diet, budget &amp; weather
            </span>
            <h3 className="text-lg font-bold text-slate-900">Recommended For You</h3>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {recommended.map((dish) => (
              <div
                key={dish.id}
                className="bg-white rounded-2xl border border-slate-200 shadow-sm hover:shadow-md transition-shadow overflow-hidden flex flex-col"
              >
                <SafeFoodImage src={dish.image_url} alt={dish.name} />
                <div className="p-3.5 flex-1 flex flex-col justify-between gap-2">
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[10px] font-semibold uppercase px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200">
                        {dish.veg_type}
                      </span>
                      <span className="text-xs font-medium text-amber-700">★ {dish.rating}</span>
                    </div>
                    <h4 className="font-semibold text-sm text-slate-900 mt-1.5 truncate">
                      {dish.name}
                    </h4>
                  </div>

                  <div className="flex items-center justify-between pt-1">
                    <span className="font-bold text-slate-900 text-sm">₹{dish.price}</span>
                    <button
                      type="button"
                      disabled={busyId === `rec-${dish.id}`}
                      onClick={() => handleAddDish(dish.id, 1, null, `rec-${dish.id}`)}
                      className="px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-medium disabled:opacity-50"
                    >
                      {busyId === `rec-${dish.id}` ? "Adding..." : "Add to Cart"}
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* 4. POPULAR FOOD */}
      {popular.length > 0 && (
        <section>
          <div className="mb-3">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-orange-600">
              Top Rated Nearby
            </span>
            <h3 className="text-lg font-bold text-slate-900">Popular Food</h3>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
            {popular.slice(0, 4).map((dish) => (
              <div
                key={dish.id}
                className="bg-white rounded-2xl border border-slate-200 shadow-sm hover:shadow-md transition-shadow overflow-hidden flex flex-col"
              >
                <SafeFoodImage src={dish.image_url} alt={dish.name} className="w-full h-28 object-cover" />
                <div className="p-3 flex-1 flex flex-col justify-between gap-2">
                  <div>
                    <h4 className="font-semibold text-xs sm:text-sm text-slate-900 truncate">
                      {dish.name}
                    </h4>
                    <p className="text-[11px] text-slate-500 mt-0.5">
                      ★ {dish.rating} · {dish.prep_minutes} mins prep
                    </p>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-slate-900 text-sm">₹{dish.price}</span>
                    <button
                      type="button"
                      disabled={busyId === `pop-${dish.id}`}
                      onClick={() => handleAddDish(dish.id, 1, null, `pop-${dish.id}`)}
                      className="px-2.5 py-1 rounded-lg bg-orange-600 hover:bg-orange-700 text-white text-xs font-medium disabled:opacity-50"
                    >
                      + Add
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* 5. EXPLORE RESTAURANTS */}
      {restaurants.length > 0 && (
        <section>
          <div className="mb-3">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-orange-600">
              Local Kitchens
            </span>
            <h3 className="text-lg font-bold text-slate-900">Explore Restaurants</h3>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {restaurants.slice(0, 6).map((rest) => (
              <div
                key={rest.id}
                className="bg-white rounded-2xl border border-slate-200 shadow-sm hover:shadow-md transition-shadow overflow-hidden flex flex-col"
              >
                <div className="relative">
                  <SafeFoodImage
                    src={rest.image_url}
                    alt={rest.name}
                    fallbackIcon="🏪"
                    className="w-full h-32 object-cover"
                  />
                  <span
                    className={`absolute top-2.5 right-2.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold border ${
                      rest.is_open
                        ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                        : "bg-red-50 text-red-700 border-red-200"
                    }`}
                  >
                    {rest.is_open ? "Open" : "Closed"}
                  </span>
                </div>
                <div className="p-3.5 flex-1 flex flex-col justify-between gap-2">
                  <div>
                    <h4 className="font-semibold text-sm text-slate-900 truncate">{rest.name}</h4>
                    <p className="text-xs text-slate-500">
                      {rest.cuisine} · {rest.city}
                    </p>
                  </div>
                  <div className="flex items-center justify-between text-xs pt-1">
                    <span className="text-amber-700 font-medium">
                      ★ {rest.rating} · {rest.estimated_eta_minutes} mins
                    </span>
                    <button
                      type="button"
                      onClick={() => handleOpenMenu(rest)}
                      className="px-3 py-1.5 rounded-lg border border-slate-200 text-slate-700 font-medium hover:bg-slate-50"
                    >
                      View Menu
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* OFFER DETAIL MODAL */}
      {selectedOffer && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-md w-full overflow-hidden shadow-xl border border-slate-200">
            <SafeFoodImage src={selectedOffer.image_url} alt={selectedOffer.dish_name} className="w-full h-44 object-cover" />
            <div className="p-5 space-y-3">
              <div className="flex items-center justify-between">
                <span className="px-2.5 py-0.5 rounded-full bg-orange-100 text-orange-800 text-xs font-semibold">
                  {selectedOffer.title}
                </span>
                <button
                  type="button"
                  onClick={() => setSelectedOffer(null)}
                  className="text-slate-400 hover:text-slate-700 text-sm"
                >
                  ✕
                </button>
              </div>
              <h4 className="text-lg font-bold text-slate-900">{selectedOffer.dish_name}</h4>
              <p className="text-xs text-slate-500">
                From <strong>{selectedOffer.restaurant_name}</strong> · Valid till{" "}
                {formatExpiry(selectedOffer.expires_at)}
              </p>
              <p className="text-sm text-slate-600">{selectedOffer.description}</p>
              <div className="flex items-center justify-between pt-2">
                <div>
                  <span className="text-xl font-bold text-slate-900">
                    ₹{selectedOffer.discounted_price.toFixed(0)}
                  </span>
                  <span className="ml-2 text-sm text-slate-400 line-through">
                    ₹{selectedOffer.original_price.toFixed(0)}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={async () => {
                    const qty = selectedOffer.offer_type === "BOGO" ? 2 : 1;
                    await handleAddDish(
                      selectedOffer.dish_id,
                      qty,
                      selectedOffer.id,
                      `modal-${selectedOffer.id}`
                    );
                    setSelectedOffer(null);
                  }}
                  className="px-4 py-2 rounded-xl bg-orange-600 hover:bg-orange-700 text-white text-sm font-medium"
                >
                  Add Discounted Item
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* RESTAURANT MENU MODAL */}
      {menuModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-2xl w-full max-h-[85vh] flex flex-col overflow-hidden shadow-xl border border-slate-200">
            <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
              <div>
                <h4 className="font-bold text-slate-900">{menuModal.restaurant.name}</h4>
                <p className="text-xs text-slate-500">
                  {menuModal.restaurant.cuisine} ·{" "}
                  {menuModal.restaurant.is_open ? "Open now" : "Currently Closed"}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setMenuModal(null)}
                className="text-slate-400 hover:text-slate-700 text-sm"
              >
                ✕
              </button>
            </div>
            <div className="p-4 overflow-y-auto grid grid-cols-1 sm:grid-cols-2 gap-3">
              {menuModal.loading ? (
                <p className="text-sm text-slate-500 col-span-2 py-8 text-center">
                  Loading menu...
                </p>
              ) : (
                menuModal.dishes.slice(0, 12).map((dish) => (
                  <div
                    key={dish.id}
                    className="rounded-xl border border-slate-200 overflow-hidden flex flex-col"
                  >
                    <SafeFoodImage
                      src={dish.image_url}
                      alt={dish.name}
                      className="w-full h-28 object-cover"
                    />
                    <div className="p-3 flex-1 flex flex-col justify-between gap-2">
                      <div>
                        <p className="font-semibold text-sm text-slate-900 truncate">{dish.name}</p>
                        <p className="text-xs text-slate-500">
                          {dish.veg_type} · ★ {dish.rating}
                        </p>
                      </div>
                      <div className="flex items-center justify-between">
                        <span className="font-bold text-sm text-slate-900">₹{dish.price}</span>
                        <button
                          type="button"
                          disabled={!menuModal.restaurant.is_open || busyId === `m-${dish.id}`}
                          onClick={() => handleAddDish(dish.id, 1, null, `m-${dish.id}`)}
                          className="px-3 py-1 rounded-lg bg-orange-600 hover:bg-orange-700 text-white text-xs font-medium disabled:opacity-40"
                        >
                          {menuModal.restaurant.is_open ? "Add" : "Closed"}
                        </button>
                      </div>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
