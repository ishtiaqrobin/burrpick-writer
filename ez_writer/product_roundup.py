"""
Product Roundup Module - Amazon Product Article Generator
=========================================================

This module handles all product scraping and article generation functions
for the Amazon Product Roundup feature.

This is a separate module to keep app.py lightweight and allow for
future article generators (Info Article, etc.) to be added as separate modules.
"""

import os
import re
import time
import random
import requests
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed, wait, FIRST_COMPLETED
from bs4 import BeautifulSoup
# Try to import readability (optional feature)
try:
    import readability
    READABILITY_AVAILABLE = True
except ImportError:
    READABILITY_AVAILABLE = False
    print("⚠️ Readability module not available - continuing without it")
from datetime import datetime, timedelta
from requests.auth import HTTPBasicAuth
from image_utils import add_exif_metadata

# Import partner tag helper
from app import get_partner_tag


def generate_articles(keywords, product_counts, post_status, schedule_date, schedule_time, posts_per_day,
                     socketio, generation_state, load_config, save_history, load_history, log_message, generate_ai_content,
                     delay_min, delay_max, REQUEST_TIMEOUT, USER_AGENTS, generate_openrouter_image=None, generate_google_image=None, search_duckduckgo_image=None, include_year_in_title=False, default_category=None, show_featured_image=True, show_reviews=False):
    """Generate articles in background"""
    try:
        generation_state['is_generating'] = True
        generation_state['progress'] = 0
        generation_state['current_article'] = 0
        generation_state['total_articles'] = len(keywords)
        generation_state['logs'] = []
        
        socketio.emit('progress', {
            'current': 0,
            'total': len(keywords),
            'percent': 0,
            'status': 'Starting...'
        })
        
        # Load config
        app_config = load_config()
        
        # Get selected WordPress site config
        def get_wp_config(config):
            wp_sites = config.get('wp_sites', [])
            selected_index = config.get('selected_wp_site', 0)
            
            if wp_sites and 0 <= selected_index < len(wp_sites):
                return wp_sites[selected_index]
            elif wp_sites:
                return wp_sites[0]  # Fallback to first site
            else:
                return {'name': 'Default Site', 'url': '', 'user': '', 'app_password': ''}
        
        wp_config = get_wp_config(app_config)
        app_config['include_year_in_title'] = include_year_in_title
        
        log_message(f"🚀 Starting generation of {len(keywords)} articles")
        
        # Calculate schedule intervals (more robust parsing + debug logs)
        schedule_intervals = []
        if post_status in ('schedule', 'future'):
            log_message(f"   🗓️ Schedule requested: date='{schedule_date}' time='{schedule_time}'")

            # Set defaults if date/time are empty
            if not schedule_date:
                tomorrow = datetime.now() + timedelta(days=1)
                schedule_date = tomorrow.strftime('%Y-%m-%d')
            schedule_time = schedule_time or '10:00'

            def try_parse(dt_str, fmt):
                try:
                    return datetime.strptime(dt_str, fmt)
                except Exception:
                    return None

            start_dt = None

            # Try common combined formats first
            combined = f"{schedule_date} {schedule_time}".strip()
            for fmt in ["%Y-%m-%d %H:%M", "%Y-%m-%d %I:%M %p", "%Y-%m-%d %I:%M%p", "%m/%d/%Y %H:%M", "%m/%d/%Y %I:%M %p", "%m/%d/%Y %I:%M%p", "%d/%m/%Y %H:%M", "%d/%m/%Y %I:%M %p", "%d/%m/%Y %I:%M%p"]:
                start_dt = try_parse(combined, fmt)
                if start_dt:
                    break

            # If combined failed, try parsing date and time separately
            if not start_dt and schedule_date:
                for date_fmt in ["%Y-%m-%d", "%m/%d/%Y", "%d-%m-%Y", "%d/%m/%Y"]:
                    date_part = try_parse(schedule_date, date_fmt)
                    if date_part:
                        # attach time
                        time_part = None
                        for time_fmt in ["%H:%M", "%I:%M %p", "%I:%M%p"]:
                            time_part = try_parse(schedule_time, time_fmt) if schedule_time else None
                            if time_part:
                                start_dt = datetime.combine(date_part.date(), time_part.time())
                                break
                        if start_dt:
                            break

            if not start_dt:
                log_message(f"   ❌ Invalid schedule format or empty date/time: '{schedule_date}' '{schedule_time}'")
                schedule_intervals = []
            else:
                # Calculate total posts and days needed
                total_posts = len(keywords)
                days_needed = (total_posts + posts_per_day - 1) // posts_per_day  # Ceiling division

                # Calculate hours available per day from start time to next day 00:00
                start_hour = start_dt.hour + start_dt.minute / 60.0
                hours_available_per_day = 24.0 - start_hour

                # Calculate interval between posts within each day
                if posts_per_day > 1:
                    hours_between_posts_per_day = hours_available_per_day / posts_per_day
                else:
                    hours_between_posts_per_day = 0

                log_message(f"📅 Scheduling {total_posts} posts: {posts_per_day} per day over {days_needed} days")
                log_message(f"   ⏰ Daily schedule: {posts_per_day} posts from {start_dt.strftime('%Y-%m-%d %H:%M')} with {hours_between_posts_per_day:.1f}h intervals")

                post_index = 0
                for day in range(days_needed):
                    day_start = start_dt + timedelta(days=day)

                    for post_in_day in range(posts_per_day):
                        if post_index >= total_posts:
                            break

                        # Calculate post time within the day
                        post_time = day_start + timedelta(hours=post_in_day * hours_between_posts_per_day)
                        schedule_intervals.append(post_time)
                        post_index += 1
        
        def emit_step_progress(step_fraction, status_text):
            if not generation_state.get('is_generating', False):
                return
            base_pct = (idx / len(keywords)) * 100.0
            chunk_pct = (1.0 / len(keywords)) * 100.0
            calc_pct = min(99, int(base_pct + (step_fraction * chunk_pct)))
            generation_state['progress'] = calc_pct
            socketio.emit('progress', {
                'current': idx + 1,
                'total': len(keywords),
                'percent': calc_pct,
                'status': status_text
            })

        # Process each keyword
        for idx, keyword_entry in enumerate(keywords):
            if not generation_state.get('is_generating', False):
                log_message("⏹ Process stopped by user")
                break
            
            # Parse keyword and categories
            if ',' in keyword_entry:
                parts = [x.strip() for x in keyword_entry.split(',')]
                keyword = parts[0]
                user_categories = parts[1:] if len(parts) > 1 else []
            else:
                keyword = keyword_entry.strip()
                user_categories = []
            
            # Add default categories for Product Roundup
            default_categories = [default_category or 'Product Roundup']
            categories = default_categories + user_categories
            # Remove duplicates while preserving order
            seen = set()
            categories = [x for x in categories if not (x in seen or seen.add(x))]
            
            count = product_counts[idx % len(product_counts)]
            
            generation_state['current_article'] = idx + 1
            emit_step_progress(0.05, f"Article {idx + 1}/{len(keywords)}: Initializing...")
            
            log_message(f"\n📝 Article {idx + 1}/{len(keywords)}")
            log_message(f"   Keyword: {keyword}")
            log_message(f"   Categories: {', '.join(categories)}")
            log_message(f"   Products: {count}")
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Process stopped by user")
                break
            
            # Scrape products
            emit_step_progress(0.20, f"Article {idx + 1}/{len(keywords)}: Scraping Amazon products...")
            log_message("   📦 Scraping products from Amazon...")
            products = scrape_amazon_products(keyword, count, log_message, generate_ai_content, delay_min, delay_max, REQUEST_TIMEOUT, USER_AGENTS, load_config)
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Process stopped by user")
                break
            
            if not products:
                log_message("   ❌ No products found")
                continue
            
            # Use provided show_reviews flag if available, else fallback to config
            show_reviews_final = show_reviews if 'show_reviews' in locals() else app_config.get('show_reviews', False)

            # Generate article
            emit_step_progress(0.60, f"Article {idx + 1}/{len(keywords)}: Writing article with AI...")
            log_message("   ⏳ Generating article with AI...")
            article_html = generate_article_with_ai(keyword, products, app_config, log_message, generate_ai_content, show_featured_image=show_featured_image, show_reviews=show_reviews_final)
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Process stopped by user")
                break
            
            if not article_html:
                log_message("   ❌ Article generation failed")
                continue
            
            # Post to WordPress
            if wp_config.get('url'):
                if not generation_state.get('is_generating', False):
                    log_message("⏹ Process stopped by user")
                    break
                emit_step_progress(0.85, f"Article {idx + 1}/{len(keywords)}: Publishing to WordPress...")
                scheduled_time = schedule_intervals[idx] if schedule_intervals else None
                log_message(f"   🔍 Posting article #{idx+1}: post_status='{post_status}', scheduled_time='{scheduled_time}'")
                wp_result = post_to_wordpress(article_html, keyword, categories, products, app_config, post_status, scheduled_time, log_message, generate_ai_content, delay_min, delay_max, show_featured_image=show_featured_image)
                if wp_result:
                    post_url, post_id, post_title = wp_result
                    log_message(f"   ✅ Posted: {post_url}")
                    
                    # Save to history
                    history = load_history()
                    history.insert(0, {
                        'title': f"Best {count} {keyword.title()}",
                        'keyword': keyword,
                        'products': count,
                        'status': 'scheduled' if post_status == 'schedule' else post_status,
                        'date': scheduled_time.strftime('%Y-%m-%d %H:%M') if scheduled_time else datetime.now().strftime('%Y-%m-%d %H:%M'),
                        'url': post_url
                    })
                    save_history(history[:100])  # Keep last 100
            
            emit_step_progress(1.0, f"Article {idx + 1}/{len(keywords)}: Completed")
        
        if generation_state.get('is_generating', False):
            generation_state['progress'] = 100
            socketio.emit('progress', {
                'current': len(keywords),
                'total': len(keywords),
                'percent': 100,
                'status': 'Completed'
            })
            log_message(f"\n✅ Generation complete!")
        
    except Exception as e:
        log_message(f"❌ Error: {str(e)}")
    finally:
        was_stopped = not generation_state.get('is_generating', True)
        generation_state['is_generating'] = False
        socketio.emit('generation_complete', {'success': not was_stopped, 'stopped': was_stopped})


