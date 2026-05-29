# -*- coding: utf-8 -*-
from flask import Flask, render_template, request, jsonify
import requests
from bs4 import BeautifulSoup
import time
import re
import sqlite3
from urllib.parse import urljoin
import json

app = Flask(__name__)

# ================= CONFIGURATION =================
DATABASE_PATH = 'torrents.db'
OMDB_API_KEY = "5fe34cbe" 

# Naya structured table matrix list (Kyunki ab relational setup hai)
CATEGORIES_TABLES = ['movies', 'movie_magnets', 'webseries', 'series_magnets']

# ================= STRUCTURAL DATABASE SETUP =================
def init_database():
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    
    # Enable Foreign Key enforcement in SQLite
    cursor.execute("PRAGMA foreign_keys = ON;")
    
    # 1. MOVIES MAIN TABLE
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS movies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL UNIQUE,
            category TEXT DEFAULT 'hollywood', -- hollywood, bollywood, kdrama, south
            year TEXT DEFAULT 'N/A',
            rating TEXT DEFAULT 'N/A',
            genres TEXT DEFAULT 'N/A',
            summary TEXT DEFAULT 'N/A',
            screenshots TEXT DEFAULT '[]',
            is_favorite INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # 2. MOVIE MAGNETS TABLE (Resolutions Link Tree)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS movie_magnets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            movie_id INTEGER NOT NULL,
            quality TEXT NOT NULL, -- 480p, 720p, 1080p, 4K UltraHD
            magnet_link TEXT NOT NULL UNIQUE,
            size TEXT DEFAULT 'N/A',
            seeds INTEGER DEFAULT 0,
            leeches INTEGER DEFAULT 0,
            source TEXT DEFAULT 'Unknown',
            FOREIGN KEY (movie_id) REFERENCES movies (id) ON DELETE CASCADE
        )
    ''')

    # 3. WEBSERIES MAIN TABLE
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS webseries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL UNIQUE,
            category TEXT DEFAULT 'hollywood', -- hollywood, bollywood, kdrama, south
            year TEXT DEFAULT 'N/A',
            rating TEXT DEFAULT 'N/A',
            genres TEXT DEFAULT 'N/A',
            summary TEXT DEFAULT 'N/A',
            screenshots TEXT DEFAULT '[]',
            is_favorite INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # 4. SERIES MAGNETS TABLE (Handles Full Seasons & Episodes with Quality Matrix)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS series_magnets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            series_id INTEGER NOT NULL,
            season_number INTEGER NOT NULL, -- Season 1, Season 2 etc.
            episode_number INTEGER,          -- NULL matlab 'Full Season Pack', Number (1,2) matlab single episode
            quality TEXT NOT NULL,           -- 480p, 720p, 1080p, 4K UltraHD
            magnet_link TEXT NOT NULL UNIQUE,
            size TEXT DEFAULT 'N/A',
            seeds INTEGER DEFAULT 0,
            leeches INTEGER DEFAULT 0,
            source TEXT DEFAULT 'Unknown',
            FOREIGN KEY (series_id) REFERENCES webseries (id) ON DELETE CASCADE
        )
    ''')
    
    # Performance Optimization ke liye Indexes create karna
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_movie_links ON movie_magnets(movie_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_series_links ON series_magnets(series_id, season_number, episode_number)')
    
    conn.commit()
    conn.close()
    print("🚀 Naya Normalized Tree-Database Structure: ONLINE & ACTIVE")

# App startup par initialize karein
init_database()