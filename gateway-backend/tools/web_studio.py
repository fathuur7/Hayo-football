"""Standalone Offline Server & Gateway for eFootball / efootxi.

Runs a local HTTP gateway server that handles:
1. Encrypted game traffic from eFootball Mobile (AES-256 + msgpack).
2. Live-data asset streaming (/livedata/...) for CPK and IoStore pak files.
3. Web Management Dashboard at http://localhost:8080 with:
   - Player Playstyle & Max Level Editor
   - 1-Click Batch Max Level for all players
   - English Skills catalog (67 translated skills)
   - Division switcher & resource management
"""
from __future__ import annotations

import argparse
import http.server
import json
import os
import socketserver
import sys
import threading
import time
import urllib.parse
from pathlib import Path

# Web Studio & Gateway Module (Supports both standalone PC and in-APK embedded mode)
TOOLS_DIR = Path(__file__).resolve().parent
LIVEDATA_DIR = TOOLS_DIR.parents[1] / "livedata"
DB_PATH = TOOLS_DIR.parents[1] / "outputs" / "efootball" / "local-club.sqlite3"

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import club_store as store
import gate_logic
import pes_msg
import player_skills
import efootxi_panel
import ai_division

_STUDIO_CONN = None
_STUDIO_LOGIC = None

def get_conn():
    global _STUDIO_CONN
    if _STUDIO_CONN is None:
        try:
            _STUDIO_CONN = store.connect(DB_PATH if DB_PATH.exists() else store.DB)
        except Exception:
            _STUDIO_CONN = store.connect()
    return _STUDIO_CONN

def set_conn(conn):
    global _STUDIO_CONN, _STUDIO_LOGIC
    if conn is not None:
        try:
            row = get_conn().execute("pragma database_list").fetchall()
            main_db = next((r[2] for r in row if r[1] == 'main'), '')
            if main_db:
                _STUDIO_CONN = store.connect(Path(main_db))
                return
        except Exception:
            pass
        _STUDIO_CONN = conn