def extract_customer_reviews(soup):
    """Extract customer reviews from already parsed soup"""
    reviews = []
    review_selectors = [
        '[data-hook="review-collapsed"]',
        '[data-hook="review-body"]',
        '.review-text',
        '.a-expander-content.review-text'
    ]
    
    for selector in review_selectors:
        review_elems = soup.select(selector)
        for elem in review_elems:
            text = elem.get_text().strip()
            if text and len(text) > 50:
                text = re.sub(r'\s+', ' ', text)
                reviews.append(text)
                if len(reviews) >= 2:
                    return reviews
    return reviews


def scrape_customer_reviews(asin, session, log_message, MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS):
    """Scrape 2 customer reviews from Amazon product page reviews section"""
    try:
        reviews = []
        product_url = f"https://www.amazon.com/dp/{asin}"
        
        time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))
        user_agent = random.choice(USER_AGENTS)
        session.headers['User-Agent'] = user_agent
        
        response = session.get(product_url, timeout=REQUEST_TIMEOUT)
        
        if response.status_code == 200:
            soup = BeautifulSoup(response.content, 'html.parser')
            return extract_customer_reviews(soup)
        return reviews
    except Exception:
        return []


def scrape_individual_product_worker(asin, keyword, partner_tag, log_message, MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS, referers):
    """Worker function to scrape a single product in parallel"""
    def get_new_session():
        s = requests.Session()
        s.headers.update({
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
            'Sec-Fetch-Dest': 'document',
            'Sec-Fetch-Mode': 'navigate',
            'Sec-Fetch-Site': 'none',
            'Sec-Fetch-User': '?1',
            'Cache-Control': 'max-age=0',
            'DNT': '1'
        })
        return s

    session = get_new_session()
    retry_count = 0
    max_product_retries = 4
    
    while retry_count < max_product_retries:
        try:
            time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))
            if retry_count > 0: time.sleep(25 + retry_count * 10)
            
            product_url = f"https://www.amazon.com/dp/{asin}"
            user_agent = random.choice(USER_AGENTS)
            session.headers['User-Agent'] = user_agent
            session.headers['Referer'] = random.choice(referers)
            
            response = session.get(product_url, timeout=REQUEST_TIMEOUT)
            
            html_lower = response.text.lower()
            if "robot check" in html_lower or "making sure you're not a robot" in html_lower:
                session = get_new_session()
                retry_count += 1
                time.sleep(30)
                continue
            
            if response.status_code == 200:
                soup = BeautifulSoup(response.content, 'html.parser')
                
                title = None
                for selector in [
                    '#productTitle', 
                    'span#productTitle', 
                    '#title', 
                    'meta[property="og:title"]'
                ]:
                    elem = soup.select_one(selector)
                    if elem:
                        text = elem.get('content') if selector.startswith('meta') else elem.get_text()
                        if text and len(text.strip()) > 5:
                            title = text.strip()
                            break
                
                if not title:
                    # Alternative for some pages
                    for tag in ['h1', 'h2']:
                        for el in soup.find_all(tag):
                            txt = el.get_text().strip()
                            if txt and len(txt) > 20 and not any(x in txt.lower() for x in ["robot", "sorry", "captcha"]):
                                title = txt
                                break
                        if title: break
                
                if not title:
                    retry_count += 1
                    continue

                raw_title = title
                cleaned_title = clean_product_title(raw_title)
                
                # Extract price
                price = "Check Price"
                price_elem = soup.select_one('.a-price .a-offscreen, #priceblock_ourprice, #priceblock_dealprice')
                if price_elem: price = price_elem.get_text().strip()
                
                # Extract image
                image_url = ""
                img_elem = soup.select_one('#landingImage, #imgBlkFront')
                if img_elem: image_url = img_elem.get('data-old-hires') or img_elem.get('src')
                
                local_image = ""
                if image_url: local_image = download_product_image(image_url, asin, keyword, log_message)
                
                # Features and reviews
                features = []
                for elem in soup.select('#feature-bullets li span'):
                    text = elem.get_text().strip()
                    if text and len(text) > 10: features.append(text)
                
                reviews = extract_customer_reviews(soup)
                
                return {
                    'asin': asin,
                    'title': cleaned_title,
                    'raw_title': raw_title,
                    'price': price,
                    'image': local_image,
                    'link': f"https://www.amazon.com/dp/{asin}/?tag={partner_tag}",
                    'features': features[:5],
                    'description': build_description(cleaned_title, features[:5]),
                    'reviews': reviews
                }

            elif response.status_code in [403, 503]:
                session = get_new_session()
                retry_count += 1
                time.sleep(10)
                continue
            else:
                break
                
        except Exception:
            retry_count += 1
            
    return None


