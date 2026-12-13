"""Charts for the report, read directly from the SQLite database (data/output.db).

    python scripts/make_figures.py      ->  figures/*.png
"""
import sqlite3
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
from src import config  # noqa: E402

FIGURES_DIR = PROJECT_ROOT / "figures"
FIGURES_DIR.mkdir(exist_ok=True)

BAR = "#2a78d6"            # one series per chart -> one hue
INK = "#0b0b0b"
INK_SECONDARY = "#52514e"
GRID = "#e4e3df"

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": GRID,
    "axes.labelcolor": INK_SECONDARY, "xtick.color": INK_SECONDARY, "ytick.color": INK_SECONDARY,
    "axes.spines.top": False, "axes.spines.right": False, "axes.titlesize": 12,
    "axes.titleweight": "bold", "axes.titlecolor": INK, "axes.titlelocation": "left",
})


def query(sql: str) -> pd.DataFrame:
    with sqlite3.connect(config.DB_PATH) as connection:
        return pd.read_sql_query(sql, connection)


def horizontal_bars(df: pd.DataFrame, label: str, value: str, title: str, xlabel: str,
                    filename: str, fmt=lambda v: f"{v:,.0f}") -> None:
    df = df.sort_values(value)
    fig, ax = plt.subplots(figsize=(7, 0.45 * len(df) + 1.2), dpi=200)
    bars = ax.barh(df[label], df[value], color=BAR, height=0.6)
    ax.bar_label(bars, labels=[fmt(v) for v in df[value]], padding=4, color=INK, fontsize=9)
    ax.set_title(title)
    ax.set_xlabel(xlabel)
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.margins(x=0.12)
    fig.tight_layout()
    fig.savefig(FIGURES_DIR / filename)
    plt.close(fig)


def main() -> None:
    per_genre = query("SELECT primary_genre AS genre, COUNT(*) AS albums, "
                      "AVG(listens) AS avg_listens FROM albums GROUP BY primary_genre")
    horizontal_bars(per_genre, "genre", "albums", "Albums stored per genre",
                    "albums in the SQLite table", "fig1_albums_per_genre.png")

    listens = query("SELECT primary_genre AS genre, listens FROM albums WHERE listens IS NOT NULL")
    median = listens.groupby("genre", as_index=False)["listens"].median()
    horizontal_bars(median, "genre", "listens", "Median listens per album, by genre",
                    "median listens (half of the albums have more, half fewer)",
                    "fig2_median_listens_per_genre.png")

    tiers = query("SELECT popularity_tier AS tier, COUNT(*) AS albums FROM albums GROUP BY popularity_tier")
    order = {"low": 0, "medium": 1, "high": 2, "very_high": 3, "unknown": 4}
    tiers = tiers.sort_values("tier", key=lambda s: s.map(order))
    fig, ax = plt.subplots(figsize=(7, 3.2), dpi=200)
    names = {"low": "low\n< 1k", "medium": "medium\n1k–10k", "high": "high\n10k–100k",
             "very_high": "very high\n≥ 100k", "unknown": "unknown"}
    bars = ax.bar([names[t] for t in tiers["tier"]], tiers["albums"], color=BAR, width=0.6)
    ax.bar_label(bars, padding=3, color=INK, fontsize=9)
    ax.set_title("Albums by popularity tier (listens)")
    ax.set_ylabel("albums")
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.margins(y=0.15)
    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "fig3_popularity_tiers.png")
    plt.close(fig)

    months = query("SELECT substr(release_date, 1, 7) AS month, COUNT(*) AS albums FROM albums "
                   "WHERE release_date IS NOT NULL GROUP BY month ORDER BY month")
    fig, ax = plt.subplots(figsize=(7, 3.2), dpi=200)
    bars = ax.bar(months["month"], months["albums"], color=BAR, width=0.7)
    ax.bar_label(bars, padding=3, color=INK, fontsize=8)
    ax.set_title("Albums by release month")
    ax.set_ylabel("albums")
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.margins(y=0.15)
    ax.tick_params(axis="x", labelrotation=60, labelsize=8)
    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "fig4_release_months.png")
    plt.close(fig)
    print("figures saved to", FIGURES_DIR)


if __name__ == "__main__":
    main()
