"""
Ez Writer - AI Article Generator
Flask web application for generating AI-powered articles

MODULAR ARCHITECTURE:
====================
app.py (THIS FILE) - Main Flask application
  - Flask app setup and routes
  - Configuration management
  - History management
  - AI content generation
  - Logging system

product_roundup.py - Product Roundup Article Generator Module
  - Amazon product scraping
  - Article generation with AI
  - Image processing and downloads
  - WordPress posting and media uploads
  
FUTURE MODULES (To be added):
- info_article.py - Info Article Generator
- listicle.py - General Listicle Generator
- review.py - Product Review Generator
"""

import sys
import os
import json
import threading
import time
import re
import random
import subprocess
import hashlib
import base64
import io
from datetime import datetime, timedelta
from flask import Flask, render_template, request, jsonify, send_from_directory, session, has_request_context
from flask_socketio import SocketIO, emit  # type: ignore
import requests
from requests.auth import HTTPBasicAuth
from bs4 import BeautifulSoup
from googleapiclient.discovery import build
from google.oauth2 import service_account
from ddgs import DDGS

# Decryption for secured components
def _0x8f2(s, k="ez_shield_v2_2026"):
    try:
        s = s[::-1]
        x = base64.b64decode(s).decode()
        return "".join(chr(ord(c) ^ ord(k[i % len(k)])) for i, c in enumerate(x))
    except:
        return s

# Secured Configuration
_SEC_S_ID = "=8mHN0RURgTF1wye2hEfcskHLszMsAQPL0zOBQUfXtmbFRBahgBLY1VKe8EV"

# Add current directory to path for module imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Local helper modules
import readability
import internal_linking
import nextjs_publisher

# --- Activation System Helpers ---
def get_hwid():
    """Get unique hardware ID (BIOS UUID)"""
    try:
        cmd = 'powershell "Get-CimInstance -Class Win32_ComputerSystemProduct | Select-Object -ExpandProperty UUID"'
        uuid = subprocess.check_output(cmd, shell=True).decode().strip()
        return uuid
    except Exception:
        import platform
        return hashlib.sha256(platform.node().encode()).hexdigest()[:16]

def get_sheet_service():
    """Initialize Google Sheets API service"""
    try:
        creds_path = os.path.join(os.path.dirname(__file__), 'settings.json')
        if not os.path.exists(creds_path):
            return None
        
        scopes = ['https://www.googleapis.com/auth/spreadsheets']
        creds = service_account.Credentials.from_service_account_file(creds_path, scopes=scopes)
        service = build('sheets', 'v4', credentials=creds)
        return service
    except Exception as e:
        print(f"Error initializing Google Sheets: {e}")
        return None

def verify_activation_logic(email):
    """Verify activation against Google Sheets"""
    try:
        service = get_sheet_service()
        if not service:
            return {'activated': False, 'message': 'Licensing server connection failed'}
        
        sheet_id = _0x8f2(_SEC_S_ID)
        range_name = 'Sheet1!A:F' # Assuming Sheet1 and columns A to F
        
        result = service.spreadsheets().values().get(spreadsheetId=sheet_id, range=range_name).execute()
        rows = result.get('values', [])
        
        if not rows:
            return {'activated': False, 'message': 'No registered users found'}
            
        # Find user by email (assuming column A is Email)
        user_row_idx = -1
        user_data = []
        for i, row in enumerate(rows):
            if i == 0: continue # Skip header
            if row and len(row) > 0 and row[0].lower() == email.lower():
                user_row_idx = i
                user_data = row
                break
        
        if user_row_idx == -1:
            return {'activated': False, 'message': 'Email not found in our records'}
        
        # Check Machine ID (assuming column B)
        current_hwid = get_hwid()
        saved_hwid = user_data[1] if len(user_data) > 1 else ""
        
        if not saved_hwid:
            # First time activation: Lock Machine ID
            # Update the cell in the sheet
            cell_range = f'Sheet1!B{user_row_idx + 1}'
            body = {'values': [[current_hwid]]}
            service.spreadsheets().values().update(
                spreadsheetId=sheet_id, range=cell_range,
                valueInputOption='RAW', body=body).execute()
        elif saved_hwid != current_hwid:
            return {'activated': False, 'message': 'Device Mismatch. Please contact support.'}
        
        # Update Last Login (Column C)
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        service.spreadsheets().values().update(
            spreadsheetId=sheet_id, range=f'Sheet1!C{user_row_idx + 1}',
            valueInputOption='RAW', body={'values': [[timestamp]]}).execute()
        
        # Mapping found via testing (D: Used, E: Quota, F: Expiry):
        # D (index 3): Pins Created / Used
        # E (index 4): Total Quota
        # F (index 5): Expiry Date
        used_count_str = user_data[3] if len(user_data) > 3 else "0"
        quota_str = user_data[4] if len(user_data) > 4 else "Unlimited"
        expiry_str = user_data[5] if len(user_data) > 5 else "Lifetime"

        # Prepare common response data
        user_meta = {
            'email': email,
            'expiry': expiry_str,
            'quota': quota_str,
            'used': used_count_str
        }

        # Check Expiry Date (column F)
        if expiry_str.lower() != 'lifetime':
            try:
                # Try both date and datetime formats
                try:
                    expiry_dt = datetime.strptime(expiry_str, '%Y-%m-%d %H:%M:%S')
                except:
                    expiry_dt = datetime.strptime(expiry_str, '%Y-%m-%d')
                    
                if datetime.now() > expiry_dt:
                    return {'activated': False, 'message': 'Subscription expired on ' + expiry_str, **user_meta}
            except:
                pass # Treat as Lifetime if date format is completely wrong
        
        # Check Quota (column E)
        quota_full = False
        if quota_str.lower() != 'unlimited':
            try:
                quota = int(quota_str)
                used = int(used_count_str)
                if used >= quota:
                    quota_full = True
            except:
                pass

        # Update Last Login (column C)
        cell_range_login = f'Sheet1!C{user_row_idx + 1}'
        login_body = {'values': [[datetime.now().strftime('%Y-%m-%d %H:%M:%S')]]}
        service.spreadsheets().values().update(
            spreadsheetId=sheet_id, range=cell_range_login,
            valueInputOption='RAW', body=login_body).execute()
            
        return {
            'activated': True,
            'message': 'Activated',
            'quota_full': quota_full,
            **user_meta
        }
    except Exception as e:
        print(f"Activation verification error: {e}")
        return {'activated': False, 'message': f'Verification error: {str(e)}'}

def increment_article_count():
    """Increment the count of articles created in Google Sheets"""
    try:
        email = None
        # Safely check session if in request context
        if has_request_context():
            email = session.get('user_email')
        
        # Fallback to local flag (essential for background threads)
        if not email:
            activation_flag = os.path.join(os.path.dirname(__file__), '.activated')
            if os.path.exists(activation_flag):
                with open(activation_flag, 'r') as f:
                    email = f.read().strip()
        
        if not email:
            print("Debug: No email found for increment")
            return
            
        service = get_sheet_service()
        if not service: 
            print("Debug: No sheet service for increment")
            return
        
        sheet_id = _0x8f2(_SEC_S_ID)
        range_name = 'Sheet1!A:F'
        result = service.spreadsheets().values().get(spreadsheetId=sheet_id, range=range_name).execute()
        rows = result.get('values', [])
        
        user_row_idx = -1
        used_count = 0
        expiry_val = "Lifetime"
        quota_val = "Unlimited"
        
        for i, row in enumerate(rows):
            if i == 0: continue
            if row and len(row) > 0 and row[0].lower() == email.lower():
                user_row_idx = i
                # Mapping: D=Used, E=Quota, F=Expiry
                try:
                    used_count = int(row[3]) if len(row) > 3 and str(row[3]).strip() else 0
                except:
                    used_count = 0
                    
                quota_val = row[4] if len(row) > 4 else "Unlimited"
                expiry_val = row[5] if len(row) > 5 else "Lifetime"
                break
        
        if user_row_idx != -1:
            new_count = used_count + 1
            
            cell_range = f'Sheet1!D{user_row_idx + 1}'
            body = {'values': [[str(new_count)]]}
            service.spreadsheets().values().update(
                spreadsheetId=sheet_id, range=cell_range,
                valueInputOption='RAW', body=body).execute()
            
            print(f"✅ Successfully updated Google Sheet: {email} -> {new_count}")
            
            # Update current session as well (if available)
            if has_request_context():
                session['user_used'] = str(new_count)
                session['user_quota'] = str(quota_val)
                session['user_expiry'] = str(expiry_val)
                session['last_activation_check'] = datetime.now().isoformat()
                
            # Emit socket update for real-time UI refresh
            socketio.emit('quota_update', {
                'used': str(new_count),
                'quota': str(quota_val),
                'expiry': str(expiry_val)
            })
    except Exception as e:
        print(f"Error incrementing article count: {e}")


def check_activation(force_refresh=False):
    """Check if the application is activated (Session Cache + Deep Verify)"""
    
    # Cache duration: 3 hours
    CACHE_DURATION = timedelta(hours=3)
    
    # Check if we have a valid cache
    if not force_refresh and 'user_email' in session and 'last_activation_check' in session:
        try:
            last_check = datetime.fromisoformat(session['last_activation_check'])
            if datetime.now() - last_check < CACHE_DURATION:
                # Return cached status
                used = session.get('user_used', "0")
                quota = session.get('user_quota', "0")
                expiry_str = session.get('user_expiry', 'Lifetime')
                
                # Validation inside cache: Check if it's actually expired even if cached
                is_expired = False
                if expiry_str and expiry_str.lower() != 'lifetime':
                    try:
                        try:
                            expiry_dt = datetime.strptime(expiry_str, '%Y-%m-%d %H:%M:%S')
                        except:
                            expiry_dt = datetime.strptime(expiry_str, '%Y-%m-%d')
                        if datetime.now() > expiry_dt:
                            is_expired = True
                    except: pass

                if not is_expired:
                    quota_full = False
                    try:
                        if str(quota).isdigit() and str(used).isdigit():
                            quota_full = int(used) >= int(quota)
                    except: pass
                    
                    return {
                        'activated': True,
                        'message': 'Activated',
                        'email': session.get('user_email'),
                        'expiry': expiry_str,
                        'quota': quota,
                        'used': used,
                        'quota_full': quota_full
                    }
                else:
                    print(f"Cache expired for {session.get('user_email')}, forcing deep verify")
        except Exception as e:
            print(f"Cache check error: {e}")
    
    # Continue with live verification if no cache or expired
    if 'user_email' in session:
        # Perform Deep Verify
        result = verify_activation_logic(session['user_email'])
        
        # ALWAYS update session data from the latest GSheet results, even if expired or quota full
        # This ensures the cache reflects the REAL state if the user reloads
        session['user_expiry'] = result.get('expiry', session.get('user_expiry'))
        session['user_quota'] = result.get('quota', session.get('user_quota'))
        session['user_used'] = result.get('used', session.get('user_used'))
        session['last_activation_check'] = datetime.now().isoformat()
        
        if result['activated']:
            # Ensure local flag exists for background threads
            try:
                activation_flag = os.path.join(os.path.dirname(__file__), '.activated')
                with open(activation_flag, 'w') as f:
                    f.write(session['user_email'])
            except: pass
            
        return result
    
    # Check for local activation flag
    activation_flag = os.path.join(os.path.dirname(__file__), '.activated')
    if os.path.exists(activation_flag):
        try:
            with open(activation_flag, 'r') as f:
                email = f.read().strip()
                if email:
                    # Deep verify to get current quota/expiry
                    result = verify_activation_logic(email)
                    if result['activated']:
                        session['user_email'] = email
                        session['user_expiry'] = result.get('expiry')
                        session['user_quota'] = result.get('quota')
                        session['user_used'] = result.get('used')
                        session['last_activation_check'] = datetime.now().isoformat()
                    return result
        except:
            pass
            
    return {'activated': False, 'message': 'Not activated'}

# --- End Activation System Helpers ---

def get_partner_tag(config):
    """Get the selected Amazon partner tag (never falls back to a hardcoded third-party tag)."""
    selected_tag_id = (config.get('selected_partner_tag') or '').strip()
    partner_tags = config.get('partner_tags', [])

    # Find the selected tag
    for tag in partner_tags:
        tag_id = (tag.get('id') or '').strip()
        if tag_id and tag_id == selected_tag_id:
            return tag_id

    # Fallback: return first non-empty configured tag if exists
    for tag in partner_tags:
        tag_id = (tag.get('id') or '').strip()
        if tag_id:
            return tag_id

    # Backward compatibility: check for old partner_tag field
    old_tag = (config.get('partner_tag') or '').strip()
    if old_tag:
        return old_tag

    return ''