def scrape_amazon_products(keyword, count, log_message, generate_ai_content, MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS, load_config):
    """Scrape real products from Amazon using working approach (product pages)"""
    try:
        products = []
        app_config = load_config()
        partner_tag = get_partner_tag(app_config)
        
        log_message(f"   🔍 Searching Amazon for: {keyword}")
        
        time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))
        
        def get_new_session():
            s = requests.Session()
            s.headers.update({
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.5',
                'Accept-Encoding': 'gzip, deflate',
                'Connection': 'keep-alive',
                'Upgrade-Insecure-Requests': '1',
                'Sec-Fetch-Dest': 'document',
                'Sec-Fetch-Mode': 'navigate',
                'Sec-Fetch-Site': 'none',
                'Sec-Fetch-User': '?1',
                'Cache-Control': 'max-age=0',
                'DNT': '1'
            })
            return s

        session = get_new_session()
        user_agent = random.choice(USER_AGENTS)
        referers = ['https://www.google.com/', 'https://www.bing.com/', 'https://www.amazon.com/']
        
        # Search with FULL KEYWORD - Try multiple pages if needed
        asins_found = []
        log_message(f"   📋 Searching Amazon with full keyword: '{keyword}'")
        
        # Try up to 3 pages to get enough ASINs
        max_pages = 3 if count > 10 else 1
        retry_count = 0
        max_retries = 3
        
        for page in range(1, max_pages + 1):
            if len(asins_found) >= count * 2:  # Get 2x requested to have buffer
                break
                
            search_url = f"https://www.amazon.com/s?k={keyword.replace(' ', '+')}&page={page}"
            
            # Retry logic for each page
            for attempt in range(max_retries):
                try:
                    # Increase delay between attempts
                    delay = (1.5 + attempt * 2) + random.uniform(0, 1)
                    time.sleep(delay)
                    
                    # Rotate user agent and referer
                    user_agent = random.choice(USER_AGENTS)
                    session.headers['User-Agent'] = user_agent
                    session.headers['Referer'] = random.choice(referers)
                    
                    log_message(f"   📄 Page {page}, Attempt {attempt + 1}: Searching...")
                    response = session.get(search_url, timeout=30, allow_redirects=True)
                    
                    html_lower = response.text.lower()
                    if response.status_code == 200 and "robot check" not in html_lower and "making sure you're not a robot" not in html_lower:
                        soup = BeautifulSoup(response.content, 'html.parser')
                        
                        # Method 1: Search results with data-asin
                        search_results = soup.find_all('div', {'data-component-type': 's-search-result'})
                        for item in search_results:
                            asin = item.get('data-asin', '').strip()
                            if asin and asin not in asins_found and len(asin) == 10:
                                asins_found.append(asin)
                        
                        # Method 2: All elements with data-asin
                        asin_elements = soup.find_all(attrs={'data-asin': True})
                        for elem in asin_elements:
                            asin = elem.get('data-asin', '').strip()
                            if asin and asin not in asins_found and len(asin) == 10:
                                asins_found.append(asin)
                        
                        # Method 3: Extract from /dp/ links
                        dp_links = soup.find_all('a', href=re.compile(r'/dp/([A-Z0-9]{10})'))
                        for link in dp_links:
                            match = re.search(r'/dp/([A-Z0-9]{10})', link['href'])
                            if match:
                                asin = match.group(1)
                                if asin not in asins_found:
                                    asins_found.append(asin)
                        
                        # Method 4: Regex search in page source
                        asin_pattern = re.compile(r'"asin":"([A-Z0-9]{10})"')
                        matches = asin_pattern.findall(response.text)
                        for asin in matches:
                            if asin not in asins_found:
                                asins_found.append(asin)
                        
                        log_message(f"   ✅ Page {page}: Found {len(asins_found)} total ASINs")
                        break  # Success, break retry loop
                        
                    elif response.status_code in [403, 503, 429] or "robot check" in html_lower:
                        status_msg = f"Status {response.status_code}" if response.status_code != 200 else "Robot Check"
                        log_message(f"   ⚠️ {status_msg} - Switch to next identity")
                        session = get_new_session()
                        time.sleep(10 + attempt * 5)
                        continue
                        
                except Exception as e:
                    log_message(f"   ⚠️ Page {page} attempt {attempt + 1} error: {str(e)[:50]}")
                    if attempt == max_retries - 1:
                        break  # Give up on this page
                    continue
            
            # If we still don't have enough ASINs, try alternative search strategies
            if len(asins_found) < count and page == max_pages:
                log_message(f"   🔄 Trying alternative search strategies...")
                
                # Try searching with quotes around the keyword
                alt_keywords = [f'"{keyword}"', f'{keyword} products', f'buy {keyword}']
                
                for alt_keyword in alt_keywords:
                    if len(asins_found) >= count:
                        break
                        
                    alt_search_url = f"https://www.amazon.com/s?k={alt_keyword.replace(' ', '+')}"
                    
                    try:
                        time.sleep(3 + random.uniform(0, 2))
                        user_agent = random.choice(USER_AGENTS)
                        session.headers['User-Agent'] = user_agent
                        
                        response = session.get(alt_search_url, timeout=30, allow_redirects=True)
                        
                        if response.status_code == 200 and "Robot Check" not in response.text:
                            soup = BeautifulSoup(response.content, 'html.parser')
                            
                            # Extract ASINs using all methods
                            search_results = soup.find_all('div', {'data-component-type': 's-search-result'})
                            for item in search_results:
                                asin = item.get('data-asin', '').strip()
                                if asin and asin not in asins_found and len(asin) == 10:
                                    asins_found.append(asin)
                            
                            asin_elements = soup.find_all(attrs={'data-asin': True})
                            for elem in asin_elements:
                                asin = elem.get('data-asin', '').strip()
                                if asin and asin not in asins_found and len(asin) == 10:
                                    asins_found.append(asin)
                            
                            dp_links = soup.find_all('a', href=re.compile(r'/dp/([A-Z0-9]{10})'))
                            for link in dp_links:
                                match = re.search(r'/dp/([A-Z0-9]{10})', link['href'])
                                if match:
                                    asin = match.group(1)
                                    if asin not in asins_found:
                                        asins_found.append(asin)
                            
                            asin_pattern = re.compile(r'"asin":"([A-Z0-9]{10})"')
                            matches = asin_pattern.findall(response.text)
                            for asin in matches:
                                if asin not in asins_found:
                                    asins_found.append(asin)
                            
                            log_message(f"   ✅ Alternative search '{alt_keyword}': Found {len(asins_found)} total ASINs")
                            
                    except Exception as e:
                        log_message(f"   ⚠️ Alternative search error: {str(e)[:50]}")
                        continue
        
        if not asins_found:
            log_message(f"   ❌ No ASINs found with primary search methods")
            
            # Last resort: Try a completely different approach with a broader search
            log_message(f"   🔄 Attempting fallback search strategy...")
            
            fallback_keywords = [
                f"{keyword} review",
                f"best {keyword}",
                f"top rated {keyword}",
                f"{keyword} comparison"
            ]
            
            for fallback_kw in fallback_keywords:
                if asins_found:  # If we found some, stop trying
                    break
                    
                try:
                    fallback_url = f"https://www.amazon.com/s?k={fallback_kw.replace(' ', '+')}&page=1"
                    time.sleep(4 + random.uniform(0, 2))
                    
                    user_agent = random.choice(USER_AGENTS)
                    session.headers['User-Agent'] = user_agent
                    
                    response = session.get(fallback_url, timeout=30, allow_redirects=True)
                    
                    if response.status_code == 200 and "Robot Check" not in response.text:
                        soup = BeautifulSoup(response.content, 'html.parser')
                        
                        # Method 1: Search results with data-asin
                        search_results = soup.find_all('div', {'data-component-type': 's-search-result'})
                        for item in search_results:
                            asin = item.get('data-asin', '').strip()
                            if asin and asin not in asins_found and len(asin) == 10:
                                asins_found.append(asin)
                        
                        asin_elements = soup.find_all(attrs={'data-asin': True})
                        for elem in asin_elements:
                            asin = elem.get('data-asin', '').strip()
                            if asin and asin not in asins_found and len(asin) == 10:
                                asins_found.append(asin)
                        
                        dp_links = soup.find_all('a', href=re.compile(r'/dp/([A-Z0-9]{10})'))
                        for link in dp_links:
                            match = re.search(r'/dp/([A-Z0-9]{10})', link['href'])
                            if match:
                                asin = match.group(1)
                                if asin and asin not in asins_found:
                                    asins_found.append(asin)
                        
                        asin_pattern = re.compile(r'"asin":"([A-Z0-9]{10})"')
                        matches = asin_pattern.findall(response.text)
                        for asin in matches:
                            if asin and asin not in asins_found:
                                asins_found.append(asin)
                        
                        if asins_found:
                            log_message(f"   ✅ Fallback search '{fallback_kw}' found {len(asins_found)} ASINs")
                            break
                            
                except Exception as e:
                    log_message(f"   ⚠️ Fallback search error: {str(e)[:50]}")
                    continue
            
            if not asins_found:
                log_message(f"   ❌ All search strategies failed")
                return []
        
        def get_new_session():
            s = requests.Session()
            s.headers.update({
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.5',
                'Accept-Encoding': 'gzip, deflate',
                'Connection': 'keep-alive',
                'Upgrade-Insecure-Requests': '1',
                'Sec-Fetch-Dest': 'document',
                'Sec-Fetch-Mode': 'navigate',
                'Sec-Fetch-Site': 'none',
                'Sec-Fetch-User': '?1',
                'Cache-Control': 'max-age=0',
                'DNT': '1'
            })
            return s

        session = get_new_session()
        referers = ['https://www.google.com/', 'https://www.bing.com/', 'https://www.amazon.com/', 'https://duckduckgo.com/']
        
        log_message(f"   📦 Found {len(asins_found)} ASINs, scraping product pages...")
        
        log_message(f"   📦 Found {len(asins_found)} ASINs, scraping top {count} product pages in parallel...")
        
        # Scrape individual product pages in parallel - Simplified like _by_asin module
        products = []
        raw_titles = []
        referers = ['https://www.google.com/', 'https://www.bing.com/', 'https://www.amazon.com/', 'https://duckduckgo.com/']
        
        # Take up to 2x requested to allow for some failures but don't use complex pool
        asins_to_scrape = asins_found[:max(count, 10)] 
        max_workers = min(5, len(asins_to_scrape)) if len(asins_to_scrape) > 0 else 0
        
        if max_workers == 0:
            return []

        log_message(f"   ⚡ Scraping up to {len(asins_to_scrape)} candidates in parallel...")
        partner_tag = get_partner_tag(app_config)
        
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_asin = {
                executor.submit(
                    scrape_individual_product_worker, 
                    asin, keyword, partner_tag, log_message, 
                    MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS, referers
                ): asin for asin in asins_to_scrape
            }
            
            for future in as_completed(future_to_asin):
                # Stop if we already have enough products
                if len(products) >= count:
                    break
                    
                asin = future_to_asin[future]
                try:
                    product = future.result()
                    if product:
                        products.append(product)
                        if 'raw_titles' not in locals():
                            raw_titles = []
                        raw_titles.append(product['raw_title'])
                        log_message(f"   ✅ Parallel Scrape: {asin} ({len(products)}/{count} found)")
                    else:
                        log_message(f"   ⚠️ Could not scrape {asin}")
                except Exception as e:
                    log_message(f"   ⚠️ Parallel Error for {asin}: {str(e)[:50]}")
        
        log_message(f"   ℹ️ Finally scraped {len(products)} out of {count} requested products")
        
        # Batch clean all product titles with a single AI request
        if products:
            cleaned_titles, table_titles = clean_product_titles_batch(raw_titles, keyword, load_config, generate_ai_content, log_message)
            
            # Update product titles with cleaned versions
            for i, product in enumerate(products):
                if i < len(cleaned_titles):
                    product['title'] = cleaned_titles[i]
                else:
                    # Fallback to manual cleaning if batch cleaning failed
                    product['title'] = clean_product_title(product['raw_title'])
                
                if i < len(table_titles):
                    product['table_title'] = table_titles[i]
                else:
                    product['table_title'] = product['title']
                
                # Update description with cleaned title
                product['description'] = build_description(product['title'], product['features'])
            
            # Remove raw_title from products (no longer needed)
            for product in products:
                if 'raw_title' in product:
                    del product['raw_title']
        
        return products
        
    except Exception as e:
        log_message(f"   ❌ Scraping error: {str(e)}")
        return []


def clean_product_title_with_ai(raw_title, keyword, load_config, generate_ai_content):
    """Clean product title using AI with rotation - keep it 12-17 words"""
    try:
        config = load_config()
        
        prompt = f"""Clean this Amazon product title. Make it natural, readable, and SEO-friendly.
Rules:
- Keep it 12-17 words maximum
- Remove junk text, special characters, and promotional words
- Keep the main product name and key features
- Make it sound natural for an article
- Focus on: {keyword}

Original title: {raw_title}

Return ONLY the cleaned title, nothing else."""

        content, api_used = generate_ai_content(prompt, config)
        
        if content:
            clean_title = content.strip()
            word_count = len(clean_title.split())
            if 12 <= word_count <= 17:
                return clean_title
        
        # Fallback to manual cleaning
        return clean_product_title(raw_title)
            
    except Exception as e:
        return clean_product_title(raw_title)


