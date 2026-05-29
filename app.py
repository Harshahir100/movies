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

CATEGORIES_TABLES = ['movies', 'movie_magnets', 'webseries', 'series_magnets']

# ================= STRUCTURAL DATABASE SETUP =================
def init_database():
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("PRAGMA foreign_keys = ON;")
    
    # 1. MOVIES MAIN TABLE
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS movies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL UNIQUE,
            category TEXT DEFAULT 'hollywood',
            year TEXT DEFAULT 'N/A',
            rating TEXT DEFAULT 'N/A',
            genres TEXT DEFAULT 'N/A',
            summary TEXT DEFAULT 'N/A',
            screenshots TEXT DEFAULT '[]',
            is_favorite INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # 2. MOVIE MAGNETS TABLE
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS movie_magnets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            movie_id INTEGER NOT NULL,
            quality TEXT NOT NULL,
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
            category TEXT DEFAULT 'hollywood',
            year TEXT DEFAULT 'N/A',
            rating TEXT DEFAULT 'N/A',
            genres TEXT DEFAULT 'N/A',
            summary TEXT DEFAULT 'N/A',
            screenshots TEXT DEFAULT '[]',
            is_favorite INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # 4. SERIES MAGNETS TABLE
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS series_magnets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            series_id INTEGER NOT NULL,
            season_number INTEGER NOT NULL,
            episode_number INTEGER,          
            quality TEXT NOT NULL,           
            magnet_link TEXT NOT NULL UNIQUE,
            size TEXT DEFAULT 'N/A',
            seeds INTEGER DEFAULT 0,
            leeches INTEGER DEFAULT 0,
            source TEXT DEFAULT 'Unknown',
            FOREIGN KEY (series_id) REFERENCES webseries (id) ON DELETE CASCADE
        )
    ''')
    
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_movie_links ON movie_magnets(movie_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_series_links ON series_magnets(series_id, season_number, episode_number)')
    conn.commit()
    conn.close()
    print("🚀 Naya Normalized Tree-Database Structure: ONLINE & ACTIVE")

def clean_movie_title(title):
    """Movie ke title me se faltu data hatakar absolute base name nikalta hai"""
    name = title.replace('.', ' ')
    # Scraping strings aur configurations patterns ko remove karna
    name = re.split(r'\(?\d{4}\)?|1080p|720p|480p|2160p|4k|hdts|webrip|bluray|hdtv|x264|x265|hevc|dd5\s*\.\s*1', name, flags=re.IGNORECASE)[0]
    name = re.split(r'\[Org|Hindi|Dual|Dubbed|Multi', name, flags=re.IGNORECASE)[0]
    return name.strip(" -_")

def extract_clean_quality(title):
    title_upper = title.upper()
    if '2160P' in title_upper or '4K' in title_upper: return '4K UltraHD'
    elif '1080P' in title_upper: return '1080p FullHD'
    elif '720P' in title_upper: return '720p HD'
    elif '480P' in title_upper: return '480p SD'
    return "1080p WEB-DL"

# ================= BULLETPROOF DETAIL-PAGE PARSER =================
def parse_torrent_detail_page(detail_url, headers):
    meta = {
        "year": "N/A", "rating": "N/A", "genres": "N/A", "summary": "N/A", 
        "screenshots": "[]", "magnet": None, "size": "N/A", "seeds": 0, "leeches": 0
    }
    try:
        res = requests.get(detail_url, headers=headers, timeout=8)
        if res.status_code != 200 or "cloudflare" in res.text.lower(): return meta
        
        soup = BeautifulSoup(res.text, 'html.parser')
        text_content = soup.get_text()
        
        mag_match = re.search(r'href="(magnet:\?[^"]+)"', res.text)
        if mag_match: meta["magnet"] = mag_match.group(1)
        else:
            mag_anchor = soup.find('a', href=re.compile(r'^magnet:\?'))
            if mag_anchor: meta["magnet"] = mag_anchor['href']

        for td in soup.find_all('td'):
            td_text = td.get_text().strip()
            sibling = td.find_next_sibling('td')
            if not sibling: continue
            sibling_text = sibling.get_text().strip()
            
            if "Size:" in td_text: meta["size"] = sibling_text
            elif "Rating:" in td_text: meta["rating"] = sibling_text.split('/')[0].strip()
            elif "Genres:" in td_text or "Genre:" in td_text: meta["genres"] = sibling_text
            elif "Year:" in td_text: meta["year"] = sibling_text
            elif "Summary:" in td_text or "Summery:" in td_text: meta["summary"] = sibling_text
            elif "Peers:" in td_text:
                seed_match = re.search(r'Seeders\s*:\s*(\d+)', sibling_text, re.IGNORECASE)
                leech_match = re.search(r'Leechers\s*:\s*(\d+)', sibling_text, re.IGNORECASE)
                if seed_match: meta["seeds"] = int(seed_match.group(1))
                if leech_match: meta["leeches"] = int(leech_match.group(1))

        # Fallback agar elements update layout me badal gaye hon
        if meta["size"] == "N/A":
            size_match = re.search(r'(\d+(?:\.\d+)?\s*(?:GB|MB|TB))', text_content, re.IGNORECASE)
            if size_match: meta["size"] = size_match.group(1)

        screenshot_urls = []
        for img in soup.find_all('img'):
            src = img.get('src', '')
            if not src: continue
            if any(x in src.lower() for x in ['/uploads/', 'screenshot', 'imgbox', 'imagebam', 'pixhost', 'postimg', 'samples']):
                full_img_url = urljoin(detail_url, src)
                if full_img_url not in screenshot_urls: screenshot_urls.append(full_img_url)
                    
        meta["screenshots"] = json.dumps(screenshot_urls[:4])
    except: pass
    return meta

# ================= CORE ENGINE TUNNEL LAYER =================
def execute_single_scrape_round(search_term, force_hindi_check=False, internal_scan_fallback=False):
    rarbg_mirrors = ["https://www2.rarbggo.to/", "https://www.rarbgproxy.to/", "https://www.proxyrarbg.to/"]
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8'
    }
    round_results = []
    
    for base_url in rarbg_mirrors:
        try:
            search_url = f"{base_url}/search/?search={search_term.replace(' ', '%20')}"
            res = requests.get(search_url, headers=headers, timeout=8)
            if res.status_code != 200 or "cloudflare" in res.text.lower(): continue
            
            soup = BeautifulSoup(res.text, 'html.parser')
            rows = soup.find_all('tr', class_=re.compile(r'lista2|lista|row'))
            if not rows:
                rows = [a.find_parent('tr') for a in soup.find_all('a', href=re.compile(r'/torrent/')) if a.find_parent('tr')]
            if not rows: continue
            
            seen_magnets = set()
            for row in rows[:12]: 
                cols = row.find_all('td')
                if len(cols) >= 2:
                    link_tag = row.find('a', href=re.compile(r'/torrent/'))
                    if link_tag:
                        t_title = link_tag.text.strip()
                        if not t_title: continue
                        
                        is_hindi_packet = any(x in t_title.lower() for x in ['hindi', 'dual', 'dubbed', 'multi'])
                        if force_hindi_check and not internal_scan_fallback and not is_hindi_packet: continue
                        if internal_scan_fallback and not is_hindi_packet: continue
                            
                        full_detail_url = urljoin(base_url, link_tag['href'])
                        meta_details = parse_torrent_detail_page(full_detail_url, headers)
                        mag_url = meta_details.get("magnet") or (re.search(r'href="(magnet:\?[^"]+)"', str(row)).group(1) if re.search(r'href="(magnet:\?[^"]+)"', str(row)) else None)

                        if mag_url and mag_url not in seen_magnets:
                            seen_magnets.add(mag_url)
                            size = meta_details.get("size", "N/A")
                            seeds = meta_details.get("seeds", 0)
                            leeches = meta_details.get("leeches", 0)
                            
                            try:
                                if size == "N/A" and len(cols) >= 4: size = cols[3].text.strip()
                                if seeds == 0 and len(cols) >= 6:
                                    seeds = int(cols[4].text.strip()) if cols[4].text.strip().isdigit() else 0
                                    leeches = int(cols[5].text.strip()) if cols[5].text.strip().isdigit() else 0
                            except: pass
                            
                            round_results.append({
                                "title": t_title, "magnet": mag_url, "source": "ProxyRARBG",
                                "seeds": seeds, "leeches": leeches, "size": size, 
                                "quality": extract_clean_quality(t_title),
                                "year": meta_details["year"], "rating": meta_details["rating"],
                                "genres": meta_details["genres"], "summary": meta_details["summary"],
                                "screenshots": meta_details["screenshots"]
                            })
            if round_results: return round_results
        except: continue
    return round_results

def master_torrent_scraper(query):
    base_query = query.lower().replace('hindi', '').replace('dubbed', '').replace('dual', '').strip()
    final_results = []
    
    # Phase 1: Hindi Context Search
    hindi_variants = [f"{base_query} Hindi", f"{base_query} Dual Audio"]
    for variant in hindi_variants:
        scraped_stuff = execute_single_scrape_round(variant, force_hindi_check=True)
        for item in scraped_stuff:
            if not any(r['magnet'] == item['magnet'] for r in final_results): final_results.append(item)
                
    # Phase 2: Fallback Tracing
    if not final_results:
        broad_hindi_matches = execute_single_scrape_round(base_query, force_hindi_check=False, internal_scan_fallback=True)
        for item in broad_hindi_matches:
            if not any(r['magnet'] == item['magnet'] for r in final_results): final_results.append(item)
                
    # Phase 3: Raw Fallback 
    if not final_results:
        english_results = execute_single_scrape_round(base_query, force_hindi_check=False, internal_scan_fallback=False)
        for item in english_results:
            if not any(r['magnet'] == item['magnet'] for r in final_results): final_results.append(item)
                
    return final_results

# ================= CORE APPLICATION PIPELINE ROUTES =================
@app.route('/')
def home():
    return render_template('index.html')

@app.route('/api/search', methods=['GET'])
def web_search_route():
    query = request.args.get('q', '').strip()
    if not query: return jsonify({"error": "Empty query"}), 400
    scraped_data = master_torrent_scraper(query)
    return jsonify({"results": scraped_data})

@app.route('/api/store', methods=['POST'])
def store_stream_to_db():
    data = request.get_json() or {}
    title = data.get('title', '')
    magnet = data.get('magnet', '')
    quality = data.get('quality') or extract_clean_quality(title)
    
    if not title or not magnet:
        return jsonify({"success": False, "error": "Missing essentials"}), 400

    title_lower = title.lower()
    is_series = any(x in title_lower for x in ['s0', 'season', 'episodes', 'complete', 'pack', 'e0', 'series', 'mirzapur'])

    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    cursor.execute("PRAGMA foreign_keys = ON;")

    try:
        if not is_series:
            # === SMART MOVIES STORAGE LOGIC ===
            clean_title_str = clean_movie_title(title)
            
            # Agar movie table me fields 'N/A' thi pehle entry par, toh use original meta data se bharo
            cursor.execute('''
                INSERT INTO movies (title, category, year, rating, genres, summary, screenshots)
                VALUES (?, 'bollywood', ?, ?, ?, ?, ?)
                ON CONFLICT(title) DO UPDATE SET
                    year = CASE WHEN year = 'N/A' THEN excluded.year ELSE year END,
                    rating = CASE WHEN rating = 'N/A' THEN excluded.rating ELSE rating END,
                    genres = CASE WHEN genres = 'N/A' THEN excluded.genres ELSE genres END,
                    summary = CASE WHEN summary = 'N/A' THEN excluded.summary ELSE summary END,
                    screenshots = CASE WHEN screenshots = '[]' THEN excluded.screenshots ELSE screenshots END
            ''', (clean_title_str, data.get('year', 'N/A'), data.get('rating', 'N/A'), data.get('genres', 'N/A'), data.get('summary', 'N/A'), data.get('screenshots', '[]')))
            
            # Purani ya naye created movie ki master ID fetch karein
            cursor.execute('SELECT id FROM movies WHERE title = ?', (clean_title_str,))
            movie_id = cursor.fetchone()[0]
            
            # Naya resolution row attach karein same movie_id ke sath
            cursor.execute('''
                INSERT INTO movie_magnets (movie_id, quality, magnet_link, size, seeds, leeches, source)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (movie_id, quality, magnet, data.get('size', 'N/A'), int(data.get('seeds', 0)), int(data.get('leeches', 0)), data.get('source', 'ProxyRARBG')))
            
            target_type = f"Movie Linked: {clean_title_str} ({quality})"

        else:
            # === SMART WEBSERIES STORAGE LOGIC ===
            clean_series_title = re.split(r's\d+|season|episode|e\d+', title_lower)[0].strip(" -_").title()
            season_match = re.search(r'(?:s|season\s*)(\d+)', title_lower)
            episode_match = re.search(r'(?:e|episode\s*)(\d+)', title_lower)
            
            season_num = int(season_match.group(1)) if season_match else 1
            ep_num = int(episode_match.group(1)) if episode_match else None
            if "complete" in title_lower or "pack" in title_lower: ep_num = None

            cursor.execute('''
                INSERT INTO webseries (title, category, year, rating, genres, summary, screenshots)
                VALUES (?, 'bollywood', ?, ?, ?, ?, ?)
                ON CONFLICT(title) DO UPDATE SET
                    year = CASE WHEN year = 'N/A' THEN excluded.year ELSE year END,
                    rating = CASE WHEN rating = 'N/A' THEN excluded.rating ELSE rating END,
                    genres = CASE WHEN genres = 'N/A' THEN excluded.genres ELSE genres END,
                    summary = CASE WHEN summary = 'N/A' THEN excluded.summary ELSE summary END
            ''', (clean_series_title, data.get('year', 'N/A'), data.get('rating', 'N/A'), data.get('genres', 'N/A'), data.get('summary', 'N/A'), data.get('screenshots', '[]')))
            
            cursor.execute('SELECT id FROM webseries WHERE title = ?', (clean_series_title,))
            series_id = cursor.fetchone()[0]
            
            cursor.execute('''
                INSERT INTO series_magnets (series_id, season_number, episode_number, quality, magnet_link, size, seeds, leeches, source)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (series_id, season_num, ep_num, quality, magnet, data.get('size', 'N/A'), int(data.get('seeds', 0)), int(data.get('leeches', 0)), data.get('source', 'ProxyRARBG')))
            
            target_type = f"WebSeries Linked: {clean_series_title} (S{season_num})"

        conn.commit()
        return jsonify({"success": True, "message": target_type})
    except sqlite3.IntegrityError:
        return jsonify({"success": False, "error": "This file resolution node already exists!"})
    finally:
        conn.close()

init_database()

if __name__ == '__main__':
    app.run(debug=True, port=5000)