# Import article generator modules
import product_roundup
import info_article
import comparison_article
import buying_guide
import buying_guide_ii
import product_review
import qa_article
import listicle
import listicle_by_asin
import product_roundup_by_asin
import howto_article

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Configuration constants
MIN_DELAY = 3.0
MAX_DELAY = 6.0
REQUEST_TIMEOUT = 30  # Request timeout (seconds)
MAX_RETRIES = 3
RETRY_DELAY = 5

# User agents for rotation
USER_AGENTS = [
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36',
    'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:122.0) Gecko/20100101 Firefox/122.0',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:122.0) Gecko/20100101 Firefox/122.0',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2.1 Safari/605.1.15',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36 Edg/121.0.0.0',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36 OPR/105.0.0.0'
]

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your-secret-key-change-this'
app.config['TEMPLATES_AUTO_RELOAD'] = True
app.jinja_env.auto_reload = True
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

# Global state
generation_state = {
    'is_generating': False,
    'progress': 0,
    'current_article': 0,
    'total_articles': 0,
    'logs': []
}

# Configuration file path
CONFIG_FILE = os.path.join(os.path.dirname(__file__), 'app_config.json')
HISTORY_FILE = os.path.join(os.path.dirname(__file__), 'posts_history.json')


def load_config():
    """Load configuration from JSON file"""
    defaults = {
        'selected_api': 'gemini',
        'gemini_api_keys': [],
        'gemini_model': 'gemini-2.0-flash',
        'gemini_endpoint': 'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent',
        'openai_api_keys': [],
        'openai_model': 'gpt-4o',
        'openai_endpoint': 'https://api.openai.com/v1/chat/completions',
        'longcat_api_keys': [],
        'longcat_model': 'LongCat-Flash-Chat',
        'longcat_endpoint': 'https://api.longcat.chat/openai/v1/chat/completions',
        'deepseek_api_keys': [],
        'deepseek_model': 'deepseek-chat',
        'deepseek_endpoint': 'https://api.deepseek.com',
        'groq_api_keys': [],
        'groq_model': 'openai/gpt-oss-20b',
        'groq_endpoint': 'https://api.groq.com/openai/v1',
        'custom_providers': [],
        'openrouter_api_keys': [],
        'openrouter_image_api_keys': [],
        'openrouter_model': 'google/gemini-2.0-flash-001',
        'openrouter_image_model': 'black-forest-labs/flux.2-klein-4b',
        'openrouter_endpoint': 'https://openrouter.ai/api/v1/chat/completions',
        'gemini_models_list': ['gemini-2.5-flash', 'gemini-2.0-flash', 'gemini-1.5-flash', 'gemini-1.5-pro', 'gemini-2.0-flash-exp'],
        'openai_models_list': ['gpt-4o', 'gpt-4o-mini', 'gpt-4.5-preview', 'gpt-4-turbo', 'gpt-4'],
        'deepseek_models_list': ['deepseek-v4-flash', 'deepseek-chat', 'deepseek-reasoner'],
        'longcat_models_list': ['LongCat-Flash-Chat', 'LongCat-Pro-Chat', 'LongCat-2.0-Preview'],
        'openrouter_models_list': ['google/gemini-2.0-flash-001', 'deepseek/deepseek-chat', 'meta-llama/llama-3.3-70b-instruct', 'openai/gpt-4o-mini', 'anthropic/claude-3.5-sonnet', 'inclusionai/ling-2.6-flash'],
        'groq_models_list': ['llama-3.3-70b-versatile', 'deepseek-r1-distill-llama-70b', 'qwen/qwen3-32b', 'openai/gpt-oss-20b'],
        'google_image_api_keys': [],
        'google_image_model': 'imagen-3.0-generate-001',
        'image_generation_source': 'bing',
        'enable_image_overlay': False,
        'nextjs_sites': [
            {
                'name': 'BurrPick',
                'url': 'https://burrpick.com',
                'api_key': ''
            }
        ],
        'selected_nextjs_site': 0,
        'sitemap_url': 'https://burrpick.com/sitemap.xml',
        'partner_tags': [],
        'selected_partner_tag': '',
        'youtube_api_key': '',
        'use_paapi': False,
        'year': '2026',
        'default_category_product_review': 'Product Review',
        'default_category_qa_article': 'Question-Answer',
        'default_category_howto_article': 'How To',
        'default_category_comparison_article': 'Product Comparison',
        'default_category_buying_guide': 'Buying Guide',
        'default_category_buying_guide_ii': 'Buying Guide',
        'default_category_listicle': 'Listicle',
        'default_category_info_article': 'Info Article',
        'default_category_product_roundup': 'Product Roundup',
        'prompt_product_roundup': 'Act as an expert affiliate marketer and product reviewer. Your goal is to create a high-converting, SEO-optimized product roundup. Focus on: 1) Catchy, benefit-driven subheadings for each product. 2) A balanced view of pros and cons based on user sentiment. 3) Clear "Best For" scenarios for each item. 4) Engaging introduction that addresses the reader\'s pain points. 5) Conversational yet authoritative tone.',
        'prompt_product_roundup_by_asin': 'You are a technical product specialist. For these specific ASINs, provide a deep-dive comparison. Emphasize: 1) Technical specification accuracy. 2) Real-world performance expectations. 3) Direct comparisons between the listed models. 4) Use a professional, data-driven tone. 5) Ensure the final recommendation is decisive and justified by the specs listed.',
        'prompt_info_article': 'Act as a subject matter expert. Create an educational, comprehensive guide on the topic. Requirements: 1) Use an inverted pyramid writing style (most important info first). 2) Include relevant statistics or "Did You Know" facts to build authority. 3) Answer the "Who, What, Where, When, Why" clearly. 4) Use simple analogies to explain complex concepts. 5) Ensure the content is evergreen and highly shareable.',
        'prompt_qa_article': 'You are a helpful community assistant. Format the content as a natural Q&A session. 1) Identify the most common "how" and "why" questions for this topic. 2) Provide direct, concise answers first, followed by detailed explanations. 3) Use a supportive and friendly tone. 4) Include a "Quick Summary" table for common troubleshooting or facts. 5) Ensure the article structure matches FAQ schema patterns.',
        'prompt_howto_article': 'Act as a professional instructor. Create a step-by-step tutorial that is easy for a beginner to follow. 1) Start with a "What You Will Need" section. 2) Break down instructions into logical, numbered steps. 3) Add "Pro Tips" for each major phase to prevent common mistakes. 4) Use action-oriented verbs (e.g., "Click", "Twist", "Tighten"). 5) Conclude with a "Next Steps" or "Maintenance" section.',
        'prompt_comparison_article': 'Act as an unbiased consumer advocate. Compare these products side-by-side to help the reader choose. 1) Create a clear winner for specific categories (e.g., Best Budget, Best Performance). 2) Use a "Battle of the Brands" descriptive style. 3) Compare specific feature performance, not just spec lists. 4) Include a final "Which Should You Buy?" verdict based on different user profiles.',
        'prompt_buying_guide': 'You are a veteran shopping consultant. Help the reader navigate the market for this product category. 1) Focus on "Factors to Consider" (Size, Durability, Price, etc.). 2) Explain technical jargon in layman\'s terms. 3) Create a "Budget vs Premium" comparison section. 4) Use an encouraging tone that builds buyer confidence. 5) Organize sections by priority—what should they look at first?',
        'prompt_buying_guide_ii': 'You are a helpful consumer advocate. Create a deep-dive, educational buying guide WITHOUT specific brand recommendations. Your goal is to empower the reader with knowledge. 1) Explain the core technology and how it works. 2) Detail 8-10 critical "Must-Know" buying factors. 3) Create a "Feature Relevance Matrix" (which features matter for which users). 4) Include a "Long-term Costs" analysis (maintenance, electricity, etc.). 5) Focus on building a framework for making a smart decision independently.',
        'prompt_product_review': 'Act as a professional reviewer who has personally tested the product. 1) Use first-person perspective ("I found that..."). 2) Focus on the "Unboxing Experience" and "Build Quality". 3) Detail the performance in specific daily-use scenarios. 4) Be honest about flaws—this builds trust. 5) Give a "Final Score" out of 10 for different categories like Value, Ease of Use, and Design.',
        'prompt_listicle': 'Act as a viral content creator. Create a "Top List" that is highly scannable and engaging. 1) Use power words in subheadings (e.g., "Game-Changer", "Essential", "Under-the-Radar"). 2) Keep paragraphs short and punchy. 3) Focus on the "Why it made the list" for each entry. 4) Use a fun, upbeat tone. 5) Include "Honorable Mentions" or a "Quick Comparison Chart" concept.',
        'prompt_listicle_by_asin': 'You are a market researcher. Analyze these specific products and organize them into a "Best of" list. 1) rank them based on specialized niches (e.g., "Best for Small Spaces", "Best for Families"). 2) Provide a "Value Score" for each based on features vs price. 3) Use bullet points for key features to ensure readability. 4) Maintain a consistent, expert comparative tone throughout.',
        'readability_enabled': False,
        'reading_level': 'grade_8',
        'readability_target_avg_sentence_len': 18,
        'readability_log_score': False,
        'readability_local_simplify': False,
        'readability_human_tone': False
    }

    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r') as f:
            config = json.load(f)
            # Merge defaults with saved config to ensure new fields are present
            updated = False
            for key, value in defaults.items():
                if key not in config:
                    config[key] = value
                    updated = True
            if updated:
                save_config(config)
            return config
    
    # Save default config if not exists
    save_config(defaults)
    return defaults


def save_config(config_data):
    """Save configuration to JSON file"""
    with open(CONFIG_FILE, 'w') as f:
        json.dump(config_data, f, indent=4)


def get_wp_config(config):
    """Get the selected Next.js (BurrPick) site configuration (legacy alias kept for compatibility)."""
    return nextjs_publisher.get_nextjs_site_config(config)


@app.context_processor
def inject_global_vars():
    config = load_config()
    site_config = nextjs_publisher.get_nextjs_site_config(config)
    partner_tag = get_partner_tag(config)
    
    api_map = {
        'gemini': 'Gemini',
        'openai': 'OpenAI',
        'longcat': 'LongCat',
        'deepseek': 'DeepSeek',
        'groq': 'Groq',
        'openrouter': 'OpenRouter'
    }
    selected_api = config.get('selected_api', 'gemini')
    api_service = api_map.get(selected_api)
    if not api_service:
        # Custom provider - resolve its display name
        provider = next((p for p in config.get('custom_providers', [])
                         if p.get('id') == selected_api), None)
        api_service = (provider.get('name') if provider else None) or selected_api.title()
    
    activation = check_activation()
    
    return dict(
        active_site_name=site_config.get('name', 'No Site Selected'),
        active_site_url=site_config.get('url', ''),
        amazon_tag=partner_tag or 'Not Configured',
        api_service=api_service,
        is_activated=activation.get('activated', False),
        user_email=session.get('user_email', ''),
        user_expiry=session.get('user_expiry', ''),
        user_quota=session.get('user_quota', ''),
        user_used=session.get('user_used', '')
    )


def load_history():
    """Load post history"""
    try:
        if os.path.exists(HISTORY_FILE):
            with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        return []
    except Exception as e:
        print(f"Error loading history: {e}")
        return []


def save_history(history):
    """Save post history and increment article count if a new post was added"""
    try:
        # Check if history increased OR if this is a non-empty history being saved over an empty one
        # To avoid being fooled by the [:100] slice, we compare the top item's URL/Title
        old_history = load_history()
        
        is_new = False
        if not old_history and history:
            is_new = True
        elif history and old_history:
            # If the newest item in 'history' is not the same as the newest item in 'old_history'
            if history[0].get('url') != old_history[0].get('url'):
                is_new = True
        
        if is_new:
            increment_article_count()
            
        with open(HISTORY_FILE, 'w', encoding='utf-8') as f:
            json.dump(history, f, indent=4, ensure_ascii=False)
    except Exception as e:
        print(f"Error saving history: {e}")


def log_message(message):
    """Add log message and emit to frontend"""
    timestamp = datetime.now().strftime("%H:%M:%S")
    log_entry = f"[{timestamp}] {message}"
    generation_state['logs'].append(log_entry)
    socketio.emit('log', {'message': log_entry})
    print(log_entry)