def clean_product_titles_batch(raw_titles, keyword, load_config, generate_ai_content, log_message):
    """Clean multiple product titles using a single AI request (returns both full and table titles)"""
    try:
        if not raw_titles:
            return [], []
        
        config = load_config()
        
        # Create a batch prompt with all titles
        titles_text = "\n".join([f"{i+1}. {title}" for i, title in enumerate(raw_titles)])
        
        prompt = f"""For each Amazon product title below, provide two versions:
1. FULL TITLE: SEO-friendly, natural, 12-17 words, highlights key features.
2. TABLE TITLE: Very short, containing ONLY the Brand + Model + Product Name (max 5-8 words).

Original titles:
{titles_text}

Return in this exact format:
1. [Full Title] | [Table Title]
2. [Full Title] | [Table Title]
...
Return ONLY the results, one per line, with no extra text or explanations."""

        log_message(f"   🤖 Cleaning {len(raw_titles)} titles with single AI request...")
        content, api_used = generate_ai_content(prompt, config)
        
        if content:
            # Parse the response - expect one title per line
            lines = [line.strip() for line in content.strip().split('\n') if line.strip()]
            cleaned_titles = []
            table_titles = []
            
            for line in lines:
                # Remove numbering if present (e.g., "1. Title" -> "Title")
                if '. ' in line:
                    parts = line.split('. ', 1)
                    if len(parts) == 2 and parts[0].isdigit():
                        line = parts[1]
                
                if ' | ' in line:
                    parts = line.split(' | ', 1)
                    full_t = parts[0].strip()
                    table_t = parts[1].strip()
                    cleaned_titles.append(full_t)
                    table_titles.append(table_t)
                else:
                    cleaned_titles.append(line)
                    table_titles.append(line)
            
            # Ensure we have the same number of titles
            while len(cleaned_titles) < len(raw_titles):
                idx = len(cleaned_titles)
                cleaned_titles.append(clean_product_title(raw_titles[idx]))
                table_titles.append(raw_titles[idx])
            
            log_message(f"   ✅ Successfully cleaned {len(cleaned_titles)} titles with AI")
            return cleaned_titles[:len(raw_titles)], table_titles[:len(raw_titles)]
        
        # Fallback to manual cleaning for all
        log_message(f"   ⚠️ AI cleaning failed, using manual cleaning for all titles")
        return [clean_product_title(title) for title in raw_titles], [title for title in raw_titles]
            
    except Exception as e:
        log_message(f"   ⚠️ Batch title cleaning error: {str(e)[:50]}, using manual cleaning")
        return [clean_product_title(title) for title in raw_titles], [title for title in raw_titles]


def clean_product_title(title):
    """Clean Amazon product title manually"""
    title = re.sub(r'\s+', ' ', title).strip()
    title = re.sub(r'\([^)]*\)', '', title)
    title = re.sub(r'\[[^\]]*\]', '', title)
    title = re.sub(r'[–-]\s*\d+.*$', '', title)
    if len(title) > 100:
        title = title[:100]
    return title.strip() # Removed dots per user request


def extract_high_res_image_url(soup, asin):
    """Extract highest resolution image URL from product page"""
    try:
        def extract_first_url_from_json(json_str):
            if not json_str or not json_str.strip().startswith('{'):
                return None
            try:
                import json
                # Handle potential HTML entities like &quot;
                if '&quot;' in json_str:
                    json_str = json_str.replace('&quot;', '"')
                img_dict = json.loads(json_str)
                urls = list(img_dict.keys())
                if not urls: return None
                # Often the first one is actually NOT the biggest, but we can't always tell
                # Usually we want the one with the largest resolution if keys are [w,h]
                best_url = urls[0]
                max_res = 0
                for url, res in img_dict.items():
                    if isinstance(res, list) and len(res) >= 2:
                        current_res = res[0] * res[1]
                        if current_res > max_res:
                            max_res = current_res
                            best_url = url
                return best_url
            except:
                return None

        image_url = ''
        
        # Method 1: data-old-hires attribute
        img_elem = soup.select_one('img[data-old-hires]')
        if img_elem:
            image_url = img_elem.get('data-old-hires', '')
            if image_url:
                return get_highest_resolution_url(image_url)
        
        # Method 2: Main Image with data-a-dynamic-image (VERY common now)
        img_elem = soup.select_one('#landingImage, #imgBlkFront, .a-dynamic-image, #main-image')
        if img_elem:
            dynamic_data = img_elem.get('data-a-dynamic-image', '')
            if dynamic_data:
                extracted_url = extract_first_url_from_json(dynamic_data)
                if extracted_url:
                    return get_highest_resolution_url(extracted_url)
            
            # Try other common high-res attributes
            for attr in ['data-old-hires', 'data-hi-res', 'data-src', 'src']:
                val = img_elem.get(attr, '')
                if val and 'images-amazon' in val and not val.startswith('data:'):
                    return get_highest_resolution_url(val)

        # Method 3: JavaScript hiRes/colorImages (covers various layouts including books)
        scripts = soup.find_all('script')
        for script in scripts:
            if not script.string: continue
            
            # hiRes pattern
            if 'hiRes' in script.string:
                match = re.search(r'"hiRes"\s*:\s*"([^"]+)"', script.string)
                if match:
                    url = match.group(1).replace('\\/', '/')
                    if url: return get_highest_resolution_url(url)
            
            # colorImages landing image pattern
            if 'colorImages' in script.string or 'ImageBlockATF' in script.string:
                match = re.search(r'"hiRes"\s*:\s*"([^"]+)"', script.string)
                if not match:
                    match = re.search(r'"large"\s*:\s*"([^"]+)"', script.string)
                if match:
                    url = match.group(1).replace('\\/', '/')
                    if url: return get_highest_resolution_url(url)

        # Method 4: All images for any high-res hint
        all_imgs = soup.find_all('img', attrs={'data-old-hires': True})
        if not all_imgs:
            all_imgs = soup.find_all('img', attrs={'data-a-dynamic-image': True})
            
        for img in all_imgs:
            dyn = img.get('data-a-dynamic-image', '')
            if dyn:
                url = extract_first_url_from_json(dyn)
                if url: return get_highest_resolution_url(url)
            
            hires = img.get('data-old-hires', '')
            if hires: return get_highest_resolution_url(hires)

        # Method 5: Fallback to any decent image
        img_elem = soup.select_one('.a-dynamic-image, #landingImage, #imgBlkFront, #ebooksImgBlkFront')
        if img_elem:
            src = img_elem.get('src')
            if src and not src.startswith('data:'):
                return get_highest_resolution_url(src)

        # Method 6: Look for any image in JSON data
        for script in soup.find_all('script', {'type': 'text/javascript'}):
            if script.string:
                patterns = [
                    r'"mainImage"\s*:\s*"([^"]+)"',
                    r'"largeImage"\s*:\s*"([^"]+)"',
                    r'"image"\s*:\s*"([^"]+)"',
                    r'"src"\s*:\s*"([^"]+)"'
                ]
                for pattern in patterns:
                    match = re.search(pattern, script.string)
                    if match:
                        candidate_url = match.group(1).replace('\\/', '/')
                        if candidate_url and ('jpg' in candidate_url.lower() or 'jpeg' in candidate_url.lower()):
                            return get_highest_resolution_url(candidate_url)
        
        # Method 7: Last resort - any larger image on the page
        for img in soup.find_all('img'):
            src = img.get('src', '')
            if src and 'images-amazon' in src and not any(x in src.lower() for x in ['sprite', 'icon', 'logo', 'badge', 'ad-choice', 'feedback']):
                # Filter out obvious small icons by checking for width/height attributes
                w = img.get('width', '100')
                h = img.get('height', '100')
                if w.isdigit() and h.isdigit() and int(w) > 150 and int(h) > 150:
                    return get_highest_resolution_url(src)
        
        return ''
        
    except Exception as e:
        return ''


def get_highest_resolution_url(url):
    """Convert image URL to highest resolution (700px) safely"""
    if not url:
        return url
        
    if url.startswith('//'):
        url = 'https:' + url
    elif not url.startswith('http'):
        url = 'https:' + url
        
    # Remove existing query params
    base_url = url.split('?')[0]
    
    # If it's already a high-res URL (contains _SY700_, etc.), return it
    if '_SY700_' in base_url or '_SX700_' in base_url or '_AC_UL700_' in base_url:
        return base_url

    # Amazon Image URL Patterns to replace with 700px version
    max_quality_replacements = [
        (r'_AC_UL\d+_', '_AC_UL700_'),
        (r'_SX\d+_', '_SX700_'),
        (r'_SY\d+_', '_SY700_'),
        (r'_SR\d+,\d+_', '_SR700,700_'),
        (r'_AC_SX\d+_', '_AC_SX700_'),
        (r'_AC_SY\d+_', '_AC_SY700_'),
        (r'\._SL\d+_\.', '._SL700_.')
    ]
    
    enhanced_url = base_url
    matched = False
    for pattern, replacement in max_quality_replacements:
        if re.search(pattern, enhanced_url):
            enhanced_url = re.sub(pattern, replacement, enhanced_url)
            matched = True
    
    # If no pattern matched, it might be a clean URL like image.jpg
    # Try appending the resolution hint before the extension
    if not matched and '.jpg' in enhanced_url.lower():
        # Check if it already has some other similar but unknown pattern
        if re.search(r'\._[A-Z0-9,]+_\.jpg$', enhanced_url.lower()):
            # Replace whatever pattern it has with SY700
            enhanced_url = re.sub(r'\._[A-Z0-9,]+_\.jpg$', '._SY700_.jpg', enhanced_url)
        else:
            # Just append before .jpg
            enhanced_url = enhanced_url.replace('.jpg', '._SY700_.jpg')
            enhanced_url = enhanced_url.replace('.JPG', '._SY700_.JPG')
    
    return enhanced_url


