import React, { useEffect, useState } from "react";
import { updateProfile } from "../services/api";

const DIETS = [
  { value: "veg", label: "Vegetarian" },
  { value: "nonveg", label: "Non-Vegetarian" },
  { value: "jain", label: "Jain" },
  { value: "eggetarian", label: "Eggetarian" },
  { value: "everything", label: "Everything" },
];

export default function ProfileEditor({ token, profile, onSaved }) {
  const [form, setForm] = useState({
    full_name: "",
    city: "",
    diet: "veg",
    allergens: "",
    default_budget: "",
  });

  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!profile) return;

    setForm({
      full_name: profile.full_name || "",
      city: profile.city || "",
      diet: profile.diet || "veg",
      allergens: (profile.allergens || []).join(", "),
      default_budget: profile.default_budget ?? "",
    });
  }, [profile]);

  const handleChange = (event) => {
    const { name, value } = event.target;

    setForm((previous) => ({
      ...previous,
      [name]: value,
    }));

    setMessage("");
    setError("");
  };

  const handleSave = async (event) => {
    event.preventDefault();

    setSaving(true);
    setMessage("");
    setError("");

    try {
      const payload = {
        full_name: form.full_name.trim(),
        city: form.city.trim() || null,
        diet: form.diet,
        allergens: form.allergens
          .split(",")
          .map((item) => item.trim().toLowerCase())
          .filter(Boolean),
        default_budget:
          form.default_budget === ""
            ? null
            : Number(form.default_budget),
      };

      if (
        !payload.full_name ||
        (payload.default_budget !== null &&
          (!Number.isFinite(payload.default_budget) ||
            payload.default_budget <= 0))
      ) {
        throw new Error("Enter a valid name and positive budget.");
      }

      const updatedProfile = await updateProfile(token, payload);

      onSaved(updatedProfile);
      setMessage("Profile updated successfully!");
    } catch (err) {
      setError(err.message || "Unable to update profile.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5">
      <div className="flex items-center justify-between mb-5">
        <div>
          <h2 className="text-lg font-bold text-slate-800">
            User Profile
          </h2>
          <p className="text-sm text-slate-500">
            Manage your food preferences and budget.
          </p>
        </div>

        <span className="text-2xl">👤</span>
      </div>

      <form onSubmit={handleSave}>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">

          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1">
              Full Name
            </label>

            <input
              name="full_name"
              value={form.full_name}
              onChange={handleChange}
              required
              className="w-full border border-slate-300 rounded-lg px-3 py-2 outline-none focus:ring-2 focus:ring-orange-400"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1">
              City
            </label>

            <input
              name="city"
              value={form.city}
              onChange={handleChange}
              placeholder="Enter your city"
              className="w-full border border-slate-300 rounded-lg px-3 py-2 outline-none focus:ring-2 focus:ring-orange-400"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1">
              Food Preference
            </label>

            <select
              name="diet"
              value={form.diet}
              onChange={handleChange}
              className="w-full border border-slate-300 rounded-lg px-3 py-2 bg-white outline-none focus:ring-2 focus:ring-orange-400"
            >
              {DIETS.map((diet) => (
                <option key={diet.value} value={diet.value}>
                  {diet.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1">
              Default Budget (₹)
            </label>

            <input
              type="number"
              name="default_budget"
              value={form.default_budget}
              onChange={handleChange}
              min="0.01"
              step="0.01"
              placeholder="Example: 500"
              className="w-full border border-slate-300 rounded-lg px-3 py-2 outline-none focus:ring-2 focus:ring-orange-400"
            />
          </div>

          <div className="md:col-span-2">
            <label className="block text-sm font-medium text-slate-700 mb-1">
              Excluded Allergens
            </label>

            <input
              name="allergens"
              value={form.allergens}
              onChange={handleChange}
              placeholder="Example: peanuts, dairy, gluten"
              className="w-full border border-slate-300 rounded-lg px-3 py-2 outline-none focus:ring-2 focus:ring-orange-400"
            />

            <p className="text-xs text-slate-400 mt-1">
              Separate multiple allergens with commas.
            </p>
          </div>

        </div>

        {message && (
          <p className="text-sm text-green-600 mt-4">
            {message}
          </p>
        )}

        {error && (
          <p className="text-sm text-red-600 mt-4">
            {error}
          </p>
        )}

        <div className="mt-5 flex justify-end">
          <button
            type="submit"
            disabled={saving}
            className="bg-orange-600 hover:bg-orange-700 disabled:opacity-50 text-white font-medium px-6 py-2.5 rounded-lg transition"
          >
            {saving ? "Saving..." : "Save Profile"}
          </button>
        </div>
      </form>
    </section>
  );
}