def generate_ai_content(prompt, config, topic=None, internal_linking_enabled=True, module_prompt_key=None):
    """
    Generate content using the SELECTED AI API with key rotation.
    Only uses the API selected in settings (no fallback to other APIs).
    Rotates through multiple keys within the selected API.
    Returns: (content_text, api_used) or (None, None) if all fail
    """
    if not generation_state.get('is_generating', False):
        log_message("   ⏹ Process stopped. AI content generation aborted.")
        return (None, None)

    selected_api = config.get('selected_api', 'gemini')
    
    # Add module-specific custom prompt if available
    if module_prompt_key and config.get(module_prompt_key):
        custom_instr = config.get(module_prompt_key)
        prompt = f"# Custom Instructions\n{custom_instr}\n\n# Main Task\n{prompt}"
    
    # Get a readability snippet to add to prompts if configured
    readable_snippet = ''
    try:
        readable_snippet = readability.get_readability_prompt(config)
    except Exception:
        readable_snippet = ''

    # Get internal linking snippet if sitemap is provided
    linking_snippet = ''
    if internal_linking_enabled and topic and config.get('sitemap_url'):
        try:
            linking_snippet = internal_linking.get_internal_linking_prompt(topic, config['sitemap_url'])
        except Exception as e:
            print(f"Error getting internal linking prompt: {e}")
            linking_snippet = ''

    if selected_api == 'gemini':
        # Use Gemini API
        gemini_keys = config.get('gemini_api_keys', [])
        gemini_model = config.get('gemini_model', 'gemini-2.0-flash-exp')
        gemini_endpoint = config.get('gemini_endpoint', 'https://generativelanguage.googleapis.com')
        
        if not gemini_keys:
            log_message(f"   ❌ No Gemini API keys configured")
            return (None, None)
        
        log_message(f"   🔄 Using Gemini API ({len(gemini_keys)} key(s) available)...")
        log_message(f"   🌐 Gemini Endpoint: {gemini_endpoint}")
        
        for idx, api_key in enumerate(gemini_keys, 1):
            try:
                import google.generativeai as genai
                genai.configure(api_key=api_key)
                model = genai.GenerativeModel(gemini_model)
                request_prompt = prompt
                if readable_snippet:
                    request_prompt = readable_snippet + "\n\n" + request_prompt
                if linking_snippet:
                    request_prompt = linking_snippet + "\n\n" + request_prompt
                    
                response = model.generate_content(request_prompt)
                log_message(f"   ✅ Gemini API key #{idx} succeeded")
                
                content = response.text
                
                # Remove common word count patterns like (Word count: 1628), (78 words), etc.
                content = re.sub(r'\(\s*(?:word\s*count|count\s*word|words)\s*:\s*\d+\s*\)', '', content, flags=re.IGNORECASE)
                content = re.sub(r'\(\s*\d+\s*words\s*\)', '', content, flags=re.IGNORECASE)
                content = re.sub(r'word\s*count\s*:\s*\d+', '', content, flags=re.IGNORECASE)

                # Convert Markdown links to HTML if any
                content = re.sub(r'\[([^\]]+)\]\((https?://[^\)]+)\)', r'<a href="\2">\1</a>', content)

                if config.get('readability_log_score', False):
                    try:
                        score = readability.compute_flesch_reading_ease(content)
                        log_message(f"   📈 Readability (Flesch) score: {score}")
                    except Exception:
                        pass
                return (content, f'Gemini ({gemini_model})')
            except Exception as e:
                error_msg = str(e)[:100]
                log_message(f"   ⚠️ Gemini API key #{idx} failed: {error_msg}")
                if idx < len(gemini_keys):
                    log_message(f"   🔄 Rotating to next Gemini key...")
                continue
        
        log_message(f"   ❌ All {len(gemini_keys)} Gemini API key(s) failed")
        return (None, None)
    
    elif selected_api == 'openai':
        # Use OpenAI API
        openai_keys = config.get('openai_api_keys', [])
        openai_model = config.get('openai_model', 'gpt-4')
        openai_endpoint = config.get('openai_endpoint', 'https://api.openai.com/v1/chat/completions')
        
        if not openai_keys:
            log_message(f"   ❌ No OpenAI API keys configured")
            return (None, None)
        
        log_message(f"   🔄 Using OpenAI API ({len(openai_keys)} key(s) available)...")
        log_message(f"   🌐 OpenAI Endpoint: {openai_endpoint}")
        
        for idx, api_key in enumerate(openai_keys, 1):
            try:
                from openai import OpenAI
                base_url = openai_endpoint.rstrip('/chat/completions').rstrip('/')
                client = OpenAI(api_key=api_key, base_url=base_url)
                
                # Inject readability snippet into system message if configured
                base_system_msg = "You are an expert content writer specializing in product reviews and SEO-optimized articles."
                if readable_snippet:
                    base_system_msg = base_system_msg + "\n\n" + readable_snippet

                request_prompt = prompt
                if linking_snippet:
                    request_prompt = linking_snippet + "\n\n" + request_prompt

                response = client.chat.completions.create(
                    model=openai_model,
                    messages=[
                        {"role": "system", "content": base_system_msg},
                        {"role": "user", "content": request_prompt}
                    ],
                    temperature=0.7
                )
                
                content = response.choices[0].message.content or ''
                
                # Remove common word count patterns like (Word count: 1628), (78 words), etc.
                content = re.sub(r'\(\s*(?:word\s*count|count\s*word|words)\s*:\s*\d+\s*\)', '', content, flags=re.IGNORECASE)
                content = re.sub(r'\(\s*\d+\s*words\s*\)', '', content, flags=re.IGNORECASE)
                content = re.sub(r'word\s*count\s*:\s*\d+', '', content, flags=re.IGNORECASE)

                log_message(f"   ✅ OpenAI API key #{idx} succeeded")
                if config.get('readability_log_score', False):
                    try:
                        score = readability.compute_flesch_reading_ease(content)
                        log_message(f"   📈 Readability (Flesch) score: {score}")
                    except Exception:
                        pass
                return (content, f'OpenAI ({openai_model})')
            except Exception as e:
                error_msg = str(e)[:100]
                log_message(f"   ⚠️ OpenAI API key #{idx} failed: {error_msg}")
                if idx < len(openai_keys):
                    log_message(f"   🔄 Rotating to next OpenAI key...")
                continue
        
        log_message(f"   ❌ All {len(openai_keys)} OpenAI API key(s) failed")
        return (None, None)
    
    elif selected_api == 'longcat':
        # Use LongCat API
        longcat_keys = config.get('longcat_api_keys', [])
        longcat_model = config.get('longcat_model', 'LongCat-Flash-Chat')
        longcat_endpoint = config.get('longcat_endpoint', 'https://api.longcat.chat/openai/v1/chat/completions')
        
        if not longcat_keys:
            log_message(f"   ❌ No LongCat API keys configured")
            return (None, None)
        
        log_message(f"   🔄 Using LongCat API ({len(longcat_keys)} key(s) available)...")
        log_message(f"   🌐 LongCat Endpoint: {longcat_endpoint}")
        
        for idx, api_key in enumerate(longcat_keys, 1):
            try:
                headers = {
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json"
                }
                
                base_system_msg = "You are an expert content writer specializing in product reviews and SEO-optimized articles."
                if readable_snippet:
                    base_system_msg = base_system_msg + "\n\n" + readable_snippet

                request_prompt = prompt
                if linking_snippet:
                    request_prompt = linking_snippet + "\n\n" + request_prompt

                data = {
                    "model": longcat_model,
                    "messages": [
                        {"role": "system", "content": base_system_msg},
                        {"role": "user", "content": request_prompt}
                    ],
                    "max_tokens": 50000,
                    "temperature": 0.7
                }
                
                response = requests.post(longcat_endpoint, headers=headers, json=data, timeout=180)
                
                if response.status_code == 200:
                    result = response.json()
                    content = result['choices'][0]['message']['content']
                    
                    # Remove common word count patterns like (Word count: 1628), (78 words), etc.
                    content = re.sub(r'\(\s*(?:word\s*count|count\s*word|words)\s*:\s*\d+\s*\)', '', content, flags=re.IGNORECASE)
                    content = re.sub(r'\(\s*\d+\s*words\s*\)', '', content, flags=re.IGNORECASE)
                    content = re.sub(r'word\s*count\s*:\s*\d+', '', content, flags=re.IGNORECASE)
                    
                    # Convert Markdown links to HTML if any
                    content = re.sub(r'\[([^\]]+)\]\((https?://[^\)]+)\)', r'<a href="\2">\1</a>', content)

                    log_message(f"   ✅ LongCat API key #{idx} succeeded")
                    if config.get('readability_log_score', False):
                        try:
                            score = readability.compute_flesch_reading_ease(content)
                            log_message(f"   📈 Readability (Flesch) score: {score}")
                        except Exception:
                            pass
                    return (content, f'LongCat ({longcat_model})')
                else:
                    error_msg = f"HTTP {response.status_code}: {response.text[:100]}"
                    log_message(f"   ⚠️ LongCat API key #{idx} failed: {error_msg}")
                    if idx < len(longcat_keys):
                        log_message(f"   🔄 Rotating to next LongCat key...")
                    continue
            except Exception as e:
                error_msg = str(e)[:100]
                log_message(f"   ⚠️ LongCat API key #{idx} failed: {error_msg}")
                if idx < len(longcat_keys):
                    log_message(f"   🔄 Rotating to next LongCat key...")
                continue
        
        log_message(f"   ❌ All {len(longcat_keys)} LongCat API key(s) failed")
        return (None, None)
    
    elif selected_api == 'deepseek':
        # Use DeepSeek API
        deepseek_keys = config.get('deepseek_api_keys', [])
        deepseek_selected_model = config.get('deepseek_selected_model', 'deepseek-chat')
        deepseek_selected_endpoint = config.get('deepseek_selected_endpoint', 'https://api.deepseek.com/v1')
        
        if not deepseek_keys:
            log_message(f"   ❌ No DeepSeek API keys configured")
            return (None, None)
        
        log_message(f"   🔄 Using DeepSeek API ({len(deepseek_keys)} key(s) available)...")
        log_message(f"   🌐 DeepSeek Endpoint: {deepseek_selected_endpoint}")
        log_message(f"   🤖 DeepSeek Model: {deepseek_selected_model}")
        
        for idx, api_key in enumerate(deepseek_keys, 1):
            try:
                from openai import OpenAI
                client = OpenAI(api_key=api_key, base_url=deepseek_selected_endpoint)
                
                # Inject readability snippet into system message if configured
                base_system_msg = "You are an expert content writer specializing in product reviews and SEO-optimized articles."
                if readable_snippet:
                    base_system_msg = base_system_msg + "\n\n" + readable_snippet

                request_prompt = prompt
                if linking_snippet:
                    request_prompt = linking_snippet + "\n\n" + request_prompt

                response = client.chat.completions.create(
                    model=deepseek_selected_model,
                    messages=[
                        {"role": "system", "content": base_system_msg},
                        {"role": "user", "content": request_prompt}
                    ],
                    temperature=0.7
                )
                
                content = response.choices[0].message.content or ''
                
                # Remove common word count patterns like (Word count: 1628), (78 words), etc.
                content = re.sub(r'\(\s*(?:word\s*count|count\s*word|words)\s*:\s*\d+\s*\)', '', content, flags=re.IGNORECASE)
                content = re.sub(r'\(\s*\d+\s*words\s*\)', '', content, flags=re.IGNORECASE)
                content = re.sub(r'word\s*count\s*:\s*\d+', '', content, flags=re.IGNORECASE)

                log_message(f"   ✅ DeepSeek API key #{idx} succeeded")
                if config.get('readability_log_score', False):
                    try:
                        score = readability.compute_flesch_reading_ease(content)
                        log_message(f"   📈 Readability (Flesch) score: {score}")
                    except Exception:
                        pass
                return (content, f'DeepSeek ({deepseek_selected_model})')
            except Exception as e:
                error_msg = str(e)[:100]
                log_message(f"   ⚠️ DeepSeek API key #{idx} failed: {error_msg}")
                if idx < len(deepseek_keys):
                    log_message(f"   🔄 Rotating to next DeepSeek key...")
                continue
        
        log_message(f"   ❌ All {len(deepseek_keys)} DeepSeek API key(s) failed")
        return (None, None)

    elif selected_api == 'groq':
        # Use Groq API
        groq_keys = config.get('groq_api_keys', [])
        groq_model = config.get('groq_model', 'openai/gpt-oss-20b')
        groq_endpoint = config.get('groq_endpoint', 'https://api.groq.com/openai/v1')

        if not groq_keys:
            log_message(f"   ❌ No Groq API keys configured")
            return (None, None)

        log_message(f"   🔄 Using Groq API ({len(groq_keys)} key(s) available)...")
        log_message(f"   🌐 Groq Endpoint: {groq_endpoint}")
        log_message(f"   🤖 Groq Model: {groq_model}")

        for idx, api_key in enumerate(groq_keys, 1):
            try:
                from openai import OpenAI
                client = OpenAI(api_key=api_key, base_url=groq_endpoint)

                base_system_msg = "You are an expert content writer specializing in product reviews and SEO-optimized articles."
                if readable_snippet:
                    base_system_msg = base_system_msg + "\n\n" + readable_snippet

                request_prompt = prompt
                if linking_snippet:
                    request_prompt = linking_snippet + "\n\n" + request_prompt

                response = client.chat.completions.create(
                    model=groq_model,
                    messages=[
                        {"role": "system", "content": base_system_msg},
                        {"role": "user", "content": request_prompt}
                    ],
                    temperature=0.7
                )

                content = response.choices[0].message.content or ''

                # Remove common word count patterns
                content = re.sub(r'\(\s*(?:word\s*count|count\s*word|words)\s*:\s*\d+\s*\)', '', content, flags=re.IGNORECASE)
                content = re.sub(r'\(\s*\d+\s*words\s*\)', '', content, flags=re.IGNORECASE)
                content = re.sub(r'word\s*count\s*:\s*\d+', '', content, flags=re.IGNORECASE)

                log_message(f"   ✅ Groq API key #{idx} succeeded")
                if config.get('readability_log_score', False):
                    try:
                        score = readability.compute_flesch_reading_ease(content)
                        log_message(f"   📈 Readability (Flesch) score: {score}")
                    except Exception:
                        pass
                return (content, f'Groq ({groq_model})')
            except Exception as e:
                error_msg = str(e)[:100]
                log_message(f"   ⚠️ Groq API key #{idx} failed: {error_msg}")
                if idx < len(groq_keys):
                    log_message(f"   🔄 Rotating to next Groq key...")
                continue

        log_message(f"   ❌ All {len(groq_keys)} Groq API key(s) failed")
        return (None, None)

    elif selected_api == 'openrouter':
        # Use OpenRouter API
        openrouter_keys = config.get('openrouter_api_keys', [])
        openrouter_model = config.get('openrouter_model', 'openai/gpt-5.1')
        openrouter_endpoint = config.get('openrouter_endpoint', 'https://openrouter.ai/api/v1/chat/completions')
        
        if not openrouter_keys:
            log_message(f"   ❌ No OpenRouter API keys configured")
            return (None, None)
        
        if not openrouter_endpoint:
            openrouter_endpoint = 'https://openrouter.ai/api/v1/chat/completions'
        
        log_message(f"   🔄 Using OpenRouter API ({len(openrouter_keys)} key(s) available)...")
        log_message(f"   🌐 OpenRouter Model: {openrouter_model}")
        
        for idx, api_key in enumerate(openrouter_keys, 1):
            try:
                headers = {
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json"
                }

                base_system_msg = "You are an expert content writer specializing in product reviews and SEO-optimized articles."
                if readable_snippet:
                    base_system_msg = base_system_msg + "\n\n" + readable_snippet

                request_prompt = prompt
                if linking_snippet:
                    request_prompt = linking_snippet + "\n\n" + request_prompt

                data = {
                    "model": openrouter_model,
                    "messages": [
                        {"role": "system", "content": base_system_msg},
                        {"role": "user", "content": request_prompt}
                    ],
                    "temperature": 0.7,
                   # "reasoning": {"enabled": True}
                }
                
                response = requests.post(openrouter_endpoint, headers=headers, json=data, timeout=180)
                
                if response.status_code == 200:
                    result = response.json()
                    content = result['choices'][0]['message']['content']
                    
                    # Remove common word count patterns like (Word count: 1628), (78 words), etc.
                    content = re.sub(r'\(\s*(?:word\s*count|count\s*word|words)\s*:\s*\d+\s*\)', '', content, flags=re.IGNORECASE)
                    content = re.sub(r'\(\s*\d+\s*words\s*\)', '', content, flags=re.IGNORECASE)
                    content = re.sub(r'word\s*count\s*:\s*\d+', '', content, flags=re.IGNORECASE)

                    log_message(f"   ✅ OpenRouter API key #{idx} succeeded")
                    if config.get('readability_log_score', False):
                        try:
                            score = readability.compute_flesch_reading_ease(content)
                            log_message(f"   📈 Readability (Flesch) score: {score}")
                        except Exception:
                            pass
                    return (content, f'OpenRouter ({openrouter_model})')
                else:
                    error_msg = f"HTTP {response.status_code}: {response.text[:100]}"
                    log_message(f"   ⚠️ OpenRouter API key #{idx} failed: {error_msg}")
                    if idx < len(openrouter_keys):
                        log_message(f"   🔄 Rotating to next OpenRouter key...")
                    continue
            except Exception as e:
                error_msg = str(e)[:100]
                log_message(f"   ⚠️ OpenRouter API key #{idx} failed: {error_msg}")
                if idx < len(openrouter_keys):
                    log_message(f"   🔄 Rotating to next OpenRouter key...")
                continue
        
        log_message(f"   ❌ All {len(openrouter_keys)} OpenRouter API key(s) failed")
        return (None, None)
    
    else:
        # Custom / user-defined OpenAI-compatible provider
        custom_providers = config.get('custom_providers', [])
        provider = next((p for p in custom_providers if p.get('id') == selected_api), None)

        if not provider:
            log_message(f"   ❌ Invalid API selection: {selected_api}")
            return (None, None)

        provider_name = provider.get('name') or selected_api
        provider_keys = provider.get('api_keys', []) or []
        provider_model = provider.get('model') or ''
        provider_endpoint = provider.get('endpoint') or ''

        if not provider_keys:
            log_message(f"   ❌ No API keys configured for {provider_name}")
            return (None, None)

        if not provider_endpoint:
            log_message(f"   ❌ No endpoint configured for {provider_name}")
            return (None, None)

        log_message(f"   🔄 Using {provider_name} ({len(provider_keys)} key(s) available)...")
        log_message(f"   🌐 {provider_name} Endpoint: {provider_endpoint}")
        log_message(f"   🤖 {provider_name} Model: {provider_model}")

        for idx, api_key in enumerate(provider_keys, 1):
            try:
                from openai import OpenAI
                client = OpenAI(api_key=api_key, base_url=provider_endpoint)

                base_system_msg = "You are an expert content writer specializing in product reviews and SEO-optimized articles."
                if readable_snippet:
                    base_system_msg = base_system_msg + "\n\n" + readable_snippet

                request_prompt = prompt
                if linking_snippet:
                    request_prompt = linking_snippet + "\n\n" + request_prompt

                response = client.chat.completions.create(
                    model=provider_model,
                    messages=[
                        {"role": "system", "content": base_system_msg},
                        {"role": "user", "content": request_prompt}
                    ],
                    temperature=0.7
                )

                content = response.choices[0].message.content or ''

                # Remove common word count patterns
                content = re.sub(r'\(\s*(?:word\s*count|count\s*word|words)\s*:\s*\d+\s*\)', '', content, flags=re.IGNORECASE)
                content = re.sub(r'\(\s*\d+\s*words\s*\)', '', content, flags=re.IGNORECASE)
                content = re.sub(r'word\s*count\s*:\s*\d+', '', content, flags=re.IGNORECASE)

                # Convert Markdown links to HTML if any
                content = re.sub(r'\[([^\]]+)\]\((https?://[^\)]+)\)', r'<a href="\2">\1</a>', content)

                log_message(f"   ✅ {provider_name} API key #{idx} succeeded")
                if config.get('readability_log_score', False):
                    try:
                        score = readability.compute_flesch_reading_ease(content)
                        log_message(f"   📈 Readability (Flesch) score: {score}")
                    except Exception:
                        pass
                return (content, f'{provider_name} ({provider_model})')
            except Exception as e:
                error_msg = str(e)[:100]
                log_message(f"   ⚠️ {provider_name} API key #{idx} failed: {error_msg}")
                if idx < len(provider_keys):
                    log_message(f"   🔄 Rotating to next {provider_name} key...")
                continue

        log_message(f"   ❌ All {len(provider_keys)} {provider_name} API key(s) failed")
        return (None, None)