HTML_DASHBOARD = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>efootxi Mobile & Gateway Studio</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700;800&display=swap" rel="stylesheet">
  <style>
    :root {
      --bg: #0b0f19;
      --card-bg: rgba(22, 30, 49, 0.85);
      --card-border: rgba(255, 255, 255, 0.08);
      --primary: #00e5ff;
      --primary-hover: #33ebff;
      --accent: #10b981;
      --accent-purple: #8b5cf6;
      --accent-gold: #f59e0b;
      --accent-red: #ef4444;
      --text: #f3f4f6;
      --text-muted: #9ca3af;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: 'Outfit', sans-serif;
      background: radial-gradient(circle at 50% 0%, #151f38 0%, var(--bg) 70%);
      color: var(--text);
      min-height: 100vh;
      padding-bottom: 60px;
    }
    header {
      background: rgba(11, 15, 25, 0.88);
      backdrop-filter: blur(14px);
      border-bottom: 1px solid var(--card-border);
      position: sticky;
      top: 0;
      z-index: 100;
      padding: 16px 32px;
      display: flex;
      justify-content: space-between;
      align-items: center;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 12px;
    }
    .brand-logo {
      width: 40px;
      height: 40px;
      border-radius: 10px;
      background: linear-gradient(135deg, var(--primary), var(--accent-purple));
      display: flex;
      align-items: center;
      justify-content: center;
      font-weight: 800;
      font-size: 22px;
      color: #000;
      box-shadow: 0 0 15px rgba(0, 229, 255, 0.3);
    }
    .brand-title { font-size: 20px; font-weight: 700; letter-spacing: -0.5px; }
    .status-badge {
      display: flex;
      align-items: center;
      gap: 8px;
      background: rgba(16, 185, 129, 0.15);
      border: 1px solid rgba(16, 185, 129, 0.3);
      padding: 6px 14px;
      border-radius: 20px;
      font-size: 13px;
      font-weight: 600;
      color: var(--accent);
    }
    .status-dot {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: var(--accent);
      box-shadow: 0 0 8px var(--accent);
      animation: pulse 2s infinite;
    }
    @keyframes pulse { 0% { opacity: 0.6; } 50% { opacity: 1; } 100% { opacity: 0.6; } }

    .container {
      max-width: 1240px;
      margin: 30px auto;
      padding: 0 24px;
    }

    .hero-banner {
      background: linear-gradient(135deg, rgba(0, 229, 255, 0.1) 0%, rgba(139, 92, 246, 0.15) 100%);
      border: 1px solid var(--card-border);
      border-radius: 16px;
      padding: 24px 30px;
      margin-bottom: 28px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 16px;
    }
    .hero-title { font-size: 24px; font-weight: 800; margin-bottom: 6px; }
    .hero-subtitle { color: var(--text-muted); font-size: 14px; }

    .metrics-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
      gap: 16px;
      margin-bottom: 28px;
    }
    .metric-card {
      background: var(--card-bg);
      border: 1px solid var(--card-border);
      border-radius: 14px;
      padding: 20px;
      backdrop-filter: blur(12px);
      transition: transform 0.2s ease, border-color 0.2s ease;
    }
    .metric-card:hover { transform: translateY(-2px); border-color: rgba(0, 229, 255, 0.3); }
    .metric-label { font-size: 12px; color: var(--text-muted); text-transform: uppercase; font-weight: 700; letter-spacing: 0.5px; margin-bottom: 6px; }
    .metric-value { font-size: 26px; font-weight: 800; color: #fff; }
    .metric-sub { font-size: 12px; color: var(--accent); margin-top: 4px; }

    .tabs {
      display: flex;
      gap: 10px;
      border-bottom: 1px solid var(--card-border);
      margin-bottom: 24px;
      padding-bottom: 12px;
      overflow-x: auto;
    }
    .tab-btn {
      background: transparent;
      border: none;
      color: var(--text-muted);
      font-family: inherit;
      font-size: 15px;
      font-weight: 600;
      padding: 9px 20px;
      border-radius: 10px;
      cursor: pointer;
      transition: all 0.2s ease;
      white-space: nowrap;
    }
    .tab-btn.active {
      background: rgba(0, 229, 255, 0.14);
      color: var(--primary);
      border: 1px solid rgba(0, 229, 255, 0.3);
    }
    .tab-content { display: none; }
    .tab-content.active { display: block; }

    .panel-card {
      background: var(--card-bg);
      border: 1px solid var(--card-border);
      border-radius: 16px;
      padding: 26px;
      backdrop-filter: blur(16px);
    }

    .batch-bar {
      background: rgba(11, 15, 25, 0.6);
      border: 1px solid rgba(255, 255, 255, 0.08);
      border-radius: 12px;
      padding: 16px 20px;
      margin-bottom: 22px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 14px;
    }
    .batch-title { font-size: 15px; font-weight: 700; color: #fff; }
    .batch-desc { font-size: 13px; color: var(--text-muted); margin-top: 2px; }
    .batch-actions { display: flex; gap: 10px; flex-wrap: wrap; }

    .search-row {
      display: flex;
      gap: 12px;
      margin-bottom: 20px;
      flex-wrap: wrap;
    }
    .search-box {
      flex: 1;
      min-width: 240px;
      padding: 12px 18px;
      border-radius: 10px;
      border: 1px solid var(--card-border);
      background: rgba(11, 15, 25, 0.7);
      color: #fff;
      font-family: inherit;
      font-size: 15px;
      outline: none;
      transition: border-color 0.2s;
    }
    .search-box:focus { border-color: var(--primary); box-shadow: 0 0 12px rgba(0, 229, 255, 0.2); }

    .filter-pills {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      align-items: center;
    }
    .filter-pill {
      background: rgba(255, 255, 255, 0.05);
      border: 1px solid rgba(255, 255, 255, 0.1);
      color: var(--text-muted);
      padding: 6px 14px;
      border-radius: 8px;
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.2s;
    }
    .filter-pill:hover, .filter-pill.active {
      background: rgba(0, 229, 255, 0.15);
      color: var(--primary);
      border-color: rgba(0, 229, 255, 0.35);
    }

    .grid-table {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(290px, 1fr));
      gap: 16px;
      max-height: 650px;
      overflow-y: auto;
      padding-right: 6px;
    }
    .item-card {
      background: rgba(11, 15, 25, 0.7);
      border: 1px solid var(--card-border);
      border-radius: 12px;
      padding: 18px;
      display: flex;
      flex-direction: column;
      gap: 10px;
      transition: transform 0.2s, border-color 0.2s;
    }
    .item-card:hover {
      border-color: rgba(0, 229, 255, 0.35);
      transform: translateY(-2px);
    }
    .item-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
    }
    .item-title { font-weight: 700; font-size: 16px; color: #fff; }
    .item-subtitle { font-size: 13px; color: var(--text-muted); }

    .badge {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      padding: 4px 9px;
      border-radius: 6px;
      font-size: 11px;
      font-weight: 700;
      width: fit-content;
    }
    .badge-primary { background: rgba(0, 229, 255, 0.15); color: var(--primary); }
    .badge-gold { background: rgba(245, 158, 11, 0.15); color: var(--accent-gold); }
    .badge-purple { background: rgba(139, 92, 246, 0.18); color: var(--accent-purple); }
    .badge-green { background: rgba(16, 185, 129, 0.15); color: var(--accent); }
    .badge-pos {
      font-weight: 800;
      letter-spacing: 0.5px;
      padding: 3px 8px;
      border-radius: 4px;
      background: rgba(255, 255, 255, 0.1);
      color: #fff;
    }
    .badge-pos-fw { background: rgba(239, 68, 68, 0.25); color: #f87171; }
    .badge-pos-mf { background: rgba(16, 185, 129, 0.25); color: #34d399; }
    .badge-pos-df { background: rgba(59, 130, 246, 0.25); color: #60a5fa; }
    .badge-pos-gk { background: rgba(245, 158, 11, 0.25); color: #fbbf24; }

    .player-stats-row {
      display: flex;
      justify-content: space-between;
      align-items: center;
      background: rgba(255, 255, 255, 0.03);
      border-radius: 8px;
      padding: 8px 12px;
      font-size: 13px;
    }

    .form-group { margin-bottom: 20px; }
    .form-group label {
      display: block;
      font-size: 13px;
      font-weight: 600;
      color: var(--text-muted);
      margin-bottom: 8px;
    }
    .form-control {
      width: 100%;
      padding: 11px 16px;
      border-radius: 10px;
      border: 1px solid var(--card-border);
      background: rgba(11, 15, 25, 0.7);
      color: #fff;
      font-family: inherit;
      font-size: 15px;
      outline: none;
    }
    .form-control:focus { border-color: var(--primary); }

    .btn {
      padding: 10px 20px;
      border-radius: 10px;
      font-family: inherit;
      font-size: 14px;
      font-weight: 700;
      cursor: pointer;
      border: none;
      transition: all 0.2s ease;
      display: inline-flex;
      align-items: center;
      gap: 8px;
    }
    .btn-primary {
      background: var(--primary);
      color: #000;
    }
    .btn-primary:hover {
      background: var(--primary-hover);
      box-shadow: 0 0 15px rgba(0, 229, 255, 0.4);
    }
    .btn-accent {
      background: linear-gradient(135deg, var(--accent-purple), #6366f1);
      color: #fff;
    }
    .btn-accent:hover {
      box-shadow: 0 0 15px rgba(139, 92, 246, 0.4);
    }
    .btn-gold {
      background: linear-gradient(135deg, var(--accent-gold), #d97706);
      color: #000;
    }
    .btn-secondary {
      background: rgba(255, 255, 255, 0.08);
      color: #fff;
      border: 1px solid rgba(255, 255, 255, 0.12);
    }
    .btn-secondary:hover { background: rgba(255, 255, 255, 0.15); }
    .btn-sm {
      padding: 6px 14px;
      font-size: 12px;
      border-radius: 8px;
    }

    /* Modal Styles */
    .modal-backdrop {
      display: none;
      position: fixed;
      top: 0; left: 0; right: 0; bottom: 0;
      background: rgba(0, 0, 0, 0.75);
      backdrop-filter: blur(8px);
      z-index: 200;
      align-items: center;
      justify-content: center;
      padding: 20px;
    }
    .modal-backdrop.active { display: flex; }
    .modal-card {
      background: #111827;
      border: 1px solid rgba(0, 229, 255, 0.3);
      border-radius: 18px;
      max-width: 520px;
      width: 100%;
      padding: 28px;
      box-shadow: 0 20px 50px rgba(0, 0, 0, 0.6);
      animation: modalIn 0.25s ease-out;
    }
    @keyframes modalIn { from { opacity: 0; transform: scale(0.95); } to { opacity: 1; transform: scale(1); } }
    .modal-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 20px;
      border-bottom: 1px solid rgba(255, 255, 255, 0.08);
      padding-bottom: 14px;
    }
    .modal-title { font-size: 20px; font-weight: 800; color: #fff; }
    .modal-close {
      background: transparent;
      border: none;
      color: var(--text-muted);
      font-size: 22px;
      cursor: pointer;
    }
    .modal-close:hover { color: #fff; }

    .preset-chips {
      display: flex;
      gap: 6px;
      margin-top: 8px;
      flex-wrap: wrap;
    }
    .chip {
      background: rgba(255, 255, 255, 0.06);
      border: 1px solid rgba(255, 255, 255, 0.1);
      color: var(--text-muted);
      padding: 4px 10px;
      border-radius: 6px;
      font-size: 12px;
      font-weight: 700;
      cursor: pointer;
    }
    .chip:hover {
      background: rgba(0, 229, 255, 0.2);
      color: var(--primary);
      border-color: rgba(0, 229, 255, 0.4);
    }

    .toast {
      position: fixed;
      bottom: 24px;
      right: 24px;
      background: #1f2937;
      border: 1px solid var(--accent);
      color: #fff;
      padding: 14px 22px;
      border-radius: 12px;
      font-size: 14px;
      font-weight: 600;
      box-shadow: 0 10px 30px rgba(0,0,0,0.5);
      z-index: 300;
      display: none;
      align-items: center;
      gap: 10px;
    }
    .toast.show { display: flex; animation: toastIn 0.3s ease; }
    @keyframes toastIn { from { transform: translateY(20px); opacity: 0; } to { transform: translateY(0); opacity: 1; } }

    /* Progression Studio CSS */
    .prog-group-row {
      background: rgba(255, 255, 255, 0.03);
      border: 1px solid rgba(255, 255, 255, 0.06);
      border-radius: 12px;
      padding: 12px 16px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      transition: background 0.2s, border-color 0.2s;
    }
    .prog-group-row:hover {
      background: rgba(255, 255, 255, 0.05);
      border-color: rgba(0, 229, 255, 0.25);
    }
    .prog-group-info {
      display: flex;
      flex-direction: column;
      gap: 3px;
    }
    .prog-group-name {
      font-size: 14px;
      font-weight: 700;
      color: #fff;
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .prog-group-stats {
      font-size: 11px;
      color: var(--text-muted);
    }
    .prog-controls {
      display: flex;
      align-items: center;
      gap: 12px;
    }
    .prog-cost-tag {
      font-size: 11px;
      color: var(--text-muted);
      text-align: right;
      min-width: 65px;
    }
    .stepper {
      display: flex;
      align-items: center;
      background: rgba(11, 15, 25, 0.8);
      border: 1px solid var(--card-border);
      border-radius: 8px;
      overflow: hidden;
    }
    .stepper-btn {
      background: transparent;
      border: none;
      color: #fff;
      font-size: 16px;
      font-weight: 700;
      width: 32px;
      height: 32px;
      display: flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      transition: background 0.2s, color 0.2s;
    }
    .stepper-btn:hover:not(:disabled) {
      background: rgba(0, 229, 255, 0.2);
      color: var(--primary);
    }
    .stepper-btn:disabled {
      color: rgba(255, 255, 255, 0.2);
      cursor: not-allowed;
    }
    .stepper-val {
      min-width: 36px;
      text-align: center;
      font-size: 14px;
      font-weight: 800;
      color: var(--primary);
      padding: 0 4px;
    }

    /* 10-Slot Skills Studio CSS */
    .skill-slot-card {
      background: rgba(255, 255, 255, 0.03);
      border: 1px solid rgba(255, 255, 255, 0.08);
      border-radius: 12px;
      padding: 10px 14px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      transition: all 0.2s;
    }
    .skill-slot-card:hover {
      border-color: rgba(139, 92, 246, 0.4);
      background: rgba(255, 255, 255, 0.05);
    }
    .skill-slot-header {
      display: flex;
      align-items: center;
      gap: 10px;
    }
    .skill-slot-num {
      font-size: 11px;
      font-weight: 800;
      color: var(--accent-purple);
      background: rgba(139, 92, 246, 0.15);
      padding: 3px 8px;
      border-radius: 6px;
      white-space: nowrap;
    }
    .skill-slot-name {
      font-size: 13px;
      font-weight: 700;
      color: #fff;
    }
    .skill-slot-empty {
      font-size: 13px;
      font-style: italic;
      color: var(--text-muted);
    }
    .picker-skill-row {
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 10px 14px;
      border-radius: 8px;
      background: rgba(255, 255, 255, 0.03);
      border: 1px solid rgba(255, 255, 255, 0.06);
      cursor: pointer;
      transition: all 0.15s;
    }
    .picker-skill-row:hover {
      background: rgba(139, 92, 246, 0.15);
      border-color: rgba(139, 92, 246, 0.4);
    }
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <div class="brand-logo">eX</div>
      <div>
        <div class="brand-title">efootxi Offline Gateway</div>
        <div style="font-size: 12px; color: var(--text-muted);">Player Studio & Control Center</div>
      </div>
    </div>
    <div class="status-badge">
      <div class="status-dot"></div>
      Gateway Online • Port 8080
    </div>
  </header>

  <div class="container">
    <div class="hero-banner">
      <div>
        <div class="hero-title">eFootball Mobile Offline Studio</div>
        <div class="hero-subtitle">
          Customize player playstyles, train max levels with 1-click, and manage division ratings.
        </div>
      </div>
      <div>
        <button class="btn btn-primary btn-sm" onclick="batchMaxLevel(null)">
          ⚡ Max Out All Players (Auto XP)
        </button>
      </div>
    </div>

    <!-- Live Metrics Grid -->
    <div class="metrics-grid">
      <div class="metric-card">
        <div class="metric-label">Account Resources</div>
        <div class="metric-value" id="val-gp">-</div>
        <div class="metric-sub" id="val-coins-sub">Coins: -</div>
      </div>
      <div class="metric-card">
        <div class="metric-label">Elite Cards (Epic/BT/ST)</div>
        <div class="metric-value" id="val-players">-</div>
        <div class="metric-sub">Purified Database</div>
      </div>
      <div class="metric-card">
        <div class="metric-label">AI Division Level</div>
        <div class="metric-value" id="val-division">Division 2</div>
        <div class="metric-sub" id="val-rating">1,400 Rating (HARDEST)</div>
      </div>
      <div class="metric-card">
        <div class="metric-label">Managers & Formations</div>
        <div class="metric-value" id="val-coaches">70</div>
        <div class="metric-sub">Active Manager Database</div>
      </div>
    </div>

    <div class="tabs">
      <button class="tab-btn active" onclick="switchTab('players')">⚽ Player & Squad Studio</button>
      <button class="tab-btn" onclick="switchTab('skills')">📖 English Skills (67)</button>
      <button class="tab-btn" onclick="switchTab('account')">⚙️ Account & Resources</button>
      <button class="tab-btn" onclick="switchTab('network')">📱 Android Connection Guide</button>
    </div>

    <!-- Players Tab (Player Studio) -->
    <div id="tab-players" class="tab-content active panel-card">
      <div class="batch-bar">
        <div>
          <div class="batch-title">⚡ 1-Click Roster Operations</div>
          <div class="batch-desc">Instantly train and level up all 1,698 players in your club.</div>
        </div>
        <div class="batch-actions">
          <button class="btn btn-primary btn-sm" onclick="batchMaxLevel(null)">
            🌟 Max Out Levels (Current Limits)
          </button>
          <button class="btn btn-accent btn-sm" onclick="batchMaxLevel(50)">
            🚀 Boost Cap 50 & Max Out
          </button>
          <button class="btn btn-gold btn-sm" onclick="batchAutoAllocate()">
            ⚡ Auto-Allocate All to 99-100+ OVR
          </button>
        </div>
      </div>

      <div class="search-row">
        <input type="text" class="search-box" id="player-search" placeholder="Search by Player Name, Club, Card ID, or Position (e.g. Beckham, Messi, CF)..." oninput="debouncePlayerSearch()">
        <div class="filter-pills">
          <button class="filter-pill active" onclick="setPosFilter('')">All</button>
          <button class="filter-pill" onclick="setPosFilter('FW')">FW (Attackers)</button>
          <button class="filter-pill" onclick="setPosFilter('MF')">MF (Midfield)</button>
          <button class="filter-pill" onclick="setPosFilter('DF')">DF (Defense)</button>
          <button class="filter-pill" onclick="setPosFilter('GK')">GK (Goalkeepers)</button>
        </div>
      </div>

      <div style="display: flex; justify-content: space-between; align-items: center; margin-top: -6px; margin-bottom: 14px; font-size: 13px; color: var(--text-muted); flex-wrap: wrap; gap: 8px;">
        <div id="player-count-label" style="font-weight: 600; color: #fff;">Showing 0 of 1,698 players</div>
        <div style="display: flex; gap: 8px; align-items: center;">
          <span>Display:</span>
          <select id="player-page-size" style="background: rgba(11, 15, 25, 0.85); border: 1px solid var(--card-border); color: #fff; border-radius: 6px; padding: 4px 10px; font-size: 12px; font-family: inherit; outline: none; cursor: pointer;" onchange="changePageSize()">
            <option value="48">48 Cards</option>
            <option value="96">96 Cards</option>
            <option value="200">200 Cards</option>
            <option value="all">🌟 All 1,698 Players</option>
          </select>
        </div>
      </div>

      <div class="grid-table" id="players-list">
        <div style="color: var(--text-muted); padding: 24px; text-align: center;">Loading elite cards...</div>
      </div>

      <div id="load-more-container" style="text-align: center; margin-top: 24px; display: none;">
        <button class="btn btn-secondary" id="btn-load-more" onclick="loadMorePlayers()" style="padding: 12px 32px; font-size: 14px; margin: 0 auto; box-shadow: 0 4px 20px rgba(0,0,0,0.4); cursor: pointer;">
          ⬇️ Load More Players (<span id="load-more-count">0</span> remaining)
        </button>
      </div>
    </div>

    <!-- Skills Tab -->
    <div id="tab-skills" class="tab-content panel-card">
      <h3 style="margin-bottom: 12px;">English Skills Catalog</h3>
      <p style="color: var(--text-muted); font-size: 14px; margin-bottom: 18px;">
        All 67 player skills translated to official eFootball English terminology.
      </p>
      <input type="text" class="search-box" id="skill-search" placeholder="Filter skills (e.g., Curler, Dribble, Shot, Pass)..." oninput="filterSkills()">
      <div class="grid-table" id="skills-list"></div>
    </div>

    <!-- Account Tab -->
    <div id="tab-account" class="tab-content panel-card">
      <h3 style="margin-bottom: 8px;">👤 User & Account Studio</h3>
      <p style="color: var(--text-muted); font-size: 14px; margin-bottom: 20px;">
        Ganti profil nama pengguna, Game Points (GP), eFootball Coins, dan Divisi AI secara instan.
      </p>

      <div class="form-group">
        <label>⚡ Quick Profile Presets (Pilih Profil Cepat)</label>
        <select class="form-control" id="acc-preset" style="max-width: 360px;" onchange="applyPreset(this.value)">
          <option value="">-- Pilih Profil Cepat / Switch User --</option>
          <option value="efootxi">⭐ efootxi (Default Mod • 99,999 GP & Coins • Divisi 2)</option>
          <option value="pro">🔥 Pro Master (1,000,000 GP & Coins • Divisi 1)</option>
          <option value="dream">👑 Dream Team (999,999 GP & Coins • Divisi 3 Skip)</option>
        </select>
      </div>

      <div class="form-group">
        <label>AI League Division</label>
        <select class="form-control" id="acc-division" style="max-width: 360px;">
          <option value="1">Division 1 (Legend • 1500+)</option>
          <option value="2">Division 2 (Superstar • 1400)</option>
          <option value="3">Division 3 (Top Player • 1300)</option>
          <option value="4">Division 4 (Professional)</option>
          <option value="5">Division 5 (Regular)</option>
          <option value="6">Division 6 (Regular)</option>
          <option value="7">Division 7 (Amateur)</option>
          <option value="8">Division 8 (Standard)</option>
          <option value="9">Division 9 (Beginner)</option>
          <option value="10">Division 10 (Beginner)</option>
        </select>
      </div>
      <div class="form-group">
        <label>Manager / User Name</label>
        <input type="text" class="form-control" id="acc-username" value="efootxi" style="max-width: 360px;">
      </div>
      <div class="form-group">
        <label>Game Points (GP)</label>
        <input type="number" class="form-control" id="acc-gp" value="99999" style="max-width: 360px;">
      </div>
      <div class="form-group">
        <label>eFootball Coins</label>
        <input type="number" class="form-control" id="acc-coins" value="99999" style="max-width: 360px;">
      </div>

      <div style="background: rgba(0, 229, 255, 0.08); border: 1px solid rgba(0, 229, 255, 0.25); border-radius: 12px; padding: 16px; margin: 20px 0; max-width: 540px;">
        <h4 style="color: var(--primary); margin-bottom: 8px; font-size: 15px;">🎮 Cara Masuk ke Game Setelah Ganti User / Edit Pemain:</h4>
        <ol style="margin-left: 20px; font-size: 13px; line-height: 1.8; color: #d1d5db;">
          <li>Klik tombol <strong>💾 Save Changes</strong> di bawah.</li>
          <li>Buka game <strong>efootxi / eFootball</strong> di HP Anda.</li>
          <li>Di <strong>Layar Judul (Title Screen)</strong>, langsung ketuk layar untuk masuk (Login Ulang). Game otomatis menarik nama user, koin, GP, dan semua skill/rating pemain terbaru!</li>
          <li>Jika game sudah terbuka di latar belakang: Cukup ganti Game Plan (Formasi) atau masuk ke menu My Team ➔ Players untuk memuat ulang pemain secara instan!</li>
        </ol>
      </div>

      <button class="btn btn-primary" onclick="saveAccount()">💾 Save Changes & Apply</button>
      <span id="save-status" style="margin-left: 12px; font-size: 14px; color: var(--accent);"></span>
    </div>

    <!-- Network Guide Tab -->
    <div id="tab-network" class="tab-content panel-card">
      <h3 style="margin-bottom: 12px;">How to Connect Game Client to this Server</h3>
      <div style="line-height: 1.7; font-size: 15px; color: #d1d5db;">
        <p><strong>1. Inside the Android APK (Default offline mode):</strong><br>
        The installed APK automatically launches the gateway backend on <code>127.0.0.1</code> inside the phone's background process. No PC setup required.</p>
        <br>
        <p><strong>2. From Phone / Emulator to PC:</strong><br>
        If running this server on PC and playing through an Android phone or emulator:
        <ul style="margin-left: 24px; margin-top: 8px;">
          <li>Make sure PC and phone are on the same Wi-Fi network.</li>
          <li>Or run <code>adb reverse tcp:8080 tcp:8080</code> over USB cable.</li>
          <li>All eFootball AES-256 packets will be handled by this gateway server.</li>
        </ul>
        </p>
      </div>
    </div>
  </div>

  <!-- Player Edit Modal -->
  <div id="edit-modal" class="modal-backdrop">
    <div class="modal-card">
      <div class="modal-header">
        <div>
          <div class="modal-title" id="modal-player-title">Edit Player</div>
          <div style="font-size: 13px; color: var(--text-muted);" id="modal-player-sub">Card ID: -</div>
        </div>
        <button class="modal-close" onclick="closeModal()">&times;</button>
      </div>

      <input type="hidden" id="edit-pid">
      <input type="hidden" id="edit-serial">

      <div class="form-group">
        <label>Playing Style (Playstyle)</label>
        <select class="form-control" id="modal-playstyle" onchange="updatePlaystyleDesc()"></select>
        <div id="modal-playstyle-desc" style="font-size: 12px; color: var(--primary); margin-top: 6px; line-height: 1.4;"></div>
      </div>

      <div class="form-group">
        <label>Max Level Cap (level_limit)</label>
        <input type="number" class="form-control" id="modal-level-limit" min="1" max="100" value="35">
        <div class="preset-chips">
          <span class="chip" onclick="setLevelPreset(30)">Cap 30</span>
          <span class="chip" onclick="setLevelPreset(35)">Cap 35</span>
          <span class="chip" onclick="setLevelPreset(45)">Cap 45</span>
          <span class="chip" onclick="setLevelPreset(50)">Cap 50</span>
          <span class="chip" onclick="setLevelPreset(60)">Cap 60</span>
          <span class="chip" onclick="setLevelPreset(70)">Cap 70</span>
          <span class="chip" onclick="setLevelPreset(100)">Cap 100</span>
        </div>
      </div>

      <div class="form-group" style="background: rgba(0, 229, 255, 0.05); border: 1px solid rgba(0, 229, 255, 0.15); padding: 12px 16px; border-radius: 10px;">
        <label style="display: flex; align-items: center; gap: 8px; cursor: pointer; color: #fff; margin-bottom: 0;">
          <input type="checkbox" id="modal-instant-max" checked style="width: 16px; height: 16px; accent-color: var(--primary);">
          <span><strong>Instant Max Out</strong> (Train to Max Level & Award All Progression Points)</span>
        </label>
      </div>

      <div style="display: flex; justify-content: flex-end; gap: 10px; margin-top: 24px;">
        <button class="btn btn-secondary" onclick="closeModal()">Cancel</button>
        <button class="btn btn-primary" id="btn-save-player" onclick="submitPlayerEdit()">Save Changes</button>
      </div>
    </div>
  </div>

  <!-- Player Progression Modal -->
  <div id="progression-modal" class="modal-backdrop">
    <div class="modal-card" style="max-width: 620px;">
      <div class="modal-header">
        <div>
          <div class="modal-title" id="prog-player-name">Player Progression</div>
          <div style="font-size: 13px; color: var(--text-muted);" id="prog-player-sub">Card ID: -</div>
        </div>
        <div style="display: flex; align-items: center; gap: 12px;">
          <div id="prog-ovr-badge" class="badge badge-gold" style="font-size: 15px; padding: 6px 12px;">★ 99 OVR</div>
          <button class="modal-close" onclick="closeProgressionModal()">&times;</button>
        </div>
      </div>

      <input type="hidden" id="prog-pid">
      <input type="hidden" id="prog-serial">

      <!-- Budget / Available Points Bar -->
      <div style="background: rgba(0, 229, 255, 0.08); border: 1px solid rgba(0, 229, 255, 0.25); border-radius: 12px; padding: 14px 18px; margin-bottom: 18px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;">
        <div>
          <div style="font-size: 11px; text-transform: uppercase; color: var(--text-muted); font-weight: 700;">Remaining Progression Points</div>
          <div style="font-size: 22px; font-weight: 800; color: var(--primary);" id="prog-points-display">
            <span id="prog-points-avail">0</span> <span style="font-size: 13px; font-weight: 500; color: var(--text-muted);">/ <span id="prog-points-total">0</span> total pts</span>
          </div>
        </div>
        <div style="display: flex; gap: 8px;">
          <button class="btn btn-primary btn-sm" onclick="applyAutoAllocateCurrent()">
            ⚡ 1-Click Auto Max OVR
          </button>
          <button class="btn btn-secondary btn-sm" onclick="resetProgressionCurrent()">
            🔄 Reset
          </button>
        </div>
      </div>

      <!-- Progression Groups Stepper List -->
      <div id="prog-groups-container" style="display: flex; flex-direction: column; gap: 10px; max-height: 380px; overflow-y: auto; padding-right: 4px;">
        <div style="text-align: center; color: var(--text-muted); padding: 20px;">Loading stats...</div>
      </div>

      <div style="display: flex; justify-content: space-between; align-items: center; margin-top: 20px; border-top: 1px solid rgba(255,255,255,0.08); padding-top: 16px; flex-wrap: wrap; gap: 10px;">
        <div id="prog-status-note" style="font-size: 13px; color: var(--accent);">Ready to allocate</div>
        <div style="display: flex; gap: 10px;">
          <button class="btn btn-secondary" onclick="closeProgressionModal()">Cancel</button>
          <button class="btn btn-primary" id="btn-save-progression" onclick="saveManualProgression()">Save Progression</button>
        </div>
      </div>
    </div>
  </div>

  <!-- Player 10-Slot Skills Studio Modal -->
  <div id="skills-modal" class="modal-backdrop">
    <div class="modal-card" style="max-width: 660px;">
      <div class="modal-header">
        <div>
          <div class="modal-title" id="skills-player-name">Player Skills Studio</div>
          <div style="font-size: 13px; color: var(--text-muted);" id="skills-player-sub">Card ID: -</div>
        </div>
        <div style="display: flex; align-items: center; gap: 12px;">
          <div id="skills-slot-badge" class="badge badge-purple" style="font-size: 13px; padding: 6px 12px;">10 Slots Unlocked</div>
          <button class="modal-close" onclick="closeSkillsModal()">&times;</button>
        </div>
      </div>

      <input type="hidden" id="skills-pid">
      <input type="hidden" id="skills-serial">

      <!-- Quick Preset Actions Bar -->
      <div style="background: rgba(139, 92, 246, 0.08); border: 1px solid rgba(139, 92, 246, 0.25); border-radius: 12px; padding: 12px 16px; margin-bottom: 16px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px;">
        <div style="font-size: 12px; color: #fff; font-weight: 700;">
          ⚡ Quick 10-Slot Meta Loadout:
        </div>
        <div style="display: flex; gap: 6px; flex-wrap: wrap;">
          <button class="btn btn-secondary btn-sm" onclick="applySkillPreset('FW')">⚽ FW Meta</button>
          <button class="btn btn-secondary btn-sm" onclick="applySkillPreset('MF')">🎯 MF Meta</button>
          <button class="btn btn-secondary btn-sm" onclick="applySkillPreset('DF')">🛡️ DF Meta</button>
          <button class="btn btn-secondary btn-sm" style="color: var(--accent-red);" onclick="clearAllSkills()">🗑️ Clear All</button>
        </div>
      </div>

      <!-- 10 Slots Grid -->
      <div id="skills-slots-container" style="display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 10px; max-height: 380px; overflow-y: auto; padding-right: 4px;">
        <div style="text-align: center; color: var(--text-muted); padding: 20px;">Loading skill slots...</div>
      </div>

      <div style="display: flex; justify-content: flex-end; gap: 10px; margin-top: 20px; border-top: 1px solid rgba(255,255,255,0.08); padding-top: 16px;">
        <button class="btn btn-secondary" onclick="closeSkillsModal()">Close</button>
      </div>
    </div>
  </div>

  <!-- Skill Picker Sub-Modal -->
  <div id="skill-picker-modal" class="modal-backdrop" style="z-index: 250;">
    <div class="modal-card" style="max-width: 500px;">
      <div class="modal-header">
        <div>
          <div class="modal-title">Select Skill for Slot <span id="picker-slot-num">1</span></div>
          <div style="font-size: 12px; color: var(--text-muted);">Choose from available skills</div>
        </div>
        <button class="modal-close" onclick="closeSkillPicker()">&times;</button>
      </div>
      <input type="text" class="search-box" id="picker-search" placeholder="Search skills (e.g., Curler, Dribble, Shot, Pass)..." oninput="filterPickerSkills()" style="margin-bottom: 14px;">
      <div id="picker-skills-list" style="display: flex; flex-direction: column; gap: 6px; max-height: 340px; overflow-y: auto; padding-right: 4px;"></div>
    </div>
  </div>

  <!-- Toast Notification -->
  <div id="toast" class="toast">
    <span id="toast-icon">✓</span>
    <span id="toast-msg">Action completed successfully</span>
  </div>

  <script>
    let allSkills = [];
    let allPlaystyles = [];
    let currentPlayers = [];
    let currentOffset = 0;
    let currentLimit = 48;
    let totalPlayersCount = 0;
    let hasMorePlayers = false;
    let isLoadingMore = false;
    let activePosFilter = '';
    let searchDebounceTimer = null;

    function switchTab(name) {
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
      document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
      event.target.classList.add('active');
      document.getElementById('tab-' + name).classList.add('active');
      if (name === 'skills' && allSkills.length === 0) loadSkills();
      if (name === 'players' && currentPlayers.length === 0) loadPlayers();
    }

    function showToast(msg, isError = false) {
      const toast = document.getElementById('toast');
      document.getElementById('toast-msg').innerText = msg;
      document.getElementById('toast-icon').innerText = isError ? '⚠' : '✓';
      toast.style.borderColor = isError ? 'var(--accent-red)' : 'var(--accent)';
      toast.classList.add('show');
      setTimeout(() => toast.classList.remove('show'), 3500);
    }

    async function loadPlaystyles() {
      try {
        const res = await fetch('/api/playstyles');
        allPlaystyles = await res.json();
        const sel = document.getElementById('modal-playstyle');
        sel.innerHTML = allPlaystyles.map(p => `<option value="${p.id}">${p.name}</option>`).join('');
      } catch (e) {
        console.error('Error loading playstyles:', e);
      }
    }

    function updatePlaystyleDesc() {
      const id = parseInt(document.getElementById('modal-playstyle').value, 10);
      const found = allPlaystyles.find(p => p.id === id);
      document.getElementById('modal-playstyle-desc').innerText = found ? ('• ' + found.desc) : '';
    }

    function setLevelPreset(val) {
      document.getElementById('modal-level-limit').value = val;
    }

    async function loadSkills() {
      const res = await fetch('/api/skills');
      allSkills = await res.json();
      renderSkills(allSkills);
    }

    function renderSkills(list) {
      const container = document.getElementById('skills-list');
      container.innerHTML = list.map(s => `
        <div class="item-card">
          <div class="item-header">
            <span class="badge badge-primary">${s.category || 'SKILL'}</span>
            <span style="font-size: 11px; color: var(--text-muted);">ID #${s.id}</span>
          </div>
          <div class="item-title">${s.display_name}</div>
          <div class="item-subtitle">Native: <code>${s.native_name}</code></div>
        </div>
      `).join('');
    }

    function filterSkills() {
      const q = document.getElementById('skill-search').value.toLowerCase();
      const filtered = allSkills.filter(s =>
        s.display_name.toLowerCase().includes(q) ||
        s.native_name.toLowerCase().includes(q) ||
        (s.category && s.category.toLowerCase().includes(q))
      );
      renderSkills(filtered);
    }

    function changePageSize() {
      const val = document.getElementById('player-page-size').value;
      currentLimit = (val === 'all') ? 2000 : parseInt(val, 10);
      currentOffset = 0;
      loadPlayers(false);
    }

    function debouncePlayerSearch() {
      clearTimeout(searchDebounceTimer);
      searchDebounceTimer = setTimeout(() => {
        currentOffset = 0;
        loadPlayers(false);
      }, 300);
    }

    function setPosFilter(posGroup) {
      activePosFilter = posGroup;
      document.querySelectorAll('.filter-pill').forEach(p => p.classList.remove('active'));
      event.target.classList.add('active');
      currentOffset = 0;
      loadPlayers(false);
    }

    async function loadPlayers(append = false) {
      const q = document.getElementById('player-search').value.trim();
      const container = document.getElementById('players-list');
      const countLabel = document.getElementById('player-count-label');
      const loadMoreContainer = document.getElementById('load-more-container');
      const loadMoreBtn = document.getElementById('btn-load-more');

      if (!append) {
        currentOffset = 0;
        container.innerHTML = '<div style="color: var(--text-muted); padding: 30px; text-align: center; grid-column: 1 / -1;">Loading players...</div>';
      } else {
        if (isLoadingMore) return;
        isLoadingMore = true;
        loadMoreBtn.innerText = '⏳ Loading more players...';
        loadMoreBtn.disabled = true;
      }

      try {
        const url = `/api/players?q=${encodeURIComponent(q)}&pos=${encodeURIComponent(activePosFilter)}&offset=${currentOffset}&limit=${currentLimit}`;
        const res = await fetch(url);
        const data = await res.json();

        const newPlayers = data.players || [];
        totalPlayersCount = data.total !== undefined ? data.total : (data.players ? data.players.length : 0);
        hasMorePlayers = !!data.more;
        currentOffset = data.next_offset || (currentOffset + newPlayers.length);

        if (append) {
          currentPlayers = currentPlayers.concat(newPlayers);
        } else {
          currentPlayers = newPlayers;
        }

        if (countLabel) {
          countLabel.innerText = `Showing ${currentPlayers.length} of ${totalPlayersCount} players (${data.total_club || 1698} in Club)`;
        }

        if (currentPlayers.length === 0) {
          container.innerHTML = '<div style="color: var(--text-muted); padding: 30px; text-align: center; grid-column: 1 / -1;">No matching players found.</div>';
          if (loadMoreContainer) loadMoreContainer.style.display = 'none';
          return;
        }

        renderPlayerCards(append, newPlayers);

        if (loadMoreContainer) {
          if (hasMorePlayers) {
            loadMoreContainer.style.display = 'block';
            const remaining = totalPlayersCount - currentPlayers.length;
            document.getElementById('load-more-count').innerText = remaining > 0 ? remaining : 0;
            loadMoreBtn.innerHTML = `⬇️ Load More Players (${remaining} remaining)`;
            loadMoreBtn.disabled = false;
          } else {
            loadMoreContainer.style.display = 'none';
          }
        }
      } catch (err) {
        if (!append) {
          container.innerHTML = `<div style="color: var(--accent-red); padding: 30px; text-align: center; grid-column: 1 / -1;">Failed to load players: ${err.message}</div>`;
        }
      } finally {
        isLoadingMore = false;
        if (loadMoreBtn && hasMorePlayers) {
          loadMoreBtn.disabled = false;
        }
      }
    }

    function loadMorePlayers() {
      if (hasMorePlayers && !isLoadingMore) {
        loadPlayers(true);
      }
    }

    function renderPlayerCards(append, playersToRender) {
      const container = document.getElementById('players-list');
      const list = append ? playersToRender : currentPlayers;
      const html = list.map(p => {
        const posClass = p.position === 'GK' ? 'badge-pos-gk' :
                         ['CB', 'LB', 'RB'].includes(p.position) ? 'badge-pos-df' :
                         ['AMF', 'CMF', 'DMF', 'LMF', 'RMF'].includes(p.position) ? 'badge-pos-mf' : 'badge-pos-fw';

        return `
          <div class="item-card">
            <div class="item-header">
              <div style="display: flex; gap: 6px; align-items: center;">
                <span class="badge badge-pos ${posClass}">${p.position || 'PLY'}</span>
                <span class="badge badge-gold">★ ${p.overall || 85}</span>
              </div>
              <span style="font-size: 11px; color: var(--text-muted);">#${p.id}</span>
            </div>

            <div>
              <div class="item-title" style="font-size: 16px; font-weight: 800; color: #fff;">${p.name || 'Card #' + p.id}</div>
              <div class="item-subtitle" style="display: flex; gap: 8px; align-items: center; margin-top: 3px; flex-wrap: wrap;">
                <span style="color: var(--text-muted); font-size: 12px;">${p.team ? p.team + ' • ' : ''}ID: ${p.id}</span>
                <span style="color: var(--primary); font-size: 12px; font-weight: 600;">🎯 ${p.play_style_name || 'Standard'}</span>
              </div>
            </div>

            <div class="player-stats-row">
              <span style="color: var(--text-muted);">Level Cap:</span>
              <span style="font-weight: 700; color: #fff;">Lv ${p.level} / ${p.level_limit}</span>
            </div>

            <div class="player-stats-row">
              <span style="color: var(--text-muted);">Progression Points:</span>
              <span style="font-weight: 700; color: var(--accent);">${p.customize_point || 0} pts</span>
            </div>

            <div style="display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 6px; margin-top: 6px;">
              <button class="btn btn-secondary btn-sm" style="justify-content: center; padding: 6px 4px; font-size: 11px;" onclick='openEditModal(${JSON.stringify(p)})'>
                ✏️ Style & Cap
              </button>
              <button class="btn btn-primary btn-sm" style="justify-content: center; padding: 6px 4px; font-size: 11px;" onclick='openProgressionModal(${JSON.stringify(p)})'>
                ⚡ Stats Studio
              </button>
              <button class="btn btn-accent btn-sm" style="justify-content: center; padding: 6px 4px; font-size: 11px;" onclick='openSkillsModal(${JSON.stringify(p)})'>
                🎯 10 Skills
              </button>
            </div>
          </div>
        `;
      }).join('');

      if (append) {
        container.insertAdjacentHTML('beforeend', html);
      } else {
        container.innerHTML = html;
      }
    }

    window.addEventListener('scroll', () => {
      const tab = document.getElementById('tab-players');
      if (tab && tab.classList.contains('active')) {
        if ((window.innerHeight + window.scrollY) >= document.body.offsetHeight - 500) {
          if (hasMorePlayers && !isLoadingMore) {
            loadPlayers(true);
          }
        }
      }
    });

    function openEditModal(player) {
      document.getElementById('edit-pid').value = player.id;
      document.getElementById('edit-serial').value = player.serial;
      document.getElementById('modal-player-title').innerText = player.name || ('Card #' + player.id);
      document.getElementById('modal-player-sub').innerText = `${player.team ? player.team + ' • ' : ''}ID: ${player.id} • Serial: ${player.serial} • Pos: ${player.position || '-'}`;

      const psId = (player.play_style && player.play_style[0] !== undefined) ? player.play_style[0] : 0;
      document.getElementById('modal-playstyle').value = psId;
      updatePlaystyleDesc();

      document.getElementById('modal-level-limit').value = player.level_limit || 35;
      document.getElementById('modal-instant-max').checked = true;

      document.getElementById('edit-modal').classList.add('active');
    }

    function closeModal() {
      document.getElementById('edit-modal').classList.remove('active');
    }

    async function submitPlayerEdit() {
      const pid = parseInt(document.getElementById('edit-pid').value, 10);
      const serial = parseInt(document.getElementById('edit-serial').value, 10);
      const play_style = parseInt(document.getElementById('modal-playstyle').value, 10);
      const level_limit = parseInt(document.getElementById('modal-level-limit').value, 10);
      const instant_max = document.getElementById('modal-instant-max').checked;

      const btn = document.getElementById('btn-save-player');
      btn.innerText = 'Saving...';
      btn.disabled = true;

      try {
        const res = await fetch('/api/player/edit', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({
            id: pid,
            serial: serial,
            play_style: play_style,
            level_limit: level_limit,
            instant_max: instant_max
          })
        });
        const data = await res.json();
        if (data.saved) {
          showToast(`✓ Player #${pid} updated: ${data.player.play_style_name}, Max Level ${data.player.level_limit}!`);
          closeModal();
          loadPlayers();
          loadStats();
        } else {
          showToast(data.error || 'Error updating player', true);
        }
      } catch (e) {
        showToast('Network error updating player', true);
      } finally {
        btn.innerText = 'Save Changes';
        btn.disabled = false;
      }
    }

    async function batchMaxLevel(boostCap) {
      const confirmMsg = boostCap ?
        `Set ALL players to Level Cap ${boostCap} and Max them out with full points?` :
        `Max out ALL players to their current level caps and grant all points?`;

      if (!confirm(confirmMsg)) return;

      showToast('Processing all players in database...', false);
      try {
        const res = await fetch('/api/players/max_all', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({ boost_cap: boostCap })
        });
        const data = await res.json();
        if (data.saved) {
          showToast(data.message || 'All players maxed out successfully!');
          loadPlayers();
          loadStats();
        } else {
          showToast(data.error || 'Batch update failed', true);
        }
      } catch (e) {
        showToast('Network error during batch update', true);
      }
    }

    let currentProgData = null;

    function calcCost(u) {
      let c = 0;
      for (let i = 0; i < u; i++) {
        c += Math.floor(i / 4) + 1;
      }
      return c;
    }

    function nextCost(u) {
      return Math.floor(u / 4) + 1;
    }

    async function openProgressionModal(player) {
      document.getElementById('prog-pid').value = player.id;
      document.getElementById('prog-serial').value = player.serial;
      document.getElementById('prog-player-name').innerText = player.name || ('Card #' + player.id);
      document.getElementById('prog-player-sub').innerText = `${player.team ? player.team + ' • ' : ''}ID: ${player.id} • Serial: ${player.serial} • Pos: ${player.position || '-'}`;
      document.getElementById('prog-ovr-badge').innerText = `★ ${player.overall || 85} OVR`;
      document.getElementById('prog-groups-container').innerHTML = '<div style="text-align: center; color: var(--text-muted); padding: 20px;">Loading stats...</div>';
      document.getElementById('progression-modal').classList.add('active');

      try {
        const res = await fetch(`/api/player/progression?id=${player.id}&serial=${player.serial}`);
        currentProgData = await res.json();
        renderProgressionModal();
      } catch (e) {
        document.getElementById('prog-groups-container').innerHTML = '<div style="color: var(--accent-red); padding: 20px; text-align: center;">Failed to load progression data</div>';
      }
    }

    function closeProgressionModal() {
      document.getElementById('progression-modal').classList.remove('active');
      currentProgData = null;
    }

    function renderProgressionModal() {
      if (!currentProgData) return;
      document.getElementById('prog-ovr-badge').innerText = `★ ${currentProgData.overall || 85} OVR`;
      document.getElementById('prog-points-avail').innerText = currentProgData.available;
      document.getElementById('prog-points-total').innerText = currentProgData.budget;

      const container = document.getElementById('prog-groups-container');
      container.innerHTML = currentProgData.groups.map(g => {
        const costForNext = nextCost(g.upgrades);
        const canIncrease = currentProgData.available >= costForNext;
        const canDecrease = g.upgrades > 0;
        return `
          <div class="prog-group-row">
            <div class="prog-group-info">
              <div class="prog-group-name">
                <span>${g.icon}</span>
                <span>${g.name}</span>
              </div>
              <div class="prog-group-stats">${g.stats}</div>
            </div>
            <div class="prog-controls">
              <div class="prog-cost-tag">
                <span style="font-weight: 700; color: #fff;">${g.spent} pts</span><br>
                <span style="color: var(--primary);">+1: ${costForNext} pt${costForNext > 1 ? 's' : ''}</span>
              </div>
              <div class="stepper">
                <button class="stepper-btn" onclick="adjustStat('${g.group}', -1)" ${!canDecrease ? 'disabled' : ''}>−</button>
                <div class="stepper-val">+${g.upgrades}</div>
                <button class="stepper-btn" onclick="adjustStat('${g.group}', 1)" ${!canIncrease ? 'disabled' : ''}>+</button>
              </div>
            </div>
          </div>
        `;
      }).join('');
    }

    function adjustStat(groupKey, delta) {
      if (!currentProgData) return;
      const g = currentProgData.groups.find(x => x.group === groupKey);
      if (!g) return;

      if (delta > 0) {
        const cost = nextCost(g.upgrades);
        if (currentProgData.available >= cost) {
          currentProgData.available -= cost;
          g.upgrades += 1;
          g.spent = calcCost(g.upgrades);
          g.next_cost = nextCost(g.upgrades);
          renderProgressionModal();
        }
      } else if (delta < 0 && g.upgrades > 0) {
        const refund = nextCost(g.upgrades - 1);
        currentProgData.available += refund;
        g.upgrades -= 1;
        g.spent = calcCost(g.upgrades);
        g.next_cost = nextCost(g.upgrades);
        renderProgressionModal();
      }
    }

    async function applyAutoAllocateCurrent() {
      if (!currentProgData) return;
      const pid = currentProgData.id;
      const serial = currentProgData.serial;
      showToast('Calculating optimal stats allocation...', false);
      try {
        const res = await fetch('/api/player/auto_allocate', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({ id: pid, serial: serial })
        });
        const data = await res.json();
        if (data.saved) {
          showToast(`✓ Auto-allocated! Projected OVR: ${data.overall}`);
          const pRes = await fetch(`/api/player/progression?id=${pid}&serial=${serial}`);
          currentProgData = await pRes.json();
          renderProgressionModal();
          loadPlayers();
        } else {
          showToast(data.error || 'Auto-allocate failed', true);
        }
      } catch (e) {
        showToast('Network error during auto-allocation', true);
      }
    }

    async function resetProgressionCurrent() {
      if (!currentProgData) return;
      const pid = currentProgData.id;
      const serial = currentProgData.serial;
      if (!confirm('Reset all allocated stat progression points for this player?')) return;
      try {
        const res = await fetch('/api/player/reset_progression', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({ id: pid, serial: serial })
        });
        const data = await res.json();
        if (data.saved) {
          showToast('✓ Points reset! Ready for re-allocation.');
          const pRes = await fetch(`/api/player/progression?id=${pid}&serial=${serial}`);
          currentProgData = await pRes.json();
          renderProgressionModal();
          loadPlayers();
        } else {
          showToast(data.error || 'Reset failed', true);
        }
      } catch (e) {
        showToast('Network error during reset', true);
      }
    }

    async function saveManualProgression() {
      if (!currentProgData) return;
      const btn = document.getElementById('btn-save-progression');
      btn.innerText = 'Saving...';
      btn.disabled = true;

      const upgrades = {};
      currentProgData.groups.forEach(g => {
        upgrades[g.group] = g.upgrades;
      });

      try {
        const res = await fetch('/api/player/allocate_stats', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({
            id: currentProgData.id,
            serial: currentProgData.serial,
            upgrades: upgrades
          })
        });
        const data = await res.json();
        if (data.saved) {
          showToast(`✓ Saved! Current OVR: ${data.overall}`);
          closeProgressionModal();
          loadPlayers();
        } else {
          showToast(data.error || 'Failed to save stats', true);
        }
      } catch (e) {
        showToast('Network error saving stats', true);
      } finally {
        btn.innerText = 'Save Progression';
        btn.disabled = false;
      }
    }

    async function batchAutoAllocate() {
      if (!confirm('Auto-allocate stats for ALL 1,698 players in your club to reach max 99-100+ OVR?')) return;
      showToast('Auto-allocating stats for all 1,698 players...', false);
      try {
        const res = await fetch('/api/players/batch_auto_allocate', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'}
        });
        const data = await res.json();
        if (data.saved) {
          showToast(data.message || 'All players auto-allocated to peak OVR!');
          loadPlayers();
          loadStats();
        } else {
          showToast(data.error || 'Batch auto-allocation failed', true);
        }
      } catch (e) {
        showToast('Network error during batch auto-allocation', true);
      }
    }

    let currentSkillsData = null;
    let pickerSlotTarget = 1;

    async function openSkillsModal(player) {
      document.getElementById('skills-pid').value = player.id;
      document.getElementById('skills-serial').value = player.serial;
      document.getElementById('skills-player-name').innerText = player.name || ('Card #' + player.id);
      document.getElementById('skills-player-sub').innerText = `${player.team ? player.team + ' • ' : ''}ID: ${player.id} • Serial: ${player.serial} • Pos: ${player.position || '-'}`;
      document.getElementById('skills-slots-container').innerHTML = '<div style="text-align: center; color: var(--text-muted); padding: 20px;">Loading skills...</div>';
      document.getElementById('skills-modal').classList.add('active');

      try {
        const res = await fetch(`/api/player/skills?id=${player.id}&serial=${player.serial}`);
        currentSkillsData = await res.json();
        renderSkillsModal();
      } catch (e) {
        document.getElementById('skills-slots-container').innerHTML = '<div style="color: var(--accent-red); padding: 20px; text-align: center;">Failed to load player skills</div>';
      }
    }

    function closeSkillsModal() {
      document.getElementById('skills-modal').classList.remove('active');
      currentSkillsData = null;
    }

    function renderSkillsModal() {
      if (!currentSkillsData) return;
      document.getElementById('skills-slot-badge').innerText = `${currentSkillsData.learned_count} / ${currentSkillsData.max_slots} Slots Used`;

      const container = document.getElementById('skills-slots-container');
      container.innerHTML = currentSkillsData.slots.map(s => {
        const isFilled = !s.is_empty;
        return `
          <div class="skill-slot-card">
            <div class="skill-slot-header">
              <span class="skill-slot-num">Slot ${s.slot}</span>
              <div>
                <div class="${isFilled ? 'skill-slot-name' : 'skill-slot-empty'}">${s.name}</div>
                ${isFilled && s.native_name ? `<div style="font-size: 11px; color: var(--text-muted);">${s.native_name}</div>` : ''}
              </div>
            </div>
            <div style="display: flex; gap: 6px;">
              <button class="btn ${isFilled ? 'btn-secondary' : 'btn-primary'} btn-sm" style="padding: 4px 10px; font-size: 11px;" onclick="openSkillPicker(${s.slot})">
                ${isFilled ? '✏️ Change' : '+ Add Skill'}
              </button>
              ${isFilled ? `
                <button class="btn btn-secondary btn-sm" style="padding: 4px 8px; color: var(--accent-red);" title="Remove skill" onclick="deleteSkillFromSlot(${s.slot})">
                  🗑️
                </button>
              ` : ''}
            </div>
          </div>
        `;
      }).join('');
    }

    function openSkillPicker(slotNum) {
      pickerSlotTarget = slotNum;
      document.getElementById('picker-slot-num').innerText = slotNum;
      document.getElementById('picker-search').value = '';
      filterPickerSkills();
      document.getElementById('skill-picker-modal').classList.add('active');
    }

    function closeSkillPicker() {
      document.getElementById('skill-picker-modal').classList.remove('active');
    }

    function filterPickerSkills() {
      if (!currentSkillsData || !currentSkillsData.catalog) return;
      const q = document.getElementById('picker-search').value.toLowerCase().trim();
      const listContainer = document.getElementById('picker-skills-list');

      const curSlot = currentSkillsData.slots.find(s => s.slot === pickerSlotTarget);
      const filtered = currentSkillsData.catalog.filter(c => {
        if (!c.eligible && c.id !== (curSlot ? curSlot.skill_id : -1)) return false;
        if (!q) return true;
        return c.display_name.toLowerCase().includes(q) ||
               c.native_name.toLowerCase().includes(q) ||
               (c.category && c.category.toLowerCase().includes(q));
      });

      if (filtered.length === 0) {
        listContainer.innerHTML = '<div style="color: var(--text-muted); text-align: center; padding: 20px;">No available skills match.</div>';
        return;
      }

      listContainer.innerHTML = filtered.map(c => `
        <div class="picker-skill-row" onclick="selectSkillForSlot(${c.id})">
          <div>
            <div style="font-weight: 700; color: #fff; font-size: 13px;">${c.display_name}</div>
            <div style="font-size: 11px; color: var(--text-muted);">${c.native_name} • ${c.category || 'SKILL'}</div>
          </div>
          <span class="badge ${c.special ? 'badge-gold' : 'badge-primary'}">${c.special ? 'SPECIAL' : 'STANDARD'}</span>
        </div>
      `).join('');
    }

    async function selectSkillForSlot(skillId) {
      if (!currentSkillsData) return;
      const pid = currentSkillsData.id;
      const serial = currentSkillsData.serial;
      closeSkillPicker();
      showToast(`Training skill for Slot ${pickerSlotTarget}...`, false);

      try {
        const res = await fetch('/api/player/set_skill', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({
            id: pid,
            serial: serial,
            slot: pickerSlotTarget,
            skill: skillId
          })
        });
        const data = await res.json();
        if (data.saved) {
          showToast(`✓ Skill added to Slot ${pickerSlotTarget}!`);
          const sRes = await fetch(`/api/player/skills?id=${pid}&serial=${serial}`);
          currentSkillsData = await sRes.json();
          renderSkillsModal();
          loadPlayers();
        } else {
          showToast(data.error || 'Failed to train skill', true);
        }
      } catch (e) {
        showToast('Network error training skill', true);
      }
    }

    async function deleteSkillFromSlot(slotNum) {
      if (!currentSkillsData) return;
      const pid = currentSkillsData.id;
      const serial = currentSkillsData.serial;
      if (!confirm(`Remove skill from Slot ${slotNum}?`)) return;

      try {
        const res = await fetch('/api/player/delete_skill', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({
            id: pid,
            serial: serial,
            slot: slotNum
          })
        });
        const data = await res.json();
        if (data.saved) {
          showToast(`✓ Skill removed from Slot ${slotNum}`);
          const sRes = await fetch(`/api/player/skills?id=${pid}&serial=${serial}`);
          currentSkillsData = await sRes.json();
          renderSkillsModal();
          loadPlayers();
        } else {
          showToast(data.error || 'Failed to remove skill', true);
        }
      } catch (e) {
        showToast('Network error removing skill', true);
      }
    }

    async function applySkillPreset(role) {
      if (!currentSkillsData) return;
      const presets = {
        'FW': [1, 10, 18, 17, 29, 32, 33, 71, 72, 55],
        'MF': [1, 10, 32, 33, 35, 17, 23, 58, 59, 71],
        'DF': [56, 58, 59, 60, 61, 62, 64, 65, 72, 32]
      };
      const desired = presets[role] || presets['FW'];
      const eligible = currentSkillsData.catalog.filter(c => c.eligible).map(c => c.id);
      const toApply = desired.filter(id => eligible.includes(id)).slice(0, 10);

      if (toApply.length === 0) {
        showToast('Player already possesses all preset skills!', true);
        return;
      }

      showToast(`Applying ${toApply.length} meta skills for ${role}...`, false);
      try {
        const res = await fetch('/api/player/save_skills', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({
            id: currentSkillsData.id,
            serial: currentSkillsData.serial,
            skills: toApply
          })
        });
        const data = await res.json();
        if (data.saved) {
          showToast(`✓ Applied ${toApply.length} meta skills!`);
          const sRes = await fetch(`/api/player/skills?id=${currentSkillsData.id}&serial=${currentSkillsData.serial}`);
          currentSkillsData = await sRes.json();
          renderSkillsModal();
          loadPlayers();
        } else {
          showToast(data.error || 'Failed to apply preset', true);
        }
      } catch (e) {
        showToast('Network error applying skills', true);
      }
    }

    async function clearAllSkills() {
      if (!currentSkillsData) return;
      if (!confirm('Clear all additional skills for this player?')) return;
      try {
        const res = await fetch('/api/player/save_skills', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({
            id: currentSkillsData.id,
            serial: currentSkillsData.serial,
            skills: []
          })
        });
        const data = await res.json();
        if (data.saved) {
          showToast('✓ All extra skills cleared.');
          const sRes = await fetch(`/api/player/skills?id=${currentSkillsData.id}&serial=${currentSkillsData.serial}`);
          currentSkillsData = await sRes.json();
          renderSkillsModal();
          loadPlayers();
        }
      } catch (e) {
        showToast('Network error clearing skills', true);
      }
    }

    async function loadStats() {
      const res = await fetch('/api/stats');
      const data = await res.json();
      document.getElementById('val-gp').innerText = Number(data.gp).toLocaleString() + ' GP';
      document.getElementById('val-coins-sub').innerText = Number(data.coins).toLocaleString() + ' Coins';
      document.getElementById('val-players').innerText = Number(data.players).toLocaleString() + ' Cards';
      document.getElementById('val-coaches').innerText = Number(data.coaches).toLocaleString();
      if (data.division) {
        document.getElementById('val-division').innerText = 'Division ' + data.division;
        document.getElementById('val-rating').innerText = data.points ? (Number(data.points).toLocaleString() + ' Rating (' + data.level + ')') : ('COM: ' + data.level);
        document.getElementById('acc-division').value = data.division;
      }
      document.getElementById('acc-gp').value = data.gp;
      document.getElementById('acc-coins').value = data.coins;
      document.getElementById('acc-username').value = data.user_name || 'Offline Player';
    }

    function applyPreset(val) {
      if (val === 'efootxi') {
        document.getElementById('acc-username').value = 'efootxi';
        document.getElementById('acc-gp').value = '99999';
        document.getElementById('acc-coins').value = '99999';
        document.getElementById('acc-division').value = '2';
      } else if (val === 'pro') {
        document.getElementById('acc-username').value = 'Pro Master';
        document.getElementById('acc-gp').value = '1000000';
        document.getElementById('acc-coins').value = '1000000';
        document.getElementById('acc-division').value = '1';
      } else if (val === 'dream') {
        document.getElementById('acc-username').value = 'Dream Team';
        document.getElementById('acc-gp').value = '999999';
        document.getElementById('acc-coins').value = '999999';
        document.getElementById('acc-division').value = '3';
      }
    }

    async function saveAccount() {
      const status = document.getElementById('save-status');
      status.innerText = 'Saving...';
      const body = {
        gp: document.getElementById('acc-gp').value,
        coins: document.getElementById('acc-coins').value,
        user_name: document.getElementById('acc-username').value,
        division: document.getElementById('acc-division').value
      };
      const res = await fetch('/api/account', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(body)
      });
      const data = await res.json();
      if (data.ok) {
        status.innerText = '✓ Tersimpan! Langsung buka game / ketuk layar login untuk mulai main.'; showToast('✓ User profil tersimpan! Silakan masuk ke game.');
        loadStats();
        setTimeout(() => { status.innerText = ''; }, 3000);
      } else {
        status.innerText = 'Error saving';
      }
    }

    // Initialize Dashboard
    loadStats();
    loadPlaystyles().then(() => {
      loadPlayers();
    });
  </script>