def download_product_image(image_url, asin, keyword, log_message):
    """Download and save product image with retry and fallback-to-original logic"""
    script_dir = os.path.dirname(__file__)
    
    try:
        if not image_url:
            return ''
        
        # Keep copy of original URL for fallback if enhanced fails
        original_url = image_url
        if '?' in original_url: original_url = original_url.split('?')[0] # Minimal clean
            
        def try_download(target_url, headers):
            try:
                # Basic relative handling
                if target_url.startswith('//'): target_url = 'https:' + target_url
                elif not target_url.startswith('http'): target_url = 'https://www.amazon.com' + target_url
                
                response = requests.get(target_url, headers=headers, timeout=20, stream=True)
                if response.status_code == 200:
                    content_type = response.headers.get('content-type', '').lower()
                    if 'image' in content_type:
                        content = response.content
                        if len(content) >= 1000:
                            return content
                return None
            except:
                return None

        keyword_folder = re.sub(r'[^\w\s-]', '', keyword).replace(' ', '_')
        images_dir = os.path.join(script_dir, 'images', keyword_folder, asin)
        os.makedirs(images_dir, exist_ok=True)
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.9',
            'Referer': 'https://www.amazon.com/',
        }
        
        # Attempt 1: The enhanced high-res URL
        content = try_download(image_url, headers)
        
        # Attempt 2: Fallback to original if enhanced failed (Amazon server might not support the SY700 format for this image)
        if not content and original_url != image_url:
            log_message(f"   ⚠️ High-res URL failed, trying original for {asin}...")
            content = try_download(original_url, headers)
            
        # Attempt 3: If still no content, wait and retry one last time
        if not content:
            time.sleep(2)
            content = try_download(original_url if original_url != image_url else image_url, headers)

        if content:
            # Save final image
            main_image_path = os.path.join(script_dir, 'images', f'product_{asin}.jpg')
            os.makedirs(os.path.dirname(main_image_path), exist_ok=True)
            with open(main_image_path, 'wb') as f:
                f.write(content)
            
            # Save to ASIN folder too
            asin_path = os.path.join(images_dir, 'image_0.jpg')
            with open(asin_path, 'wb') as f:
                f.write(content)
                
            log_message(f"   ✅ Image saved: {len(content)} bytes")
            return f'product_{asin}.jpg'
            
        return ''
        
    except Exception as e:
        log_message(f"   ❌ Image download error for {asin}: {str(e)[:50]}")
        return ''
        
    except Exception as e:
        log_message(f"   ❌ Image download error for {asin}: {str(e)[:50]}")
        return ''


def build_description(title, features):
    """Build product description from title and features"""
    desc_parts = [f"The {title.lower()} offers exceptional quality and performance."]
    
    if features:
        for feature in features[:3]:
            if len(feature) > 20:
                desc_parts.append(feature[:150])
    
    desc_parts.append("Perfect for daily use with outstanding durability and reliability.")
    return " ".join(desc_parts)