def generate_openrouter_image(prompt, config, log_message=None):
    """
    Generate an image using OpenRouter with key rotation.
    Returns: (image_content_bytes, image_url) or (None, None)
    """
    # Use dedicated image keys if available, otherwise fallback to main openrouter keys
    openrouter_keys = config.get('openrouter_image_api_keys', [])
    if not openrouter_keys:
        openrouter_keys = config.get('openrouter_api_keys', [])
        
    image_model = config.get('openrouter_image_model', 'black-forest-labs/flux.2-klein-4b')
    openrouter_endpoint = config.get('openrouter_endpoint', 'https://openrouter.ai/api/v1/chat/completions')
    
    if not openrouter_keys:
        if log_message: log_message(f"   ❌ No OpenRouter API keys configured for image generation")
        return (None, None)

    if log_message: log_message(f"   🎨 Generating image with OpenRouter ({image_model})...")

    for idx, api_key in enumerate(openrouter_keys, 1):
        try:
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }
            
            data = {
                "model": image_model,
                "messages": [
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                "modalities": ["image"]
            }
            
            response = requests.post(openrouter_endpoint, headers=headers, json=data, timeout=120)
            
            if response.status_code == 200:
                result = response.json()
                if result.get("choices"):
                    message = result["choices"][0]["message"]
                    if message.get("images"):
                        # Get the first image
                        image_data_url = message["images"][0]["image_url"]["url"]
                        
                        # Handle base64 data URL
                        if image_data_url.startswith('data:image'):
                            header, encoded = image_data_url.split(",", 1)
                            image_content = base64.b64decode(encoded)
                            if log_message: log_message(f"   ✅ OpenRouter image generated successfully")
                            return (image_content, "openrouter_generated")
                        else:
                            # It's a URL
                            img_res = requests.get(image_data_url, timeout=30)
                            if img_res.status_code == 200:
                                if log_message: log_message(f"   ✅ OpenRouter image downloaded successfully")
                                return (img_res.content, image_data_url)
                
                if log_message: log_message(f"   ⚠️ OpenRouter image not found in response")
            else:
                if log_message: log_message(f"   ⚠️ OpenRouter API key #{idx} image failed: HTTP {response.status_code}")
                
        except Exception as e:
            if log_message: log_message(f"   ⚠️ OpenRouter image generation error: {str(e)[:100]}")
            continue
            
    return (None, None)

def generate_google_image(prompt, config, log_message=None):
    """
    Generate an image using Google Imagen with key rotation.
    Returns: (image_content_bytes, image_url) or (None, None)
    """
    # Use dedicated image keys if available, otherwise fallback to main gemini keys
    google_keys = config.get('google_image_api_keys', [])
    if not google_keys:
        google_keys = config.get('gemini_api_keys', [])
        
    image_model_name = config.get('google_image_model', 'imagen-3.0-generate-001')
    
    if not google_keys:
        if log_message: log_message(f"   ❌ No Google API keys configured for image generation")
        return (None, None)

    if log_message: log_message(f"   🎨 Generating image with Google Imagen ({image_model_name})...")

    import google.generativeai as genai
    
    for idx, api_key in enumerate(google_keys, 1):
        try:
            # First try REST API as it is more robust across different model versions (like Imagen 4)
            api_versions = ['v1beta', 'v1']
            # Try :predict first (Vertex style), then :generateImages (AI Studio standard)
            endpoints = [':predict', ':generateImages']
            
            for ver in api_versions:
                for endp in endpoints:
                    url = f"https://generativelanguage.googleapis.com/{ver}/models/{image_model_name}{endp}?key={api_key}"
                    
                    if endp == ':generateImages':
                        payload = {"prompt": prompt, "number_of_images": 1}
                    else: # :predict
                        payload = {
                            "instances": [{"prompt": prompt}],
                            "parameters": {"sampleCount": 1}
                        }
                    
                    headers = {'Content-Type': 'application/json'}
                    try:
                        resp = requests.post(url, headers=headers, json=payload, timeout=60)
                        
                        if resp.status_code == 200:
                            data = resp.json()
                            # Handle :generateImages response format
                            if 'images' in data and len(data['images']) > 0:
                                img_b64 = data['images'][0].get('image', {}).get('data')
                                if img_b64:
                                    if log_message: log_message(f"   ✅ Image generated via {ver} {endp}")
                                    return (base64.b64decode(img_b64), "google_imagen_generated")
                            
                            # Handle :predict response format
                            if 'predictions' in data and len(data['predictions']) > 0:
                                img_b64 = data['predictions'][0].get('bytesBase64Encoded')
                                if img_b64:
                                    if log_message: log_message(f"   ✅ Image generated via {ver} {endp}")
                                    return (base64.b64decode(img_b64), "google_imagen_generated")
                        elif resp.status_code == 404:
                            # 404 might mean version/endpoint mismatch, try next
                            continue
                        else:
                            # Log other failures but continue to next combination
                            pass
                    except Exception:
                        continue

            # SDK Fallback if REST failed
            if log_message: log_message(f"   ⚠️ REST API failed, trying SDK fallback for key #{idx}...")
            genai.configure(api_key=api_key)
            
            # Using the correct class for Image Generation if available
            try:
                # Try new ImageGenerationModel (SDK 0.8.0+)
                image_gen_cls = getattr(genai, 'ImageGenerationModel', None)
                if image_gen_cls is not None:
                    model = image_gen_cls(image_model_name)
                    # Use simpler call for compatibility
                    response = model.generate_images(prompt=prompt, number_of_images=1)
                    
                    if hasattr(response, 'images') and response.images:
                        image = response.images[0]
                        if hasattr(image, '_image_bytes'):
                            return (image._image_bytes, "google_imagen_generated")
                        if hasattr(image, 'data'):
                            return (image.data, "google_imagen_generated")
            except Exception:
                pass
                
            # Final fallback: GenerativeModel content generation (some models support inline_data)
            try:
                model = genai.GenerativeModel(image_model_name)
                response = model.generate_content(prompt)
                
                if hasattr(response, 'candidates') and response.candidates:
                    candidate = response.candidates[0]
                    if hasattr(candidate, 'content') and hasattr(candidate.content, 'parts'):
                        for part in candidate.content.parts:
                            if hasattr(part, 'inline_data'):
                                if log_message: log_message(f"   ✅ Image generated via SDK fallback")
                                return (part.inline_data.data, "google_imagen_generated")
            except Exception:
                pass

        except Exception as e:
            if log_message: log_message(f"   ⚠️ Google Imagen API key #{idx} failed: {str(e)[:100]}")
            continue
            
    return (None, None)

def search_duckduckgo_images_batch(keyword, title, count, used_urls, config, log_message):
    """Robust single search to get all needed images at once with 403 backoff"""
    try:
        # Increase attempts
        max_batch_retries = 3
        results = []
        
        # Variation list for fallback
        # 1. Main Keyword (Full)
        # 2. First 5-6 words
        # 3. Main keyword + high quality
        # 4. Title
        words = keyword.split()
        shorter = " ".join(words[:6]) if len(words) > 6 else keyword
        
        variations = [keyword, shorter, f"{keyword} high quality", title]
        
        regions = ["wt-wt", "us-en", "uk-en", "au-en"]
        
        for attempt in range(max_batch_retries):
            search_query = variations[attempt % len(variations)]
            
            # Initial and backoff delays
            if attempt == 0:
                wait_time = random.uniform(1, 2)
            else:
                # If we got blocked, long waits usually don't help much with scrapers
                # We reduce wait to 5s to fail faster and let Bing take over
                log_message(f"      ⏳ Backing off for 5s before retry...")
                time.sleep(5)
                wait_time = random.uniform(1, 2)
            
            time.sleep(wait_time)
            log_message(f"      🔍 Performing DuckDuckGo batch search (Attempt {attempt+1}): '{search_query}'")
            
            try:
                # Use as simple parameters as possible for v9
                with DDGS() as ddgs:
                    batch_results = ddgs.images(
                        search_query,
                        region=regions[attempt % len(regions)], # Rotate region in case of soft block
                        safesearch="moderate",
                        max_results=50 
                    )
                    if batch_results and len(batch_results) > 0:
                        results = batch_results
                        break
                    else:
                        if attempt < max_batch_retries - 1:
                            log_message(f"      ⚠️ No results for '{search_query}', trying variation...")
                            continue
            except Exception as e:
                error_str = str(e)
                if "403" in error_str:
                    log_message(f"      ⚠️ DuckDuckGo block (403) detected.")
                    if attempt < 1: # Only try a variation once on 403
                        continue
                    else:
                        break
                elif "No results found" in error_str and attempt < max_batch_retries - 1:
                    log_message(f"      ⚠️ No results found. Trying variation...")
                    continue
                
                log_message(f"      ⚠️ DuckDuckGo batch error: {error_str}")

        if not results:
            log_message(f"      ❌ Batch search failed. Falling back to individual Bing search...")
            return []

        log_message(f"      📊 Found {len(results)} total results. Extracting up to {count} unique images...")
        
        # Extract valid URLs
        image_urls = []
        for r in results:
            url = r.get('image') or r.get('thumbnail')
            if url and url not in used_urls:
                image_urls.append(url)
        
        random.shuffle(image_urls)
        downloaded_images = []
        
        # Download images one by one from the single search result
        for url in image_urls:
            if len(downloaded_images) >= count:
                break
                
            try:
                # Use a very common browser UA
                img_headers = {
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36',
                    'Accept': 'image/avif,image/webp,image/apng,image/*,*/*;q=0.8',
                    'Referer': 'https://duckduckgo.com/'
                }
                
                # Small delay between downloads
                time.sleep(random.uniform(1, 2))
                
                img_response = requests.get(url, timeout=12, headers=img_headers, allow_redirects=True)
                
                if img_response.status_code == 200:
                    content_img = img_response.content
                    if len(content_img) > 10000:
                        from PIL import Image
                        img = Image.open(io.BytesIO(content_img))
                        width, height = img.size
                        if width >= 300 and height >= 250:
                            if img.mode in ('RGBA', 'LA', 'P'):
                                img = img.convert('RGB')
                                
                            webp_buffer = io.BytesIO()
                            img.save(webp_buffer, format='WebP', quality=85, optimize=True)
                            webp_content = webp_buffer.getvalue()
                            
                            downloaded_images.append((webp_content, url))
                            used_urls.add(url)
                            log_message(f"      ✅ Batch Image {len(downloaded_images)}/{count} downloaded")
            except Exception:
                continue
                
        return downloaded_images
        
    except Exception as e:
        log_message(f"      ⚠️ Batch execution error: {str(e)}")
        return []

def search_duckduckgo_image(keyword, title, used_urls, config, log_message):
    """Search and download image from DuckDuckGo with fast variation bypass"""
    # Max retries
    max_retries = 2
    
    # Random suffixes to make each search unique to DuckDuckGo's filters
    stealth_suffixes = [
        "high quality", "professional photo", "2026", "hd", "top view", 
        "realistic", "clean", "sharp focus", "best", "close up"
    ]
    
    # Regions to rotate to look like different requests
    regions = ["wt-wt", "us-en", "uk-en", "au-en", "ca-en"]
    
    for attempt in range(max_retries):
        # Create a unique query for every single request
        random_suffix = random.choice(stealth_suffixes)
        current_keyword = f"{keyword} {random_suffix}"
        
        # If it's a retry or subsequent image, vary it even more
        if attempt > 0:
            words = keyword.split()
            current_keyword = " ".join(words[:min(len(words), 5)]) + f" {random.choice(stealth_suffixes)}"

        try:
            # Faster delay as requested (1-3 seconds)
            # We compensate for the speed by making the query more unique
            if attempt == 0:
                wait_time = random.uniform(1, 2)
            else:
                # Faster fallback for 403s
                time.sleep(3)
                wait_time = random.uniform(1, 2)
            
            time.sleep(wait_time)
            
            log_message(f"      🔍 Searching DuckDuckGo: '{current_keyword}'")

            image_urls = []
            try:
                # Use fresh instance with random region and safesearch
                with DDGS() as ddgs:
                    results = ddgs.images(
                        current_keyword,
                        region=random.choice(regions),
                        safesearch=random.choice(["moderate", "on"]),
                        max_results=20
                    )
                    
                    if results:
                        for r in results:
                            url = r.get('image') or r.get('thumbnail')
                            if url:
                                image_urls.append(url)
            except Exception as e:
                error_str = str(e)
                if "403" in error_str:
                    log_message(f"      ⚠️ DuckDuckGo block (403) detected.")
                    if attempt < 1:
                        continue
                    else:
                        break
                elif "No results found" in error_str:
                    if attempt < max_retries - 1:
                        continue
                log_message(f"      ⚠️ DuckDuckGo search error: {error_str}")

            if not image_urls:
                if attempt < max_retries - 1:
                    continue
                log_message(f"      ❌ No image URLs found for keyword '{current_keyword}'")
                return None, None

            log_message(f"      📊 Found {len(image_urls)} image URLs")

            # Try to download images (shuffle to avoid hitting the same source too fast)
            random.shuffle(image_urls)
            
            for url in image_urls[:15]:
                if url in used_urls:
                    continue

                try:
                    # Randomize User-Agent for image download (different from search)
                    img_headers = {
                        'User-Agent': f'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/12{random.randint(0,2)}.0.0.0 Safari/537.36',
                        'Accept': 'image/avif,image/webp,image/apng,image/*,*/*;q=0.8',
                        'Referer': 'https://duckduckgo.com/'
                    }

                    img_response = requests.get(url, timeout=15, headers=img_headers, allow_redirects=True)

                    if img_response.status_code == 200:
                        content_img = img_response.content
                        if len(content_img) > 10000:
                            from PIL import Image
                            img = Image.open(io.BytesIO(content_img))
                            width, height = img.size
                            if width >= 300 and height >= 200:
                                if img.mode in ('RGBA', 'LA', 'P'):
                                    img = img.convert('RGB')

                                webp_buffer = io.BytesIO()
                                img.save(webp_buffer, format='WebP', quality=85, optimize=True)
                                webp_content = webp_buffer.getvalue()

                                log_message(f"      ✅ Found image ({width}x{height})")
                                used_urls.add(url)
                                return webp_content, url
                except Exception:
                    continue
            
            if attempt < max_retries - 1:
                 continue

            log_message(f"      ❌ Failed to download suitable image from results")
            return None, None

        except Exception as e:
            if attempt < max_retries - 1:
                continue
            log_message(f"      ⚠️ DuckDuckGo image error: {str(e)}")
            return None, None
    
    return None, None
    
    return None, None
    
    return None, None
    
    return None, None
    
    return None, None


@app.route('/')
def index():
    """Home page - Always performs a fresh activation check"""
    check_activation(force_refresh=True)
    return render_template('home.html')


@app.route('/product_roundup')
def product_roundup_page():
    """Product Roundup Article Generator page"""
    return render_template('product_roundup.html')


@app.route('/info_article')
def info_article_page():
    """Info Article Generator page"""
    return render_template('info_article.html')


@app.route('/comparison')
def comparison_page():
    """Product Comparison Generator page"""
    return render_template('comparison_article.html')


@app.route('/buying_guide')
def buying_guide_page():
    """Buying Guide Generator page"""
    return render_template('buying_guide.html')


@app.route('/buying_guide_ii')
def buying_guide_ii_page():
    """Buying Guide II (Clean) Generator page"""
    return render_template('buying_guide_ii.html')


@app.route('/product_review')
def product_review_page():
    """Product Review Generator page"""
    return render_template('product_review.html')


@app.route('/qa_article')
def qa_article_page():
    """QA Article Generator page"""
    return render_template('qa_article.html')


@app.route('/listicle')
def listicle_page():
    """Listicle Article Generator page"""
    return render_template('listicle.html')


@app.route('/listicle_by_asin')
def listicle_by_asin_page():
    """Listicle by ASIN Article Generator page"""
    return render_template('listicle_by_asin.html')


@app.route('/product_roundup_by_asin')
def product_roundup_by_asin_page():
    """Product Roundup by ASIN Article Generator page"""
    return render_template('product_roundup_by_asin.html')


@app.route('/howto_article')
def howto_article_page():
    """How To Article Generator page"""
    return render_template('howto_article.html')


@app.route('/settings')
def settings_page():
    """Settings page"""
    return render_template('settings.html')


@app.route('/history')
def history_page():
    """History page"""
    return render_template('history.html')


@app.route('/api/config', methods=['GET'])
def get_config():
    """Get current configuration"""
    resp = jsonify(load_config())
    resp.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    resp.headers['Pragma'] = 'no-cache'
    resp.headers['Expires'] = '0'
    return resp


@app.route('/api/config', methods=['POST'])
def update_config():
    """Update configuration"""
    config_data = request.get_json(silent=True) or {}
    
    # Merge with existing config to preserve fields not included in the request
    # (e.g. custom prompts saved from article pages, readability settings)
    existing = load_config()
    preserved_keys = [
        'prompt_product_roundup', 'prompt_product_roundup_by_asin',
        'prompt_info_article', 'prompt_qa_article', 'prompt_howto_article',
        'prompt_comparison_article', 'prompt_buying_guide', 'prompt_buying_guide_ii',
        'prompt_product_review', 'prompt_listicle', 'prompt_listicle_by_asin',
        'readability_enabled', 'reading_level', 'readability_target_avg_sentence_len',
        'readability_log_score', 'readability_local_simplify', 'readability_human_tone',
        'custom_providers', 'nextjs_sites', 'selected_nextjs_site'
    ]
    for key in preserved_keys:
        if key not in config_data and key in existing:
            config_data[key] = existing[key]
    
    save_config(config_data)
    return jsonify({'success': True, 'message': 'Configuration saved successfully'})


@app.route('/api/test_nextjs_site', methods=['POST'])
def test_nextjs_site():
    """Test connection to a BurrPick Next.js site via GET /api/v1/health."""
    data = request.get_json(silent=True) or {} or {}
    site_url = (data.get('url') or '').strip()
    api_key = (data.get('api_key') or '').strip()

    if not site_url or not api_key:
        config = load_config()
        active_site = nextjs_publisher.get_nextjs_site_config(config)
        site_url = site_url or active_site.get('url', '')
        api_key = api_key or active_site.get('api_key', '')

    result = nextjs_publisher.test_nextjs_connection(site_url, api_key)
    return jsonify(result)


@app.route('/api/nextjs_categories', methods=['GET'])
def get_nextjs_categories():
    """Fetch existing categories from the active BurrPick Next.js site."""
    config = load_config()
    categories = nextjs_publisher.list_categories(config)
    return jsonify({'success': True, 'categories': categories})


@app.route('/api/history', methods=['GET'])
def get_history():
    """Get post history with pagination"""
    try:
        page = int(request.args.get('page', 1))
        per_page = int(request.args.get('per_page', 30))

        history = load_history()
        if not history:
            return jsonify({
                'posts': [],
                'pagination': {
                    'page': 1,
                    'per_page': per_page,
                    'total': 0,
                    'total_pages': 0,
                    'has_next': False,
                    'has_prev': False
                }
            })

        # Calculate pagination
        total_posts = len(history)
        total_pages = (total_posts + per_page - 1) // per_page  # Ceiling division

        # Ensure page is within bounds
        page = max(1, min(page, total_pages))

        # Get posts for current page
        start_idx = (page - 1) * per_page
        end_idx = start_idx + per_page
        page_posts = history[start_idx:end_idx]

        return jsonify({
            'posts': page_posts,
            'pagination': {
                'page': page,
                'per_page': per_page,
                'total': total_posts,
                'total_pages': total_pages,
                'has_next': page < total_pages,
                'has_prev': page > 1
            }
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/history', methods=['DELETE'])
def clear_history():
    """Clear all post history"""
    try:
        save_history([])
        return jsonify({'success': True, 'message': 'History cleared successfully'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/generate', methods=['POST'])
def start_generation():
    """Start article generation"""
    # Check activation first
    activation_status = check_activation()
    if not activation_status['activated']:
        return jsonify({'success': False, 'message': 'Please activate Ez Writer to start generating articles'})
    
    if activation_status.get('quota_full'):
        return jsonify({'success': False, 'message': f"Quota exceeded ({activation_status.get('used')}/{activation_status.get('quota')}). Please upgrade your plan."})
    
    if generation_state['is_generating']:
        return jsonify({'success': False, 'message': 'Generation already in progress'})
    
    data = request.get_json(silent=True) or {}
    keywords = data.get('keywords', [])
    product_counts = data.get('product_counts', [5])
    post_status = data.get('post_status', 'draft')
    schedule_date = data.get('schedule_date', '')
    schedule_time = data.get('schedule_time', '10:00')
    posts_per_day = data.get('posts_per_day', 2)
    default_category = data.get('default_category', 'Product Roundup')
    year = data.get('year', '2025')
    show_price = data.get('show_price', True)
    show_reviews = data.get('show_reviews', True)
    include_year_in_title = data.get('include_year_in_title', False)
    keyword_as_post_slug = data.get('keyword_as_post_slug', False)
    show_featured_image = data.get('show_featured_image', True)
    delay_min = data.get('delay_min', 1.5)
    delay_max = data.get('delay_max', 3.0)
    
    internal_linking_enabled = data.get('internal_linking_enabled', True)

    # Wrap generate_ai_content to pass internal_linking_enabled and the custom prompt key
    def wrapped_generate_ai_content(prompt, config, topic=None, module_prompt_key=None):
        return generate_ai_content(prompt, config, topic=topic, 
                                 internal_linking_enabled=internal_linking_enabled,
                                 module_prompt_key=module_prompt_key or 'prompt_product_roundup')

    # Save year and settings to config
    config = load_config()
    config['year'] = year
    config['show_price'] = show_price
    config['show_reviews'] = show_reviews
    config['include_year_in_title'] = include_year_in_title
    config['keyword_as_post_slug'] = keyword_as_post_slug
    config['show_featured_image'] = show_featured_image
    save_config(config)
    
    # Start generation in background thread
    thread = threading.Thread(
        target=product_roundup.generate_articles,
        args=(keywords, product_counts, post_status, schedule_date, schedule_time, posts_per_day,
              socketio, generation_state, load_config, save_history, load_history, log_message, wrapped_generate_ai_content,
              delay_min, delay_max, REQUEST_TIMEOUT, USER_AGENTS, 
              generate_openrouter_image, generate_google_image, search_duckduckgo_image, include_year_in_title, default_category, show_featured_image, show_reviews)
    )
    thread.daemon = True
    thread.start()
    
    return jsonify({'success': True, 'message': 'Generation started'})


def stop_process_helper(module_name=""):
    """Unified stop handler that updates state and immediately notifies frontend clients via socket"""
    generation_state['is_generating'] = False
    name_str = f" ({module_name})" if module_name else ""
    log_message(f"⏹ Generation stopped by user{name_str}")
    socketio.emit('generation_complete', {'success': False, 'stopped': True})
    socketio.emit('progress', {
        'current': generation_state.get('current_article', 0),
        'total': generation_state.get('total_articles', 1),
        'percent': generation_state.get('progress', 0),
        'status': 'Stopped by user'
    })
    return jsonify({'success': True, 'message': 'Generation stopped'})


@app.route('/stop_process', methods=['POST'])
@app.route('/api/stop_process', methods=['POST'])
@app.route('/api/stop', methods=['POST'])
def stop_generation():
    """Stop article generation"""
    return stop_process_helper("Product Roundup")


@app.route('/api/generate_info', methods=['POST'])
def start_info_generation():
    """Start info article generation"""
    # Check activation first
    activation_status = check_activation()
    if not activation_status['activated']:
        return jsonify({'success': False, 'message': 'Please activate Ez Writer to start generating articles'})
    
    if activation_status.get('quota_full'):
        return jsonify({'success': False, 'message': f"Quota exceeded ({activation_status.get('used')}/{activation_status.get('quota')}). Please upgrade your plan."})
    
    if generation_state['is_generating']:
        return jsonify({'success': False, 'message': 'Generation already in progress'})
    
    data = request.get_json(silent=True) or {}
    keywords = data.get('keywords', [])
    post_status = data.get('post_status', 'draft')
    schedule_date = data.get('schedule_date', '')
    schedule_time = data.get('schedule_time', '10:00')
    posts_per_day = data.get('posts_per_day', 2)
    word_count = data.get('word_count', '1500-2000')
    quick_qa_enabled = data.get('quick_qa_enabled', True)
    internal_linking_enabled = data.get('internal_linking_enabled', True)
    embed_video_enabled = data.get('embed_video_enabled', True)
    images_per_post = data.get('images_per_post', 2)
    year = data.get('year', '2025')
    include_year_in_title = data.get('include_year_in_title', False)
    show_featured_image = data.get('show_featured_image', True)
    title_as_post_title = data.get('title_as_post_title', False)
    delay_min = data.get('delay_min', 1.5)
    delay_max = data.get('delay_max', 3.0)
    default_category = data.get('default_category', '')
    
    # Save year and settings to config
    config = load_config()
    config['year'] = year
    config['include_year_in_title'] = include_year_in_title
    config['show_featured_image'] = show_featured_image
    config['title_as_post_title'] = title_as_post_title
    save_config(config)

    # Wrap generate_ai_content to pass internal_linking_enabled and the custom prompt key
    def wrapped_generate_ai_content(prompt, config, topic=None, module_prompt_key=None):
        return generate_ai_content(prompt, config, topic=topic, 
                                 internal_linking_enabled=internal_linking_enabled,
                                 module_prompt_key=module_prompt_key or 'prompt_info_article')

    # Start generation in background thread
    thread = threading.Thread(
        target=info_article.generate_articles,
        args=(keywords, post_status, schedule_date, schedule_time, posts_per_day, word_count,
              quick_qa_enabled, embed_video_enabled, images_per_post,
              socketio, generation_state, load_config, save_history, load_history, log_message, 
              wrapped_generate_ai_content, generate_openrouter_image, generate_google_image, search_duckduckgo_image, delay_min, delay_max, default_category, show_featured_image)
    )
    thread.daemon = True
    thread.start()
    
    return jsonify({'success': True, 'message': 'Info article generation started'})


@app.route('/api/stop_info', methods=['POST'])
def stop_info_generation():
    """Stop info article generation"""
    return stop_process_helper("Info Article")


@app.route('/api/generate_comparison', methods=['POST'])
def start_comparison_generation():
    """Start comparison article generation"""
    # Check activation first
    activation_status = check_activation()
    if activation_status.get('quota_full'):
        return jsonify({'success': False, 'message': f"Quota exceeded ({activation_status.get('used')}/{activation_status.get('quota')}). Please upgrade your plan."})
    
    if not activation_status['activated']:
        return jsonify({'success': False, 'message': 'Please activate Ez Writer to start generating articles'})
    
    if generation_state['is_generating']:
        return jsonify({'success': False, 'message': 'Generation already in progress'})
    
    data = request.get_json(silent=True) or {}
    asin_pairs = data.get('asin_pairs', [])
    post_status = data.get('post_status', 'draft')
    schedule_date = data.get('schedule_date', '')
    schedule_time = data.get('schedule_time', '10:00')
    posts_per_day = data.get('posts_per_day', 2)
    word_count = data.get('word_count', '1500-2000')
    delay_min = data.get('delay_min', 1.5)
    delay_max = data.get('delay_max', 3.0)
    default_category = data.get('default_category', '')
    year = data.get('year', '')
    include_year_in_title = data.get('include_year_in_title', False)
    internal_linking_enabled = data.get('internal_linking_enabled', True)

    # Wrap generate_ai_content to pass internal_linking_enabled
    def wrapped_generate_ai_content(prompt, config, topic=None, module_prompt_key=None):
        return generate_ai_content(prompt, config, topic=topic, 
                                 internal_linking_enabled=internal_linking_enabled,
                                 module_prompt_key=module_prompt_key)
    
    # Toggle options
    show_price = data.get('show_price', True)
    show_reviews = data.get('show_reviews', True)
    show_featured_image = data.get('show_featured_image', True)
    
    # Save toggle preferences
    config = load_config()
    config['show_price'] = show_price
    config['show_reviews'] = show_reviews
    config['show_featured_image'] = show_featured_image
    save_config(config)
    
    # Start generation in background thread
    thread = threading.Thread(
        target=comparison_article.generate_articles,
        args=(asin_pairs, post_status, schedule_date, schedule_time, posts_per_day, word_count,
              socketio, generation_state, load_config, save_history, load_history, log_message, wrapped_generate_ai_content,
              MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS, 
              generate_openrouter_image, generate_google_image, search_duckduckgo_image, delay_min, delay_max, default_category, year, include_year_in_title, show_featured_image)
    )
    thread.daemon = True
    thread.start()
    
    return jsonify({'success': True, 'message': 'Comparison generation started'})


@app.route('/api/stop_comparison', methods=['POST'])
def stop_comparison_generation():
    """Stop comparison article generation"""
    return stop_process_helper("Comparison Article")


@app.route('/api/generate_buying_guide', methods=['POST'])
def start_buying_guide_generation():
    """Start buying guide generation"""
    # Check activation first
    activation_status = check_activation()
    if not activation_status['activated']:
        return jsonify({'success': False, 'message': 'Please activate Ez Writer to start generating articles'})
    
    if activation_status.get('quota_full'):
        return jsonify({'success': False, 'message': f"Quota exceeded ({activation_status.get('used')}/{activation_status.get('quota')}). Please upgrade your plan."})
    
    if generation_state['is_generating']:
        return jsonify({'success': False, 'message': 'Generation already in progress'})
    
    data = request.get_json(silent=True) or {}
    keywords = data.get('keywords', [])
    post_status = data.get('post_status', 'draft')
    schedule_date = data.get('schedule_date', '')
    schedule_time = data.get('schedule_time', '10:00')
    posts_per_day = data.get('posts_per_day', 2)
    word_count = data.get('word_count', '2000-2500')
    year = data.get('year', '2025')
    include_year_in_title = data.get('include_year_in_title', False)
    keyword_as_post_slug = data.get('keyword_as_post_slug', False)
    show_featured_image = data.get('show_featured_image', True)
    delay_min = data.get('delay_min', 1.5)
    delay_max = data.get('delay_max', 3.0)
    default_category = data.get('default_category', '')

    internal_linking_enabled = data.get('internal_linking_enabled', True)

    # Save preference
    config = load_config()
    config['show_featured_image'] = show_featured_image
    save_config(config)

    # Wrap generate_ai_content to pass internal_linking_enabled and the custom prompt key
    def wrapped_generate_ai_content(prompt, config, topic=None, module_prompt_key=None):
        return generate_ai_content(prompt, config, topic=topic, 
                                 internal_linking_enabled=internal_linking_enabled,
                                 module_prompt_key=module_prompt_key or 'prompt_buying_guide')

    # Start generation in background thread
    thread = threading.Thread(
        target=buying_guide.generate_articles,
        args=(keywords, post_status, schedule_date, schedule_time, posts_per_day, word_count, year,
              socketio, generation_state, load_config, save_history, load_history, log_message, 
              wrapped_generate_ai_content, generate_openrouter_image, generate_google_image, search_duckduckgo_image, include_year_in_title, keyword_as_post_slug, delay_min, delay_max, default_category, show_featured_image)
    )
    thread.daemon = True
    thread.start()
    
    return jsonify({'success': True, 'message': 'Buying guide generation started'})


@app.route('/api/generate_buying_guide_ii', methods=['POST'])
def start_buying_guide_ii_generation():
    """Start Buying Guide II (Clean) generation"""
    activation_status = check_activation()
    if not activation_status['activated']:
        return jsonify({'success': False, 'message': 'Please activate Ez Writer'})

    if generation_state['is_generating']:
        return jsonify({'success': False, 'message': 'Generation already in progress'})

    data = request.get_json(silent=True) or {}
    keywords = data.get('keywords', [])
    post_status = data.get('post_status', 'draft')
    schedule_date = data.get('schedule_date', '')
    schedule_time = data.get('schedule_time', '10:00')
    posts_per_day = data.get('posts_per_day', 2)
    word_count = data.get('word_count', '2000-2500')
    year = data.get('year', '2025')
    include_year_in_title = data.get('include_year_in_title', False)
    keyword_as_post_slug = data.get('keyword_as_post_slug', False)
    show_featured_image = data.get('show_featured_image', True)
    images_per_post = data.get('images_per_post', 3)  # Added images_per_post
    delay_min = data.get('delay_min', 1.5)
    delay_max = data.get('delay_max', 3.0)
    default_category = data.get('default_category', '')
    internal_linking_enabled = data.get('internal_linking_enabled', True)

    def wrapped_generate_ai_content(prompt, config, topic=None, module_prompt_key=None):
        return generate_ai_content(prompt, config, topic=topic, 
                                 internal_linking_enabled=internal_linking_enabled,
                                 module_prompt_key=module_prompt_key or 'prompt_buying_guide_ii')

    thread = threading.Thread(
        target=buying_guide_ii.generate_articles,
        args=(keywords, post_status, schedule_date, schedule_time, posts_per_day, word_count, year,
              socketio, generation_state, load_config, save_history, load_history, log_message, 
              wrapped_generate_ai_content, generate_openrouter_image, generate_google_image, search_duckduckgo_image, include_year_in_title, keyword_as_post_slug, delay_min, delay_max, default_category, show_featured_image, images_per_post)
    )
    thread.daemon = True
    thread.start()
    return jsonify({'success': True, 'message': 'Buying Guide II generation started'})


@app.route('/api/stop_buying_guide', methods=['POST'])
@app.route('/api/stop_buying_guide_ii', methods=['POST'])
def stop_buying_guide_generation():
    """Stop buying guide generation"""
    return stop_process_helper("Buying Guide")


@app.route('/api/generate_review', methods=['POST'])
def start_review_generation():
    """Start product review generation"""
    # Check activation first
    activation_status = check_activation()
    if not activation_status['activated']:
        return jsonify({'success': False, 'message': 'Please activate Ez Writer to start generating articles'})
    
    if activation_status.get('quota_full'):
        return jsonify({'success': False, 'message': f"Quota exceeded ({activation_status.get('used')}/{activation_status.get('quota')}). Please upgrade your plan."})
    
    if generation_state['is_generating']:
        return jsonify({'success': False, 'message': 'Generation already in progress'})
    
    data = request.get_json(silent=True) or {}
    asins_data = data.get('asins_data', [])
    post_status = data.get('post_status', 'draft')
    schedule_date = data.get('schedule_date', '')
    schedule_time = data.get('schedule_time', '10:00')
    posts_per_day = data.get('posts_per_day', 2)
    word_count = data.get('word_count', '2000-2500')
    year = data.get('year', '2025')
    include_year_in_title = data.get('include_year_in_title', False)
    delay_min = data.get('delay_min', 1.5)
    delay_max = data.get('delay_max', 3.0)
    default_category = data.get('default_category', '')
    
    internal_linking_enabled = data.get('internal_linking_enabled', True)

    # Wrap generate_ai_content to pass internal_linking_enabled and the custom prompt key
    def wrapped_generate_ai_content(prompt, config, topic=None, module_prompt_key=None):
        return generate_ai_content(prompt, config, topic=topic, 
                                 internal_linking_enabled=internal_linking_enabled,
                                 module_prompt_key=module_prompt_key or 'prompt_product_review')

    # Toggle options
    show_price = data.get('show_price', True)
    show_reviews = data.get('show_reviews', True)
    show_featured_image = data.get('show_featured_image', True)
    
    # Save toggle preferences
    config = load_config()
    config['year'] = year
    config['show_price'] = show_price
    config['show_reviews'] = show_reviews
    config['include_year_in_title'] = include_year_in_title
    config['show_featured_image'] = show_featured_image
    save_config(config)
    
    # Start generation in background thread
    thread = threading.Thread(
        target=product_review.generate_articles,
        args=(asins_data, post_status, schedule_date, schedule_time, posts_per_day, word_count,
              socketio, generation_state, load_config, save_history, load_history, log_message, wrapped_generate_ai_content,
              MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS, 
              generate_openrouter_image, generate_google_image, search_duckduckgo_image, include_year_in_title, delay_min, delay_max, default_category, show_featured_image)
    )
    thread.daemon = True
    thread.start()
    
    return jsonify({'success': True, 'message': 'Product review generation started'})


@app.route('/api/stop_review', methods=['POST'])
def stop_review_generation():
    """Stop product review generation"""
    return stop_process_helper("Product Review")


@app.route('/api/generate_qa', methods=['POST'])
def start_qa_generation():
    """Start QA article generation"""
    # Check activation first
    activation_status = check_activation()
    if not activation_status['activated']:
        return jsonify({'success': False, 'message': 'Please activate Ez Writer to start generating articles'})
    
    if activation_status.get('quota_full'):
        return jsonify({'success': False, 'message': f"Quota exceeded ({activation_status.get('used')}/{activation_status.get('quota')}). Please upgrade your plan."})
    
    if generation_state['is_generating']:
        return jsonify({'success': False, 'message': 'Generation already in progress'})
    
    data = request.get_json(silent=True) or {}
    keywords = data.get('keywords', [])
    post_status = data.get('post_status', 'draft')
    schedule_date = data.get('schedule_date', '')
    schedule_time = data.get('schedule_time', '10:00')
    posts_per_day = data.get('posts_per_day', 2)
    word_count = data.get('word_count', 700)
    quick_qa_enabled = data.get('quick_qa_enabled', True)
    embed_video_enabled = data.get('embed_video_enabled', True)
    images_per_post = data.get('images_per_post', 2)
    year = data.get('year', '2025')
    include_year_in_title = data.get('include_year_in_title', False)
    title_as_post_title = data.get('title_as_post_title', False)
    show_featured_image = data.get('show_featured_image', True)
    
    # Save year and settings to config
    config = load_config()
    config['year'] = year
    config['include_year_in_title'] = include_year_in_title
    config['title_as_post_title'] = title_as_post_title
    config['show_featured_image'] = show_featured_image
    save_config(config)
    
    delay_min = data.get('delay_min', 1.5)
    delay_max = data.get('delay_max', 3.0)
    default_category = data.get('default_category', '')
    
    internal_linking_enabled = data.get('internal_linking_enabled', True)

    # Wrap generate_ai_content to pass internal_linking_enabled and the custom prompt key
    def wrapped_generate_ai_content(prompt, config, topic=None, module_prompt_key=None):
        return generate_ai_content(prompt, config, topic=topic, 
                                 internal_linking_enabled=internal_linking_enabled,
                                 module_prompt_key=module_prompt_key or 'prompt_qa_article')

    # Start generation in background thread
    thread = threading.Thread(
        target=qa_article.generate_articles,
        args=(keywords, post_status, schedule_date, schedule_time, posts_per_day, word_count,
              quick_qa_enabled, embed_video_enabled, images_per_post,
              socketio, generation_state, load_config, save_history, load_history, log_message, 
              wrapped_generate_ai_content, generate_openrouter_image, generate_google_image, search_duckduckgo_image, delay_min, delay_max, default_category, show_featured_image)
    )
    thread.daemon = True
    thread.start()
    
    return jsonify({'success': True, 'message': 'QA article generation started'})


@app.route('/api/stop_qa', methods=['POST'])
def stop_qa_generation():
    """Stop QA article generation"""
    return stop_process_helper("Q&A Article")


@app.route('/api/generate_listicle', methods=['POST'])
def start_listicle_generation():
    """Start listicle article generation"""
    # Check activation first
    activation_status = check_activation()
    if not activation_status['activated']:
        return jsonify({'success': False, 'message': 'Please activate Ez Writer to start generating articles'})
    
    if activation_status.get('quota_full'):
        return jsonify({'success': False, 'message': f"Quota exceeded ({activation_status.get('used')}/{activation_status.get('quota')}). Please upgrade your plan."})
    
    if generation_state['is_generating']:
        return jsonify({'success': False, 'message': 'Generation already in progress'})
    
    data = request.get_json(silent=True) or {}
    keywords = data.get('keywords', [])
    product_counts = data.get('product_counts', [5])
    post_status = data.get('post_status', 'draft')
    schedule_date = data.get('schedule_date', '')
    schedule_time = data.get('schedule_time', '10:00')
    posts_per_day = data.get('posts_per_day', 2)
    year = data.get('year', '2025')
    show_price = data.get('show_price', True)
    show_reviews = data.get('show_reviews', True)
    include_year_in_title = data.get('include_year_in_title', False)
    keyword_as_post_slug = data.get('keyword_as_post_slug', False)
    show_featured_image = data.get('show_featured_image', True)
    
    # Save year and settings to config
    config = load_config()
    config['year'] = year
    config['show_price'] = show_price
    config['show_reviews'] = show_reviews
    config['include_year_in_title'] = include_year_in_title
    config['keyword_as_post_slug'] = keyword_as_post_slug
    config['show_featured_image'] = show_featured_image
    save_config(config)
    
    delay_min = data.get('delay_min', 1.5)
    delay_max = data.get('delay_max', 3.0)
    default_category = data.get('default_category', '')
    
    internal_linking_enabled = data.get('internal_linking_enabled', True)

    # Wrap generate_ai_content to pass internal_linking_enabled and the custom prompt key
    def wrapped_generate_ai_content(prompt, config, topic=None, module_prompt_key=None):
        return generate_ai_content(prompt, config, topic=topic, 
                                 internal_linking_enabled=internal_linking_enabled,
                                 module_prompt_key=module_prompt_key or 'prompt_listicle')

    # Start generation in background thread
    thread = threading.Thread(
        target=listicle.generate_articles,
        args=(keywords, product_counts, post_status, schedule_date, schedule_time, posts_per_day,
              socketio, generation_state, load_config, save_history, load_history, log_message, wrapped_generate_ai_content,
              MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS, 
              generate_openrouter_image, generate_google_image, search_duckduckgo_image, include_year_in_title, delay_min, delay_max, default_category, show_featured_image)
    )
    thread.daemon = True
    thread.start()
    
    return jsonify({'success': True, 'message': 'Listicle generation started'})


@app.route('/api/stop_listicle', methods=['POST'])
def stop_listicle_generation():
    """Stop listicle article generation"""
    return stop_process_helper("Listicle")


@app.route('/api/generate_listicle_by_asin', methods=['POST'])
def start_listicle_by_asin_generation():
    """Start listicle by ASIN article generation"""
    # Check activation first
    activation_status = check_activation()
    if not activation_status['activated']:
        return jsonify({'success': False, 'message': 'Please activate Ez Writer to start generating articles'})
    
    if activation_status.get('quota_full'):
        return jsonify({'success': False, 'message': f"Quota exceeded ({activation_status.get('used')}/{activation_status.get('quota')}). Please upgrade your plan."})
    
    if generation_state['is_generating']:
        return jsonify({'success': False, 'message': 'Generation already in progress'})
    
    data = request.get_json(silent=True) or {}
    keywords = data.get('keywords', [])
    post_status = data.get('post_status', 'draft')
    schedule_date = data.get('schedule_date', '')
    schedule_time = data.get('schedule_time', '10:00')
    posts_per_day = data.get('posts_per_day', 2)
    year = data.get('year', '2025')
    include_year_in_title = data.get('include_year_in_title', False)
    keyword_as_post_slug = data.get('keyword_as_post_slug', False)
    show_featured_image = data.get('show_featured_image', True)
    
    # Save year and settings to config
    config = load_config()
    config['year'] = year
    config['include_year_in_title'] = include_year_in_title
    config['keyword_as_post_slug'] = keyword_as_post_slug
    config['show_featured_image'] = show_featured_image
    save_config(config)
    
    delay_min = data.get('delay_min', 1.5)
    delay_max = data.get('delay_max', 3.0)
    default_category = data.get('default_category', '')
    
    internal_linking_enabled = data.get('internal_linking_enabled', True)

    # Wrap generate_ai_content to pass internal_linking_enabled and the custom prompt key
    def wrapped_generate_ai_content(prompt, config, topic=None, module_prompt_key=None):
        return generate_ai_content(prompt, config, topic=topic, 
                                 internal_linking_enabled=internal_linking_enabled,
                                 module_prompt_key=module_prompt_key or 'prompt_listicle_by_asin')

    # Start generation in background thread
    thread = threading.Thread(
        target=listicle_by_asin.generate_articles,
        args=(keywords, [], post_status, schedule_date, schedule_time, posts_per_day,
              socketio, generation_state, load_config, save_history, load_history, log_message, wrapped_generate_ai_content,
              MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS, 
              generate_openrouter_image, generate_google_image, search_duckduckgo_image, include_year_in_title, delay_min, delay_max, default_category, show_featured_image)
    )
    thread.daemon = True
    thread.start()
    
    return jsonify({'success': True, 'message': 'Listicle by ASIN generation started'})


@app.route('/api/stop_listicle_by_asin', methods=['POST'])
def stop_listicle_by_asin_generation():
    """Stop listicle by ASIN article generation"""
    return stop_process_helper("Listicle by ASIN")


@app.route('/api/generate_product_roundup_by_asin', methods=['POST'])
def start_product_roundup_by_asin_generation():
    """Start product roundup by ASIN article generation"""
    # Check activation first
    activation_status = check_activation()
    if not activation_status['activated']:
        return jsonify({'success': False, 'message': 'Please activate Ez Writer to start generating articles'})
    
    if activation_status.get('quota_full'):
        return jsonify({'success': False, 'message': f"Quota exceeded ({activation_status.get('used')}/{activation_status.get('quota')}). Please upgrade your plan."})
    
    if generation_state['is_generating']:
        return jsonify({'success': False, 'message': 'Generation already in progress'})
    
    data = request.get_json(silent=True) or {}
    keywords = data.get('keywords', [])
    post_status = data.get('post_status', 'draft')
    schedule_date = data.get('schedule_date', '')
    schedule_time = data.get('schedule_time', '10:00')
    posts_per_day = data.get('posts_per_day', 2)
    year = data.get('year', '2025')
    include_year_in_title = data.get('include_year_in_title', False)
    keyword_as_post_slug = data.get('keyword_as_post_slug', False)
    show_featured_image = data.get('show_featured_image', True)
    
    # Save year and settings to config
    config = load_config()
    config['year'] = year
    config['include_year_in_title'] = include_year_in_title
    config['keyword_as_post_slug'] = keyword_as_post_slug
    config['show_featured_image'] = show_featured_image
    save_config(config)
    
    delay_min = data.get('delay_min', 1.5)
    delay_max = data.get('delay_max', 3.0)
    default_category = data.get('default_category', '')
    
    internal_linking_enabled = data.get('internal_linking_enabled', True)
    show_reviews = data.get('show_reviews', True)

    # Wrap generate_ai_content to pass internal_linking_enabled and the custom prompt key
    def wrapped_generate_ai_content(prompt, config, topic=None, module_prompt_key=None):
        return generate_ai_content(prompt, config, topic=topic, 
                                 internal_linking_enabled=internal_linking_enabled,
                                 module_prompt_key=module_prompt_key or 'prompt_product_roundup_by_asin')

    # Start generation in background thread
    thread = threading.Thread(
        target=product_roundup_by_asin.generate_articles,
        args=(keywords, [], post_status, schedule_date, schedule_time, posts_per_day,
              socketio, generation_state, load_config, save_history, load_history, log_message, wrapped_generate_ai_content,
              MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS, 
              generate_openrouter_image, generate_google_image, search_duckduckgo_image, include_year_in_title, delay_min, delay_max, default_category, show_featured_image, show_reviews)
    )
    thread.daemon = True
    thread.start()
    
    return jsonify({'success': True, 'message': 'Product Roundup by ASIN generation started'})


@app.route('/api/stop_product_roundup_by_asin', methods=['POST'])
def stop_product_roundup_by_asin_generation():
    """Stop product roundup by ASIN article generation"""
    return stop_process_helper("Product Roundup by ASIN")


@app.route('/api/generate_howto', methods=['POST'])
def start_howto_generation():
    """Start howto article generation"""
    # Check activation first
    activation_status = check_activation()
    if activation_status.get('quota_full'):
        return jsonify({'success': False, 'message': f"Quota exceeded ({activation_status.get('used')}/{activation_status.get('quota')}). Please upgrade your plan."})
    
    if not activation_status['activated']:
        return jsonify({'success': False, 'message': 'Please activate Ez Writer to start generating articles'})
    
    if generation_state['is_generating']:
        return jsonify({'success': False, 'message': 'Generation already in progress'})
    
    data = request.get_json(silent=True) or {}
    keywords = data.get('keywords', [])
    post_status = data.get('post_status', 'draft')
    schedule_date = data.get('schedule_date', '')
    schedule_time = data.get('schedule_time', '10:00')
    posts_per_day = data.get('posts_per_day', 2)
    word_count = data.get('word_count', '1500-2000')
    quick_tips_enabled = data.get('quick_tips_enabled', True)
    key_takeaways_enabled = data.get('key_takeaways_enabled', True)
    embed_video_enabled = data.get('embed_video_enabled', True)
    images_per_post = data.get('images_per_post', 2)
    year = data.get('year', '2025')
    include_year_in_title = data.get('include_year_in_title', False)
    title_as_post_title = data.get('title_as_post_title', False)
    show_featured_image = data.get('show_featured_image', True)
    
    # Save year and settings to config
    config = load_config()
    config['year'] = year
    config['include_year_in_title'] = include_year_in_title
    config['title_as_post_title'] = title_as_post_title
    config['show_featured_image'] = show_featured_image
    save_config(config)
    
    delay_min = data.get('delay_min', 1.5)
    delay_max = data.get('delay_max', 3.0)
    default_category = data.get('default_category', '')

    internal_linking_enabled = data.get('internal_linking_enabled', True)

    # Wrap generate_ai_content to pass internal_linking_enabled and the custom prompt key
    def wrapped_generate_ai_content(prompt, config, topic=None, module_prompt_key=None):
        return generate_ai_content(prompt, config, topic=topic, 
                                 internal_linking_enabled=internal_linking_enabled,
                                 module_prompt_key=module_prompt_key or 'prompt_howto_article')

    # Start generation in background thread
    thread = threading.Thread(
        target=howto_article.generate_articles,
        args=(keywords, post_status, schedule_date, schedule_time, posts_per_day, word_count,
              quick_tips_enabled, key_takeaways_enabled, embed_video_enabled, images_per_post,
              socketio, generation_state, load_config, save_history, load_history, log_message, 
              wrapped_generate_ai_content, generate_openrouter_image, generate_google_image, search_duckduckgo_image, delay_min, delay_max, default_category, show_featured_image)
    )
    thread.daemon = True
    thread.start()
    
    return jsonify({'success': True, 'message': 'Howto article generation started'})


@app.route('/api/stop_howto', methods=['POST'])
def stop_howto_generation():
    """Stop howto article generation"""
    return stop_process_helper("How-To Article")


@app.route('/api/check_activation', methods=['GET'])
def get_activation_status():
    """Get activation status"""
    result = check_activation()
    return jsonify(result)


@app.route('/api/test_provider', methods=['POST'])
def test_provider_connection():
    """
    Test an AI provider connection with a minimal chat completion request.
    Accepts either a custom provider payload or a built-in provider id.
    """
    try:
        data = request.get_json(silent=True) or {} or {}
        provider_id = (data.get('provider_id') or '').strip()
        endpoint = (data.get('endpoint') or '').strip()
        model = (data.get('model') or '').strip()
        api_keys = data.get('api_keys') or []
        provider_name = (data.get('name') or provider_id or 'Provider').strip()

        # If only a provider_id was given, resolve it from saved config
        if provider_id and not endpoint:
            config = load_config()
            if provider_id in ('gemini', 'openai', 'deepseek', 'longcat', 'groq', 'openrouter'):
                endpoint = config.get(f'{provider_id}_endpoint', '')
                model = config.get(f'{provider_id}_model', '')
                api_keys = config.get(f'{provider_id}_api_keys', [])
                provider_name = provider_id.title()
            else:
                provider = next((p for p in config.get('custom_providers', [])
                                 if p.get('id') == provider_id), None)
                if provider:
                    endpoint = provider.get('endpoint', '')
                    model = provider.get('model', '')
                    api_keys = provider.get('api_keys', [])
                    provider_name = provider.get('name') or provider_id

        if not endpoint:
            return jsonify({'success': False, 'message': 'API endpoint is required'})
        if not model:
            return jsonify({'success': False, 'message': 'Model name is required'})
        if not api_keys:
            return jsonify({'success': False, 'message': 'At least one API key is required'})

        # Gemini uses a different API shape - test via its SDK
        if provider_id == 'gemini':
            import google.generativeai as genai
            last_error = ''
            for idx, key in enumerate(api_keys, 1):
                try:
                    genai.configure(api_key=key)
                    m = genai.GenerativeModel(model)
                    resp = m.generate_content('Reply with exactly: OK')
                    text = (getattr(resp, 'text', '') or '').strip()
                    return jsonify({
                        'success': True,
                        'message': f'Connection successful! Key #{idx} responded: "{text[:60]}"',
                        'model': model
                    })
                except Exception as e:
                    last_error = str(e)[:200]
                    continue
            return jsonify({'success': False, 'message': f'All keys failed. Last error: {last_error}'})

        # All other providers are OpenAI-compatible
        from openai import OpenAI
        last_error = ''
        for idx, key in enumerate(api_keys, 1):
            try:
                client = OpenAI(api_key=key, base_url=endpoint, timeout=45)
                resp = client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": "Reply with exactly: OK"}],
                    max_tokens=20,
                    temperature=0
                )
                text = (resp.choices[0].message.content or '').strip()
                return jsonify({
                    'success': True,
                    'message': f'Connection successful! Key #{idx} responded: "{text[:60]}"',
                    'model': model
                })
            except Exception as e:
                last_error = str(e)[:200]
                continue

        return jsonify({'success': False, 'message': f'All keys failed. Last error: {last_error}'})

    except Exception as e:
        return jsonify({'success': False, 'message': f'Test error: {str(e)[:200]}'})

@app.route('/api/activate', methods=['POST'])
def activate_license():
    """Activate license by verifying email in Google Sheets"""
    try:
        data = request.get_json(silent=True) or {}
        email = data.get('email', '').strip()
        
        if not email:
            return jsonify({'success': False, 'message': 'Email is required'})
        
        # Verify against Google Sheets
        result = verify_activation_logic(email)
        
        if result['activated']:
            # Save local activation flag
            try:
                activation_flag = os.path.join(os.path.dirname(__file__), '.activated')
                with open(activation_flag, 'w') as f:
                    f.write(email)
                
                # Also set session
                session['user_email'] = email
                session['user_expiry'] = result.get('expiry')
                session['user_quota'] = result.get('quota')
                session['user_used'] = result.get('used')
                
            except Exception as e:
                print(f"Warning: Could not save local activation flag: {e}")
            
            return jsonify({'success': True, 'message': f'Ez Writer has been successfully activated! Welcome!'})
        else:
            return jsonify({'success': False, 'message': result['message']})
        
    except Exception as e:
        print(f"Activation error: {e}")
        return jsonify({'success': False, 'message': 'An error occurred during activation.'})

        
# =============================================================================
# NOTE: Article generator functions have been moved to separate modules
# =============================================================================

import webbrowser

def open_browser():
    webbrowser.open("http://127.0.0.1:5099")

if __name__ == '__main__':
    threading.Timer(1.0, open_browser).start()  # <<< opens browser after 1 second

    print("="*60)
    print("Ez Writer - AI Article Generator")
    print("Starting server...")
    print("Open your browser to: http://localhost:5099")
    print("="*60)

    socketio.run(app, host='127.0.0.1', port=5099, debug=False, allow_unsafe_werkzeug=True)