</body>
</html>
"""


class GatewayHandler(http.server.BaseHTTPRequestHandler):
    def get_logic(self):
        global _STUDIO_LOGIC
        if _STUDIO_LOGIC is None:
            c = get_conn()
            db_p = DB_PATH if DB_PATH.exists() else store.DB
            _STUDIO_LOGIC = gate_logic.GateLogic(corpus={}, conn=c, db=db_p)
        return _STUDIO_LOGIC
    def log_message(self, format, *args):
        # Format clean console logs
        sys.stdout.write("[%s] %s - %s\n" % (self.log_date_time_string(), self.address_string(), format % args))
        sys.stdout.flush()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        # 1. Dashboard Web UI
        if path in ("/", "/dashboard", "/index.html"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(HTML_DASHBOARD.encode("utf-8"))
            return

        # 2. API: Stats
        if path == "/api/stats":
            gp = int(store.get_meta(get_conn(), "gp", "99999"))
            coins = int(store.get_meta(get_conn(), "coin", "99999"))
            user = store.get_meta(get_conn(), "user_name", "Offline Player")
            players_count = get_conn().execute("SELECT count(*) FROM gameplayers").fetchone()[0]
            coaches_count = get_conn().execute("SELECT count(*) FROM coaches").fetchone()[0]
            div_s = ai_division.state(get_conn())
            cur_div = div_s.get("division", 2)
            self.send_json(dict(
                gp=gp, coins=coins, user_name=user, players=players_count, coaches=coaches_count,
                division=cur_div, points=div_s.get("points", 1400),
                level=ai_division.LEVELS.get(cur_div, "HARDEST")
            ))
            return

        # 3. API: Playstyles catalog
        if path == "/api/playstyles":
            res = efootxi_panel.handle(get_conn(), "playstyles", {})
            self.send_json(res.get("playstyles", []))
            return

        # 4. API: Skills
        if path == "/api/skills":
            skills = player_skills.catalog()
            self.send_json(skills)
            return

        # 5. API: Players List (Paginated / Filtered)
        if path == "/api/players":
            qs = urllib.parse.parse_qs(parsed.query)
            query = qs.get("q", [""])[0]
            pos = qs.get("pos", [""])[0]
            offset = int(qs.get("offset", [0])[0])
            limit_param = qs.get("limit", ["48"])[0]
            limit = 2000 if str(limit_param).lower() == "all" else int(limit_param)
            panel_res = efootxi_panel.handle(get_conn(), "players", {"query": query, "pos": pos, "offset": offset, "limit": limit})
            self.send_json(panel_res)
            return

        # 6. API: Single Player Detail
        if path == "/api/player":
            qs = urllib.parse.parse_qs(parsed.query)
            pid = int(qs.get("id", [0])[0])
            serial = int(qs.get("serial", [0])[0])
            panel_res = efootxi_panel.handle(get_conn(), "player", {"id": pid, "serial": serial})
            self.send_json(panel_res)
            return

        # 6b. API: Player Progression
        if path == "/api/player/progression":
            qs = urllib.parse.parse_qs(parsed.query)
            pid = int(qs.get("id", [0])[0])
            serial = int(qs.get("serial", [0])[0])
            panel_res = efootxi_panel.handle(get_conn(), "get_progression", {"id": pid, "serial": serial})
            self.send_json(panel_res)
            return

        # 6c. API: Player Skills
        if path == "/api/player/skills":
            qs = urllib.parse.parse_qs(parsed.query)
            pid = int(qs.get("id", [0])[0])
            serial = int(qs.get("serial", [0])[0])
            panel_res = efootxi_panel.handle(get_conn(), "get_player_skills", {"id": pid, "serial": serial})
            self.send_json(panel_res)
            return

        # 7. Live-Data Static Asset Streaming (/livedata/...)
        if path.startswith("/livedata/"):
            rel_name = path.replace("/livedata/", "").split("?")[0]
            file_path = LIVEDATA_DIR / rel_name
            if file_path.is_file():
                self.send_response(200)
                if rel_name.endswith(".jpg") or rel_name.endswith(".jpeg"):
                    self.send_header("Content-Type", "image/jpeg")
                elif rel_name.endswith(".cpk"):
                    self.send_header("Content-Type", "application/octet-stream")
                else:
                    self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(file_path.stat().st_size))
                self.end_headers()
                with open(file_path, "rb") as f:
                    while chunk := f.read(65536):
                        self.wfile.write(chunk)
                return
            else:
                self.send_error(404, "Asset file not found in livedata")
                return

        self.send_error(404, "Endpoint not found")

    do_HEAD = do_GET

    def do_POST(self):
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length)

        # 1. API: Account Update from Web UI
        if self.path == "/api/account":
            try:
                data = json.loads(body.decode("utf-8"))
                if "gp" in data:
                    store.set_meta(get_conn(), "gp", str(int(data["gp"])))
                if "coins" in data:
                    store.set_meta(get_conn(), "coin", str(int(data["coins"])))
                if "user_name" in data and data["user_name"].strip():
                    store.set_meta(get_conn(), "user_name", data["user_name"].strip())
                if "division" in data:
                    ai_division.set_division(get_conn(), int(data["division"]))
                self.send_json(dict(ok=True))
            except Exception as e:
                self.send_json(dict(ok=False, error=str(e)), status=400)
            return

        # 2. API: Edit Player (Playstyle, Max Level, Instant Max)
        if self.path == "/api/player/edit":
            try:
                data = json.loads(body.decode("utf-8"))
                res = efootxi_panel.handle(get_conn(), "edit_player", data)
                self.send_json(res)
            except Exception as e:
                self.send_json(dict(saved=False, error=str(e)), status=400)
            return

        # 3. API: Batch Max Level for all players
        if self.path == "/api/players/max_all":
            try:
                data = json.loads(body.decode("utf-8")) if body else {}
                res = efootxi_panel.handle(get_conn(), "batch_max_level", data)
                self.send_json(res)
            except Exception as e:
                self.send_json(dict(saved=False, error=str(e)), status=400)
            return

        # 3b. API: Auto-Allocate Single Player
        if self.path == "/api/player/auto_allocate":
            try:
                data = json.loads(body.decode("utf-8"))
                res = efootxi_panel.handle(get_conn(), "auto_allocate", data)
                self.send_json(res)
            except Exception as e:
                self.send_json(dict(saved=False, error=str(e)), status=400)
            return

        # 3c. API: Allocate Stats Single Player
        if self.path == "/api/player/allocate_stats":
            try:
                data = json.loads(body.decode("utf-8"))
                res = efootxi_panel.handle(get_conn(), "allocate_stats", data)
                self.send_json(res)
            except Exception as e:
                self.send_json(dict(saved=False, error=str(e)), status=400)
            return

        # 3d. API: Reset Progression Single Player
        if self.path == "/api/player/reset_progression":
            try:
                data = json.loads(body.decode("utf-8"))
                res = efootxi_panel.handle(get_conn(), "reset_progression", data)
                self.send_json(res)
            except Exception as e:
                self.send_json(dict(saved=False, error=str(e)), status=400)
            return

        # 3e. API: Batch Auto-Allocate All Players
        if self.path == "/api/players/batch_auto_allocate":
            try:
                res = efootxi_panel.handle(get_conn(), "batch_auto_allocate", {})
                self.send_json(res)
            except Exception as e:
                self.send_json(dict(saved=False, error=str(e)), status=400)
            return

        # 3f. API: Set Player Skill
        if self.path == "/api/player/set_skill":
            try:
                data = json.loads(body.decode("utf-8"))
                res = efootxi_panel.handle(get_conn(), "set_skill", data)
                self.send_json(res)
            except Exception as e:
                self.send_json(dict(saved=False, error=str(e)), status=400)
            return

        # 3g. API: Delete Player Skill
        if self.path == "/api/player/delete_skill":
            try:
                data = json.loads(body.decode("utf-8"))
                res = efootxi_panel.handle(get_conn(), "delete_skill", data)
                self.send_json(res)
            except Exception as e:
                self.send_json(dict(saved=False, error=str(e)), status=400)
            return

        # 3h. API: Save Player Skills List
        if self.path == "/api/player/save_skills":
            try:
                data = json.loads(body.decode("utf-8"))
                res = efootxi_panel.handle(get_conn(), "set_player_skills", data)
                self.send_json(res)
            except Exception as e:
                self.send_json(dict(saved=False, error=str(e)), status=400)
            return

        # 4. Game Client Packet Handling (Encrypted AES-256 + msgpack)
        try:
            req = pes_msg.decode_request(body)
            mid = req.get("msgid", "UNKNOWN")
            print(f"[GAME PACKET] Received: {mid}")
            resp = (self.get_logic().handle(mid, req) if self.get_logic() else {})
            encoded = pes_msg.encode_response(resp)
            self.send_response(200)
            self.send_header("pes-custom-encrypt", "AES256")
            self.send_header("Content-Type", "application/x-www-form-urlencoded")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)
            print(f"[GAME PACKET] Responded: {mid} ({len(encoded)} bytes)")
        except Exception as exc:
            print(f"[GAME PACKET ERROR] {exc}")
            self.send_error(500, f"Gateway Packet Error: {exc}")

    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)


_EMBEDDED_SERVER = None
_EMBEDDED_THREAD = None

def start_embedded(conn=None, port=8080):
    """Start Web Studio background daemon thread inside Android APK or Python process."""
    global _EMBEDDED_SERVER, _EMBEDDED_THREAD
    if _EMBEDDED_SERVER is not None:
        return _EMBEDDED_SERVER

    if conn is not None:
        set_conn(conn)

    for p in [port, 8088, 8090, 8888]:
        try:
            socketserver.TCPServer.allow_reuse_address = True
            httpd = socketserver.ThreadingTCPServer(("0.0.0.0", p), GatewayHandler)
            _EMBEDDED_SERVER = httpd
            _EMBEDDED_THREAD = threading.Thread(
                target=httpd.serve_forever, daemon=True, name="EfootxiWebStudioThread"
            )
            _EMBEDDED_THREAD.start()
            print("=" * 60)
            print(f"[WebStudio] Embedded Studio running inside app process!")
            print(f"  • Phone browser access: http://localhost:{p} or http://127.0.0.1:{p}")
            print(f"  • LAN / PC Wi-Fi access: http://0.0.0.0:{p}")
            print("=" * 60)
            return httpd
        except OSError as e:
            print(f"[WebStudio] Port {p} busy ({e}), trying next...")
            continue

    print("[WebStudio] Warning: Could not bind embedded Web Studio server.")
    return None

def run_standalone(host="0.0.0.0", port=8080):
    server_address = (host, port)
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.ThreadingTCPServer(server_address, GatewayHandler) as httpd:
        print("=" * 60)
        print(f"  eFOOTXI OFFLINE GATEWAY & STUDIO RUNNING")
        print(f"  • Local Dashboard:  http://localhost:{port}")
        print(f"  • Network Listen:   http://{host}:{port}")
        print(f"  • Live-Data Stream: http://{host}:{port}/livedata/")
        print("=" * 60)
        print("Press Ctrl+C to stop the server.\n")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nShutting down server...")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="efootxi Gateway Server")
    parser.add_argument("--host", default="0.0.0.0", help="Listen host (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8080, help="Listen port (default: 8080)")
    args = parser.parse_args()
    run_standalone(args.host, args.port)
