"""SQLite storage. Tracks current snapshot and full history.

Why SQLite: zero setup, one file, queryable. The history table lets you
see price drops, track days-on-market, and later calibrate predictions
against actual sale prices.
"""

import json
import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).parent / "data" / "listings.db"


def _conn():
    DB_PATH.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    with _conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS listings (
            mls_id TEXT PRIMARY KEY,
            address TEXT, city TEXT, neighborhood TEXT,
            list_price INTEGER, predicted_sale_price INTEGER,
            beds INTEGER, baths TEXT, sqft INTEGER, year_built INTEGER,
            days_on_market INTEGER, url TEXT,
            score REAL, breakdown_json TEXT,
            raw_json TEXT,
            first_seen TEXT, last_seen TEXT
        );
        CREATE TABLE IF NOT EXISTS history (
            mls_id TEXT, seen_at TEXT,
            list_price INTEGER, predicted_sale_price INTEGER,
            days_on_market INTEGER, score REAL
        );
        CREATE INDEX IF NOT EXISTS idx_history_mls ON history(mls_id);
        """)


def upsert(scored_listings):
    """Insert or update each listing and append to history."""
    now = datetime.utcnow().isoformat(timespec="seconds")
    with _conn() as c:
        for l in scored_listings:
            mls = l.get("mls_id") or l.get("address")
            if not mls:
                continue
            c.execute("""
                INSERT INTO listings
                    (mls_id, address, city, neighborhood, list_price,
                     predicted_sale_price, beds, baths, sqft, year_built,
                     days_on_market, url, score, breakdown_json, raw_json,
                     first_seen, last_seen)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(mls_id) DO UPDATE SET
                    list_price=excluded.list_price,
                    predicted_sale_price=excluded.predicted_sale_price,
                    days_on_market=excluded.days_on_market,
                    score=excluded.score,
                    breakdown_json=excluded.breakdown_json,
                    raw_json=excluded.raw_json,
                    last_seen=excluded.last_seen
            """, (
                mls, l.get("address"), l.get("city"), l.get("neighborhood"),
                l.get("list_price"), l.get("predicted_sale_price"),
                l.get("beds"), l.get("baths"), l.get("sqft"), l.get("year_built"),
                l.get("days_on_market"), l.get("url"),
                l.get("score"), json.dumps(l.get("breakdown", {})),
                json.dumps({k: v for k, v in l.items() if k != "breakdown"}),
                now, now,
            ))
            c.execute("""
                INSERT INTO history (mls_id, seen_at, list_price,
                                     predicted_sale_price, days_on_market, score)
                VALUES (?,?,?,?,?,?)
            """, (mls, now, l.get("list_price"), l.get("predicted_sale_price"),
                  l.get("days_on_market"), l.get("score")))


def load_current():
    """Return all listings seen in the most recent run, ranked."""
    with _conn() as c:
        rows = c.execute("""
            SELECT * FROM listings
            WHERE last_seen = (SELECT MAX(last_seen) FROM listings)
            ORDER BY score DESC
        """).fetchall()
    return [dict(r) for r in rows]
