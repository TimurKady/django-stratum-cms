"""Branding values in the existing site metadata and Django storage."""
from copy import deepcopy

from django.core.files.storage import default_storage

WEIGHTS = ("50", "100", "200", "300", "400", "500", "600", "700", "800", "900", "950")
PALETTES = {
    "graphite-blue": dict(zip(WEIGHTS, (
        "#f2f6fa", "#e3ebf3", "#c9d9e8", "#a4bdd4", "#7f9fbf", "#5f819f",
        "#476781", "#395369", "#304658", "#293b4b", "#182530",
    ))),
    "graphite-slate": dict(zip(WEIGHTS, (
        "#f8fafc", "#f1f5f9", "#e2e8f0", "#cbd5e1", "#94a3b8", "#64748b",
        "#475569", "#334155", "#1e293b", "#0f172a", "#020617",
    ))),
}
PALETTE_CHOICES = (("graphite-blue", "Graphite blue"), ("graphite-slate", "Graphite slate"))


def branding(config, section):
    metadata = config.metadata if isinstance(config.metadata, dict) else {}
    values = metadata.get("branding", {})
    values = values.get(section, {}) if isinstance(values, dict) else {}
    return values if isinstance(values, dict) else {}


def image_url(name):
    return default_storage.url(name) if name else ""


def unfold_colors(existing, palette):
    colors = deepcopy(existing)
    colors["primary"] = deepcopy(PALETTES[palette])
    colors["base"] = deepcopy(PALETTES["graphite-slate"])
    return colors