def generate_article_with_ai(keyword, products, config, log_message, generate_ai_content, show_featured_image=True, show_reviews=False):
    """Generate article using AI with rotation (Gemini -> OpenAI fallback)"""
    try:
        # Build review section prompt instruction
        review_instruction = ""
        if show_reviews:
            review_instruction = """
- Subheading: <h4>Customer Reviews</h4>
- Reviews section: [Include 2 real customer reviews scraped from Amazon, formatted as quotes with reviewer names if available]"""
        
        # Build detailed prompt
        prompt = rf"""
Write an SEO optimized product roundup article about "{keyword}" in the form of a listicle.

CRITICAL: Use ONLY HTML tags - NO MARKDOWN syntax at all. Do not use ##, ###, ####, *, **, or any other Markdown.

Structure:
1. Brief introduction paragraph about {keyword} (use <p> tag, DO NOT include the article title as a heading)
2. Product Comparison Table (place this right after introduction):
   <h2>Quick Product Comparison</h2>
   <div style="overflow-x: auto; margin: 20px 0; -webkit-overflow-scrolling: touch;">
   <style>
   .modern-product-table {{
       width: 100%;
       border-collapse: separate;
       border-spacing: 0;
       background: white;
       border-radius: 12px;
       overflow: hidden;
       box-shadow: 0 8px 32px rgba(0,0,0,0.1);
       font-size: 14px;
   }}
   .modern-product-table thead th {{
       background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
       color: white;
       padding: 10px 8px;
       text-align: left;
       font-weight: 600;
       font-size: 15px;
       border: none;
   }}
   .modern-product-table tbody td {{
       padding: 10px 8px;
       border-bottom: 1px solid #f0f0f0;
       vertical-align: middle;
   }}
   .modern-product-table tbody tr:last-child td {{
       border-bottom: none;
   }}
   .product-name {{
       font-weight: 600;
       color: #2d3748;
       font-size: 14px;
       line-height: 1.4;
       max-width: 300px;
   }}
   .product-name a {{
       color: inherit;
       text-decoration: none;
   }}
   .product-name a:hover {{
       color: #ff6b35 !important;
   }}
   .product-image-cell {{
       text-align: center;
       width: 80px;
   }}
   .product-image-cell img {{
       width: 60px;
       height: 60px;
       object-fit: cover;
       border-radius: 8px;
       border: 2px solid #e2e8f0;
       transition: transform 0.2s ease;
   }}
   .product-image-cell img:hover {{
       transform: scale(1.05);
   }}
   .price-button-cell {{
       text-align: center;
       width: 140px;
   }}
   .price-button {{
       display: inline-block;
       background: linear-gradient(135deg, #ff9900 0%, #ff6b35 100%);
       color: white;
       padding: 8px 12px;
       text-decoration: none !important;
       border-radius: 6px;
       font-weight: 600;
       font-size: 13px;
       box-shadow: 0 2px 8px rgba(255,153,0,0.3);
       transition: all 0.2s ease;
       white-space: nowrap;
   }}
   .price-button:hover {{
       transform: translateY(-1px);
       box-shadow: 0 4px 12px rgba(255,153,0,0.4);
   }}
   @media (max-width: 768px) {{
       .modern-product-table {{
           font-size: 13px;
       }}
       .modern-product-table thead th {{
           padding: 8px 6px;
           font-size: 14px;
       }}
       .modern-product-table tbody td {{
           padding: 8px 6px;
       }}
       .product-name {{
           font-size: 13px;
           max-width: 200px;
       }}
       .product-image-cell img {{
           width: 50px;
           height: 50px;
       }}
       .price-button {{
           padding: 6px 10px;
           font-size: 12px;
       }}
   }}
   @media (max-width: 480px) {{
       .modern-product-table {{
           font-size: 12px;
       }}
       .modern-product-table thead th {{
           padding: 6px 4px;
           font-size: 13px;
       }}
       .modern-product-table tbody td {{
           padding: 6px 4px;
       }}
       .product-name {{
           font-size: 12px;
           max-width: 150px;
       }}
       .product-image-cell {{
           width: 60px;
       }}
       .product-image-cell img {{
           width: 40px;
           height: 40px;
       }}
       .price-button-cell {{
           width: 120px;
       }}
       .price-button {{
           padding: 5px 8px;
           font-size: 11px;
       }}
   }}
   </style>
   <table class="modern-product-table">
   <thead>
   <tr>
   <th style="width: 50%;">Product</th>
   <th style="width: 20%; text-align: center;">Image</th>
   <th style="width: 30%; text-align: center;">Check Price</th>
   </tr>
   </thead>
   <tbody>"""

        # Add table rows for each product
        for i, prod in enumerate(products, 1):
            rating_display = f"⭐ {prod.get('rating', 'N/A')}/5" if prod.get('rating') else "⭐ N/A"
            product_image = prod.get('image', '')
            
            prompt += rf"""
   <tr>
   <td class="product-name"><a href="{prod['link']}" style="text-decoration: none !important; color: inherit;">{i}. {prod.get('table_title', prod['title'])}</a></td>
   <td class="product-image-cell"><a href="{prod['link']}" style="text-decoration: none !important;"><img src="{prod['image']}" alt="{prod['title'][:70]}"></a></td>
   <!-- <td style="text-align: center; font-weight: bold;">{rating_display}</td> -->
   <td class="price-button-cell"><a href="{prod['link']}" class="price-button">Check Price</a></td>
   </tr>"""

        prompt += r"""
   </tbody>
   </table>
   </div>

3. Main section heading: <h2>Our Top """ + str(len(products)) + r""" """ + keyword.title() + r""" Reviews – Expert Tested & Recommended</h2>
4. Then list each product with detailed reviews

For each product section, use this exact HTML structure:
- Add this CSS at the beginning of each product card (right after the opening div tag): <style> h3 { transition: color 0.2s ease; } h3:hover { color: #ff6b35; } </style>
- Wrap entire product in a card div with ribbon:
  <div style="position: relative; border: 1px solid #ddd; padding: 8px 15px 15px 15px; margin: 15px 0; border-radius: 8px; background: #f9f9f9;">
  NOTE: Use padding 8px 15px 15px 15px (reduced top padding to minimize gap between ribbon and title)
  * For product #1: Add this at the very start of the card div: <a href="AFFILIATE_LINK" style="text-decoration: none;"><div style="position: absolute; top: -1px; right: -1px; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 5px 15px; font-weight: bold; box-shadow: 0 2px 5px rgba(0,0,0,0.2); z-index: 10; border-radius: 0 8px 0 8px;">🏆 Best Choice</div></a>
  * For product #2: Add this at the very start of the card div: <a href="AFFILIATE_LINK" style="text-decoration: none;"><div style="position: absolute; top: -1px; right: -1px; background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%); color: white; padding: 5px 15px; font-weight: bold; box-shadow: 0 2px 5px rgba(0,0,0,0.2); z-index: 10; border-radius: 0 8px 0 8px;">⭐ Editor's Choice</div></a>
  * For product #3: Add this at the very start of the card div: <a href="AFFILIATE_LINK" style="text-decoration: none;"><div style="position: absolute; top: -1px; right: -1px; background: linear-gradient(135deg, #11998e 0%, #38ef7d 100%); color: white; padding: 5px 15px; font-weight: bold; box-shadow: 0 2px 5px rgba(0,0,0,0.2); z-index: 10; border-radius: 0 8px 0 8px;">💰 Best Budget</div></a>
- Product heading with affiliate link: <h3 style="margin: 10px 0 30px 0; padding: 0; line-height: 1.3;"><a href="AFFILIATE_LINK" style="text-decoration: none !important; color: inherit;">[number]. [Product Title]</a></h3>
- Image wrapped in affiliate link: <a href="AFFILIATE_LINK"><img src="EXACT_IMAGE_FILENAME_PROVIDED" alt="product name" style="max-width: 100%; height: auto; max-height: 350px; border-radius: 8px; display: block; margin: 0 auto;"></a>
  CRITICAL: Use ONLY the exact image filename provided in the "Image:" field. DO NOT use Amazon URLs or any other URLs.
<!-- - Rating line (immediately after image): <p id="rating-ASIN" style="text-align: center; font-size: 18px; margin: 15px 0;">[STAR] Rating: RATING_VALUE</p>
  IMPORTANT: Replace ASIN with actual product ASIN, RATING_VALUE with rating stars + number (e.g., ★★★★☆ 4.5/5) -->
- First Check Price button: <div style="text-align: center; margin-bottom: 15px;"><a href="AFFILIATE_LINK" style="display: inline-block; background: #ff9900; color: white; padding: 10px 20px; text-decoration: none !important; border-radius: 5px; margin-top: 10px;"><span style="color: white;">$</span> Check Price on Amazon</a></div>
- Brief intro paragraph: <p>intro text here (2-3 sentences only)</p>
- Subheading: <h4>Key Features That Stand Out</h4>
- Bullet list WITHOUT default bullets, using checkmark/tick (✓) at the start of each list item text (3-5 key features only)
- Subheading: <h4>Why We Recommend It</h4>
- Paragraph: <p>recommendation text (2-3 sentences)</p>
- Subheading: <h4>Best For</h4>
- Paragraph: <p>best for text (1-2 sentences)</p>
- Subheading: <h4>Pros and Cons</h4>
- Pros list: <h5>Pros:</h5><ul style="list-style-type: disc; margin-left: 20px;">[3-4 bullet points of advantages]</ul>
- Cons list: <h5>Cons:</h5><ul style="list-style-type: disc; margin-left: 20px;">[2-3 bullet points of disadvantages]</ul>{review_instruction}
- Second Check Price button (at the end of product card): <div style="text-align: center;"><a href="AFFILIATE_LINK" style="display: inline-block; background: #ff9900; color: white; padding: 10px 20px; text-decoration: none !important; border-radius: 5px; margin-top: 10px;"><span style="color: white;">$</span> Check Price on Amazon</a></div>
- Close the product card div: </div>

4. Add a buying guide section:
   <h2>Complete Buying Guide for {keyword.title()}</h2>
   <h3>Essential Factors We Consider</h3>
   <p>content</p>
   <h3>Budget Planning</h3>
   <p>content</p>
   <h3>Final Thoughts</h3>
   <p>content</p>

5. Add an FAQ section:
   <h2>Frequently Asked Questions</h2>
   <h3>Q: [Question]?</h3>
   <p>A: [Answer]</p>
   (Include 3-5 FAQs)

6. Conclusion paragraph and call to action

"""

        # Add each product with ribbon details
        for i, prod in enumerate(products, 1):
            ribbon = ""
            if i == 1:
                ribbon = f'<a href="{prod["link"]}" style="text-decoration: none;"><div style="position: absolute; top: -1px; right: -1px; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 5px 15px; font-weight: bold; box-shadow: 0 2px 5px rgba(0,0,0,0.2); z-index: 10; border-radius: 0 8px 0 8px;">🏆 Best Choice</div></a>'
            elif i == 2:
                ribbon = f'<a href="{prod["link"]}" style="text-decoration: none;"><div style="position: absolute; top: -1px; right: -1px; background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%); color: white; padding: 5px 15px; font-weight: bold; box-shadow: 0 2px 5px rgba(0,0,0,0.2); z-index: 10; border-radius: 0 8px 0 8px;">⭐ Editor\'s Choice</div></a>'
            elif i == 3:
                ribbon = f'<a href="{prod["link"]}" style="text-decoration: none;"><div style="position: absolute; top: -1px; right: -1px; background: linear-gradient(135deg, #11998e 0%, #38ef7d 100%); color: white; padding: 5px 15px; font-weight: bold; box-shadow: 0 2px 5px rgba(0,0,0,0.2); z-index: 10; border-radius: 0 8px 0 8px;">💰 Best Budget</div></a>'
            
            prompt += f"""
{i}. Title: {prod['title']}
   Ribbon HTML: {ribbon}
   Description: {prod['description']}
   Affiliate Link: {prod['link']}
   Image: {prod['image']}
   Reviews: {prod.get('reviews', [])}
"""

        prompt += rf"""
End with a conclusion paragraph and call to action.

#Writing Guidelines
Tone: Write conversationally, like sharing your experience with a friend. Use empathy, relatable anecdotes, and a natural flow to engage readers.
Readability: Keep sentences short and avoid jargon. Use simple language and concise paragraphs for a high Flesch-Kincaid Reading Ease score of 95+. Flesch-Kincaid Reading Ease = 206.835 - 1.015 x (words/sentences) - 84.6 x (syllables/words).
Authenticity: Avoid promotional language. Offer truthful insights by balancing strengths and areas for improvement.
SEO Best Practices:
Incorporate the focus keyword naturally throughout the review, especially in headings and body text.
Address related search intents by including relevant keywords naturally.
Structure content with headings, subheadings, and bullet points for easy scanning.

CRITICAL FORMATTING RULES:
1. Use ONLY HTML tags - NO MARKDOWN SYNTAX
2. Use <strong> tags to bold important keywords
3. TWO "Check Price on Amazon" buttons per product
4. Use ONLY the exact image filename provided
5. DO NOT truncate or shorten the article. Write complete, detailed content for EVERY product.
6. For Pros and Cons: Generate realistic pros and cons based on the product features and reviews. Pros should be 3-4 positive points, Cons should be 2-3 minor drawbacks.
"""

        # Conditionally add instruction for reviews if enabled
        if show_reviews:
            prompt += """
7. For Customer Reviews: Use the provided "Reviews:" data for each product. 
   - Format: Use a <blockquote> tag for each review.
   - Prefix: Start each review with "<strong>Customer Review:</strong> ".
   - Requirement: If no reviews are provided or fewer than 2, generate 2 realistic customer reviews based on the product's features.
   - Important: These should appear INSIDE the product card, exactly where the {review_instruction} placeholder is placed.
"""

        # Readability snippet is injected by app.generate_ai_content centrally to avoid duplicates

        # Use AI rotation
        content, api_used = generate_ai_content(prompt, config, topic=keyword)
        
        if content:
            # Count words in generated content
            text_only = re.sub(r'<[^>]+>', '', content)
            actual_word_count = len(text_only.split())
            
            log_message(f"   ✅ Article generated using {api_used}")
            # Optionally run a local simplification pass to further improve readability without API calls
            try:
                if config.get('readability_local_simplify', False) and READABILITY_AVAILABLE:
                    if config.get('readability_log_score', False):
                        try:
                            pre_score = readability.compute_flesch_reading_ease(content)
                            log_message(f"   📊 Readability before local simplify: {pre_score}")
                        except Exception:
                            pass
                    content = readability.local_simplify_html(content, config, log_message)
                    if config.get('readability_log_score', False):
                        try:
                            post_score = readability.compute_flesch_reading_ease(content)
                            log_message(f"   📊 Readability after local simplify: {post_score}")
                        except Exception:
                            pass
            except Exception as e:
                log_message(f"   ⚠️ Local simplify failed: {e}")
            # Readability instructions were included in the prompt where enabled; no post-rewrite to save quota
            log_message(f"   📊 Word count: {actual_word_count} words")
            
            # Add JavaScript for real-time Amazon data fetching
            asins_list = [prod['asin'] for prod in products if prod.get('asin')]
            partner_tag = get_partner_tag(config)
            
            realtime_script = f"""
<script>
// Fetch real-time product data for all products when page loads
(function() {{
    const products = {asins_list};
    const affiliateTag = '{partner_tag}';
    
    async function fetchLiveProductData(asin) {{
        try {{
            const updateTimeEl = document.getElementById('update-time-' + asin);
            if (updateTimeEl) updateTimeEl.innerHTML = '⏳ Fetching...';
            
            const amazonUrl = 'https://www.amazon.com/dp/' + asin;
            const response = await fetch('https://api.allorigins.win/raw?url=' + encodeURIComponent(amazonUrl));
            const html = await response.text();
            const parser = new DOMParser();
            const doc = parser.parseFromString(html, 'text/html');
            
            let price = null;
            const priceWhole = doc.querySelector('.a-price-whole');
            const priceFraction = doc.querySelector('.a-price-fraction');
            if (priceWhole) {{
                price = '$' + priceWhole.textContent.trim() + (priceFraction ? priceFraction.textContent.trim() : '');
            }}
            
            let rating = null;
            const ratingEl = doc.querySelector('[data-hook="average-star-rating"] .a-icon-alt');
            if (ratingEl) {{
                const match = ratingEl.textContent.match(/(\\d+\\.\\d+)/);
                if (match) rating = match[1];
            }}
            
            let reviewCount = null;
            const reviewEl = doc.querySelector('#acrCustomerReviewText');
            if (reviewEl) reviewCount = reviewEl.textContent.trim();
            
            if (price) {{
                const priceEl = document.getElementById('price-' + asin);
                if (priceEl) {{
                    priceEl.innerHTML = price;
                    priceEl.style.animation = 'pulse 0.5s';
                }}
            }}
            
            // if (rating) {{
            //     const ratingEl = document.getElementById('rating-' + asin);
            //     if (ratingEl) {{
            //         const stars = '⭐'.repeat(Math.floor(parseFloat(rating)));
            //         ratingEl.innerHTML = stars + ' ' + rating + '/5';
            //         ratingEl.style.animation = 'pulse 0.5s';
            //     }}
            // }}
            
            if (reviewCount) {{
                const reviewsEl = document.getElementById('reviews-' + asin);
                if (reviewsEl) {{
                    reviewsEl.innerHTML = reviewCount;
                    reviewsEl.style.animation = 'pulse 0.5s';
                }}
            }}
            
            if (updateTimeEl) {{
                const now = new Date();
                const timeStr = now.toLocaleString('en-US', {{ 
                    month: 'long', day: 'numeric', year: 'numeric',
                    hour: 'numeric', minute: '2-digit', hour12: true
                }});
                updateTimeEl.innerHTML = '✓ Updated: ' + timeStr;
            }}
        }} catch (error) {{
            const updateTimeEl = document.getElementById('update-time-' + asin);
            if (updateTimeEl) updateTimeEl.innerHTML = '✓ Cached data';
        }}
    }}
    
    const style = document.createElement('style');
    style.textContent = `@keyframes pulse {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.7; }} }}`;
    document.head.appendChild(style);
    
    function loadAllProducts() {{
        products.forEach((asin, index) => {{
            setTimeout(() => fetchLiveProductData(asin), index * 2000);
        }});
    }}
    
    if (document.readyState === 'loading') {{
        document.addEventListener('DOMContentLoaded', loadAllProducts);
    }} else {{
        loadAllProducts();
    }}
}})();
</script>
"""
            
            content += realtime_script
            
            return content
        else:
            log_message(f"   ❌ All AI APIs failed to generate article")
            return None
        
    except Exception as e:
        log_message(f"   ❌ AI generation error: {str(e)}")
        return None


def generate_ai_title(keyword, product_count, config, generate_ai_content, log_message):
    """Generate AI-powered article title with optional year and product count"""
    try:
        # Get config options
        include_year = config.get('include_year_in_title', False)  # Default OFF
        year = config.get('year', '2025')

        prompt = f"""Generate a compelling, SEO-optimized title for a product roundup article about "{keyword}".

Requirements:
- Maximum 80 characters (STRICT)
- Natural and engaging
- SEO-friendly
- Include the product count ({product_count}) in the title
- Do not use previous year in the title
{f"- Include the year ({year}) in the title" if include_year else ""}
- Focus on quality and expertise

Examples:
{f'"Top {product_count} {keyword.title()} for {year} – Expert Tested"' if include_year else f'"Top {product_count} {keyword.title()} That Are Worth Your Money"'}
{f'"{product_count} Best {keyword.title()} Reviewed for {year}"' if include_year else f'"{product_count} Outstanding {keyword.title()} You Should Know About"'}

Return ONLY the title, nothing else."""

        content, api_used = generate_ai_content(prompt, config)

        if content:
            title = content.strip().strip('"').strip("'")
            # Enforce length limit
            if len(title) > 80:
                title = title[:80] # Removed dots per user request
            log_message(f"   📝 AI-generated title: {title}")
            return title
        else:
            # Fallback to template-based title
            log_message("   ⚠️ AI title generation failed, using template")
            return generate_template_title(keyword, product_count, config)

    except Exception as e:
        log_message(f"   ⚠️ AI title generation error: {str(e)[:50]}, using template")
        return generate_template_title(keyword, product_count, config)


def generate_template_title(keyword, product_count, config):
    """Fallback template-based title generation"""
    year = config.get('year', '2025')
    include_year = config.get('include_year_in_title', False)

    # Different title templates for variety
    if include_year:
        title_templates = [
            f"{product_count} Best {keyword.title()} for {year} – Expert Tested",
            f"Top {product_count} {keyword.title()} That Are Worth Your Money in {year}",
            f"{product_count} {keyword.title()} You Need to See in {year}",
            f"Best {keyword.title()} Reviewed: Our Top {product_count} Picks for {year}",
            f"{product_count} Outstanding {keyword.title()} You Should Know About in {year}",
            f"The {product_count} Best {keyword.title()} on the Market Right Now",
            f"{product_count} {keyword.title()} That Actually Deliver Results in {year}",
            f"Top-Rated {keyword.title()}: Our {product_count} Expert Picks for {year}",
            f"{product_count} Best {keyword.title()} – Tested & Reviewed for {year}",
            f"Ultimate Guide: {product_count} Best {keyword.title()} Available Today",
            f"{product_count} Premium {keyword.title()} Worth Every Penny in {year}",
            f"Best {keyword.title()} of {year}: Top {product_count} Choices Revealed",
            f"Discover the Top {product_count} {keyword.title()} Shaping {year}",
            f"{product_count} Must-Have {keyword.title()} for Smart Buyers in {year}",
            f"{product_count} Game-Changing {keyword.title()} You’ll Love in {year}",
            f"Expert Guide: Top {product_count} {keyword.title()} to Buy This Year",
            f"Our Favorite {product_count} {keyword.title()} for {year} – Ranked",
            f"{product_count} High-Quality {keyword.title()} You Can Count On",
            f"Top Value: {product_count} Best {keyword.title()} Chosen by Pros",
            f"{product_count} Standout {keyword.title()} That Rise Above the Rest"
        ]
    else:
        title_templates = [
            f"{product_count} Best {keyword.title()} – Expert Tested",
            f"Top {product_count} {keyword.title()} That Are Worth Your Money",
            f"{product_count} {keyword.title()} You Need to See",
            f"Best {keyword.title()} Reviewed: Our Top {product_count} Picks",
            f"{product_count} Outstanding {keyword.title()} You Should Know About",
            f"The {product_count} Best {keyword.title()} on the Market Right Now",
            f"{product_count} {keyword.title()} That Actually Deliver Results",
            f"Top-Rated {keyword.title()}: Our {product_count} Expert Picks",
            f"{product_count} Best {keyword.title()} – Tested & Reviewed",
            f"Ultimate Guide: {product_count} Best {keyword.title()} Available Today",
            f"{product_count} Premium {keyword.title()} Worth Every Penny",
            f"Best {keyword.title()}: Top {product_count} Choices Revealed",
            f"Discover the Top {product_count} {keyword.title()}",
            f"{product_count} Must-Have {keyword.title()} for Smart Buyers",
            f"{product_count} Game-Changing {keyword.title()} You’ll Love",
            f"Expert Guide: Top {product_count} {keyword.title()} to Buy",
            f"Our Favorite {product_count} {keyword.title()} – Ranked",
            f"{product_count} High-Quality {keyword.title()} You Can Count On",
            f"Top Value: {product_count} Best {keyword.title()} Chosen by Pros",
            f"{product_count} Standout {keyword.title()} That Rise Above the Rest"
        ]

    keyword_lower = keyword.lower()
    if 'best' in keyword_lower:
        # Filter out templates that have 'Best' to avoid duplication
        available_templates = [t for t in title_templates if 'Best' not in t]
    else:
        available_templates = title_templates

    if available_templates:
        return random.choice(available_templates)
    else:
        # Fallback if no templates available
        return f"{product_count} {keyword.title()}"




def post_to_wordpress(content, keyword, categories, products, config, status, scheduled_time, log_message, generate_ai_content, delay_min, delay_max, show_featured_image=True):
    """Post to WordPress with images and scheduling"""
    try:
        # Get selected WordPress site config
        def get_wp_config(config):
            wp_sites = config.get('wp_sites', [])
            selected_index = config.get('selected_wp_site', 0)
            
            if wp_sites and 0 <= selected_index < len(wp_sites):
                return wp_sites[selected_index]
            elif wp_sites:
                return wp_sites[0]  # Fallback to first site
            else:
                return {'name': 'Default Site', 'url': '', 'user': '', 'app_password': ''}
        
        wp_config = get_wp_config(config)
        wp_url = wp_config.get('url', '').rstrip('/')
        wp_user = wp_config.get('user', '')
        wp_password = wp_config.get('app_password', '')
        
        if not all([wp_url, wp_user, wp_password]):
            log_message("   ❌ WordPress credentials missing")
            return None
        
        # Get or create categories (handle multiple)
        category_ids = []
        for category_name in categories:
            category_id = get_or_create_category(category_name, config, log_message)
            if category_id:
                category_ids.append(category_id)
        
        # Upload ALL product images to WordPress
        featured_image_id = None
        uploaded_images = {}
        
        for i, prod in enumerate(products):
            if prod.get('image'):
                time.sleep(random.uniform(delay_min, delay_max))
                # For roundup, use keyword for first image (featured) and product title for others
                metadata_text = keyword if i == 0 else prod.get('title', keyword)
                image_id = upload_image_to_wordpress(prod['image'], config, log_message, metadata_text=metadata_text)
                if image_id:
                    uploaded_images[prod['image']] = image_id
                    if not featured_image_id:  # First image becomes featured
                        featured_image_id = image_id
                        log_message(f"   ✅ Featured image uploaded: {prod['image']}")
        
        # Prepend featured image to content
        if featured_image_id and products and products[0].get('image'):
            script_dir = os.path.dirname(__file__)
            image_path = os.path.join(script_dir, 'images', products[0]['image'])
            if os.path.exists(image_path):
                try:
                    time.sleep(random.uniform(delay_min, delay_max))
                    response = requests.get(
                        f"{wp_url}/wp-json/wp/v2/media/{featured_image_id}",
                        auth=HTTPBasicAuth(wp_user, wp_password),
                        timeout=10
                    )
                    if response.status_code == 200:
                        media_url = response.json().get('source_url', '')
                        if media_url:
                            featured_img_html = f'<div style="text-align: center; margin: 30px 0;"><img src="{media_url}" alt="Featured Image" style="max-width: 400px; width: 100%; height: auto; border-radius: 12px; margin-bottom: 20px; display: block; margin-left: auto; margin-right: auto;" loading="lazy" decoding="async"></div><br>\n'
                            if show_featured_image:
                                content = featured_img_html + content
                                log_message(f"   ✅ Featured image added to post body")
                            else:
                                log_message(f"   ✅ Featured image set (not added to post body per toggle)")
                except Exception as e:
                    log_message(f"   ⚠️ Could not get media URL: {str(e)[:50]}")
        
        # Replace image filenames with WordPress media URLs in content
        for filename, image_id in uploaded_images.items():
            try:
                time.sleep(random.uniform(delay_min, delay_max))
                response = requests.get(
                    f"{wp_url}/wp-json/wp/v2/media/{image_id}",
                    auth=HTTPBasicAuth(wp_user, wp_password),
                    timeout=10
                )
                if response.status_code == 200:
                    media_url = response.json().get('source_url', '')
                    if media_url:
                        content = content.replace(f'src="{filename}"', f'src="{media_url}" loading="lazy" decoding="async"')
                        content = content.replace(f"src='{filename}'", f"src='{media_url}' loading='lazy' decoding='async'")
            except:
                pass
        
        # Generate AI-powered article title
        product_count = len(products)
        post_title = generate_ai_title(keyword, product_count, config, generate_ai_content, log_message)
        
        # Generate slug - use keyword if option is enabled
        keyword_as_post_slug = config.get('keyword_as_post_slug', False)
        if keyword_as_post_slug:
            slug = re.sub(r'[^a-z0-9]+', '-', keyword.lower()).strip('-')
            log_message(f"   ✓ Using keyword as post slug: {slug}")
        else:
            slug = re.sub(r'[^a-z0-9]+', '-', post_title.lower()).strip('-')
        
        post_data = {
            'title': post_title,
            'content': content,
            'categories': category_ids,
            'slug': slug
        }
        
        if featured_image_id:
            post_data['featured_media'] = featured_image_id
        
        # Set status and date
        # Accept both 'schedule' and WordPress-style 'future' as scheduling requests
        if status in ('schedule', 'future'):
            if scheduled_time:
                if scheduled_time <= datetime.now():
                    scheduled_time = datetime.now() + timedelta(minutes=5)
                post_data['status'] = 'future'
                post_data['date'] = scheduled_time.strftime('%Y-%m-%dT%H:%M:%S')
            else:
                # Scheduling was requested but parsing failed; schedule for ~5 minutes from now
                fallback_time = datetime.now() + timedelta(minutes=5)
                post_data['status'] = 'future'
                post_data['date'] = fallback_time.strftime('%Y-%m-%dT%H:%M:%S')
                log_message(f"   ℹ️ Scheduling fallback used: {post_data['date']} (scheduled_time was missing)")
        else:
            post_data['status'] = 'publish' if status == 'publish' else 'draft'

        # Debug: show the post payload status/date being sent (no creds)
        try:
            debug_status = post_data.get('status')
            debug_date = post_data.get('date', '')
            log_message(f"   📨 Sending to WordPress: status='{debug_status}', date='{debug_date}'")
        except Exception:
            pass
        
        time.sleep(random.uniform(delay_min, delay_max))
        delay_time = random.uniform(delay_min, delay_max)
        log_message(f"   ⏳ WordPress API delay: {delay_time:.1f}s")
        time.sleep(delay_time)
        response = requests.post(
            f"{wp_url}/wp-json/wp/v2/posts",
            json=post_data,
            auth=HTTPBasicAuth(wp_user, wp_password),
            timeout=30
        )
        
        if response.status_code in [200, 201]:
            response_data = response.json()
            post_url = response_data.get('link', '')
            post_id = response_data.get('id', 0)
            post_title = response_data.get('title', {}).get('rendered', post_title)
            return (post_url, post_id, post_title)
        else:
            log_message(f"   ❌ WordPress error: {response.status_code} - {response.text[:100]}")
            return None
            
    except Exception as e:
        log_message(f"   ❌ WordPress error: {str(e)}")
        return None


def get_or_create_category(category_name, config, log_message):
    """Get existing category or create new one"""
    try:
        # Get selected WordPress site config
        def get_wp_config(config):
            wp_sites = config.get('wp_sites', [])
            selected_index = config.get('selected_wp_site', 0)
            
            if wp_sites and 0 <= selected_index < len(wp_sites):
                return wp_sites[selected_index]
            elif wp_sites:
                return wp_sites[0]  # Fallback to first site
            else:
                return {'name': 'Default Site', 'url': '', 'user': '', 'app_password': ''}
        
        wp_config = get_wp_config(config)
        wp_url = wp_config.get('url', '').rstrip('/')
        wp_user = wp_config.get('user', '')
        wp_password = wp_config.get('app_password', '')
        
        # Search for existing category
        response = requests.get(
            f"{wp_url}/wp-json/wp/v2/categories?search={category_name}",
            auth=HTTPBasicAuth(wp_user, wp_password)
        )
        
        if response.status_code == 200:
            categories = response.json()
            for cat in categories:
                if cat['name'].lower() == category_name.lower():
                    return cat['id']
        
        # Create new category
        response = requests.post(
            f"{wp_url}/wp-json/wp/v2/categories",
            json={'name': category_name},
            auth=HTTPBasicAuth(wp_user, wp_password)
        )
        
        if response.status_code in [200, 201]:
            return response.json()['id']
        
        return None
        
    except Exception as e:
        return None




def upload_image_to_wordpress(image_filename, config, log_message, metadata_text=None):
    """Upload image to WordPress media library"""
    try:
        script_dir = os.path.dirname(__file__)
        image_path = os.path.join(script_dir, 'images', image_filename)
        
        if not os.path.exists(image_path):
            return None
        
        # Get selected WordPress site config
        def get_wp_config(config):
            wp_sites = config.get('wp_sites', [])
            selected_index = config.get('selected_wp_site', 0)
            
            if wp_sites and 0 <= selected_index < len(wp_sites):
                return wp_sites[selected_index]
            elif wp_sites:
                return wp_sites[0]  # Fallback to first site
            else:
                return {'name': 'Default Site', 'url': '', 'user': '', 'app_password': ''}
        
        wp_config = get_wp_config(config)
        wp_url = wp_config.get('url', '').rstrip('/')
        wp_user = wp_config.get('user', '')
        wp_password = wp_config.get('app_password', '')
        
        with open(image_path, 'rb') as f:
            image_data = f.read()
            
        # Optimize image (resize and convert to WebP)
        image_data = add_exif_metadata(image_data, metadata_text)
        
        # Use .webp extension for the uploaded file
        base_filename = os.path.splitext(image_filename)[0]
        upload_filename = f"{base_filename}.webp"
            
        files = {'file': (upload_filename, image_data, 'image/webp')}
        response = requests.post(
            f"{wp_url}/wp-json/wp/v2/media",
            files=files,
            auth=HTTPBasicAuth(wp_user, wp_password)
        )
        
        if response.status_code in [200, 201]:
            return response.json()['id']
        
        return None
        
    except Exception as e:
        return None
