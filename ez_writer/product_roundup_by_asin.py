"""
Product Roundup by ASIN Module - Amazon Product Roundup Article Generator by ASIN
=================================================================================

This module handles all product scraping and roundup article generation functions
for the Amazon Product Roundup by ASIN feature.
"""

import os
import re
import time
import random
import requests
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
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
                     MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS, generate_openrouter_image=None, generate_google_image=None, search_duckduckgo_image=None, include_year_in_title=False, delay_min=1.5, delay_max=3.0, default_category=None, show_featured_image=True, show_reviews=False):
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
        
        # Save include_year_in_title setting
        app_config['include_year_in_title'] = include_year_in_title
        
        log_message(f"🚀 Starting generation of {len(keywords)} articles (Product Roundup by ASIN)")
        
        # Calculate schedule intervals
        schedule_intervals = []
        if post_status in ('schedule', 'future'):
            log_message(f"   🗓️ Schedule requested: date='{schedule_date}' time='{schedule_time}'")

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
                # Fallback: schedule for ~5 minutes from now
                start_dt = datetime.now() + timedelta(minutes=5)
                log_message(f"   ℹ️ Scheduling fallback used: {start_dt.strftime('%Y-%m-%d %H:%M')} (parsing failed)")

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
            log_message(f"   ⏰ Daily schedule: {posts_per_day} posts with {hours_between_posts_per_day:.1f}h intervals")
            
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

        # Process each keyword entry
        for idx, keyword_entry in enumerate(keywords):
            if not generation_state.get('is_generating', False):
                log_message("⏹ Process stopped by user")
                break
            
            # Parse keyword, ASINs, and categories
            # Format: Keyword, ASIN1, ASIN2, ..., Category (optional)
            if '|' in keyword_entry:
                parts = [x.strip() for x in keyword_entry.split('|')]
            else:
                parts = [x.strip() for x in keyword_entry.split(',')]
            
            # Filter out empty parts
            parts = [p for p in parts if p]
            
            if len(parts) < 2:
                log_message(f"   ❌ Invalid format for entry: {keyword_entry}")
                continue
                
            keyword = parts[0]
            asins = []
            user_categories = []
            
            # Identify ASINs (10 chars, alphanumeric)
            for part in parts[1:]:
                clean_part = part.strip().upper()
                if len(clean_part) == 10 and clean_part.isalnum():
                    asins.append(clean_part)
                else:
                    user_categories.append(part)
            
            if not asins:
                log_message(f"   ❌ No valid ASINs found for entry: {keyword_entry}")
                continue
            
            count = len(asins)
            
            # Add default category and combine with user categories
            categories = [default_category if default_category else app_config.get('default_category_roundup', 'Product Roundup')] + user_categories
            seen = set()
            categories = [x for x in categories if not (x in seen or seen.add(x))]
            
            generation_state['current_article'] = idx + 1
            emit_step_progress(0.05, f"Article {idx + 1}/{len(keywords)}: Initializing...")
            
            log_message(f"\n📝 Article {idx + 1}/{len(keywords)}")
            log_message(f"   Keyword: {keyword}")
            log_message(f"   ASINs: {', '.join(asins)}")
            log_message(f"   Categories: {', '.join(categories)}")
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Process stopped by user")
                break
            
            # Scrape products by ASIN
            emit_step_progress(0.20, f"Article {idx + 1}/{len(keywords)}: Scraping Amazon products...")
            log_message(f"   📦 Scraping {count} products from Amazon by ASIN...")
            products = scrape_amazon_products_by_asin(keyword, asins, log_message, generate_ai_content, MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS, load_config, generation_state=generation_state)
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Process stopped by user")
                break
            
            if not products:
                log_message("   ❌ No products found")
                continue
            
            # Clean product titles in batch with AI (saves API calls)
            emit_step_progress(0.40, f"Article {idx + 1}/{len(keywords)}: Processing product details...")
            raw_titles = [p['raw_title'] for p in products]
            cleaned_titles, table_titles = clean_product_titles_batch(raw_titles, keyword, load_config, generate_ai_content, log_message)
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Process stopped by user")
                break
            
            # Update product titles with cleaned versions
            for i, product in enumerate(products):
                if i < len(cleaned_titles):
                    product['title'] = cleaned_titles[i]
                if i < len(table_titles):
                    product['table_title'] = table_titles[i]
                else:
                    product['table_title'] = product['title']
            
            count = len(products)
            show_reviews_final = show_reviews if 'show_reviews' in locals() else app_config.get('show_reviews', False)
            
            # Generate article
            emit_step_progress(0.65, f"Article {idx + 1}/{len(keywords)}: Writing article with AI...")
            log_message("   ⏳ Generating roundup article with AI...")
            article_html = generate_article_with_ai(keyword, products, app_config, log_message, generate_ai_content, show_featured_image=show_featured_image, show_reviews=show_reviews_final)
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Process stopped by user")
                break
            
            if not article_html:
                log_message("   ❌ Article generation failed")
                continue
            
            # Post to WordPress
            if app_config.get('wp_sites') and len(app_config.get('wp_sites', [])) > 0:
                if not generation_state.get('is_generating', False):
                    log_message("⏹ Process stopped by user")
                    break
                emit_step_progress(0.85, f"Article {idx + 1}/{len(keywords)}: Publishing to WordPress...")
                scheduled_time = schedule_intervals[idx] if schedule_intervals else None
                wp_result = post_to_wordpress(article_html, keyword, categories, products, app_config, post_status, scheduled_time, log_message, generate_ai_content, delay_min, delay_max, show_featured_image=show_featured_image, generation_state=generation_state)
                if wp_result:
                    post_url, post_id, post_title = wp_result
                    log_message(f"   ✅ Posted: {post_url}")
                    
                    history = load_history()
                    history.insert(0, {
                        'title': post_title,
                        'keyword': keyword,
                        'categories': ', '.join(categories),
                        'products': count,
                        'status': 'schedule' if post_status in ('schedule', 'future') else post_status,
                        'date': scheduled_time.strftime("%Y-%m-%d %H:%M") if scheduled_time else datetime.now().strftime("%Y-%m-%d %H:%M"),
                        'url': post_url
                    })
                    save_history(history[:100])
            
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


def scrape_amazon_products_by_asin(keyword, asins, log_message, generate_ai_content, MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS, load_config, generation_state=None):
    """Scrape specific products from Amazon by ASIN list"""
    products = []
    app_config = load_config()
    partner_tag = get_partner_tag(app_config)
    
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

    log_message(f"   ⚡ Scraping {len(asins)} products in parallel...")
    max_workers = min(5, len(asins))
    referers = [
        'https://www.google.com/',
        'https://www.bing.com/',
        'https://www.amazon.com/',
        'https://www.amazon.com/s?k=' + keyword.replace(' ', '+'),
        'https://duckduckgo.com/'
    ]
    
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_asin = {
            executor.submit(
                scrape_individual_product_worker, 
                asin, keyword, partner_tag, log_message, 
                MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS, referers
            ): asin for asin in asins
        }
        
        for future in as_completed(future_to_asin):
            if generation_state and not generation_state.get('is_generating', False):
                break
            asin = future_to_asin[future]
            try:
                product = future.result()
                if product:
                    products.append(product)
                    log_message(f"   ✅ Parallel Scrape: {asin} ({len(products)}/{len(asins)} found)")
            except Exception as e:
                log_message(f"   ⚠️ Parallel Error for {asin}: {str(e)[:50]}")
                
    return products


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
                # Clean up text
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


def clean_product_title(title):
    """Clean Amazon product title manually"""
    title = re.sub(r'\s+', ' ', title).strip()
    title = re.sub(r'\([^)]*\)', '', title)
    title = re.sub(r'\[[^\]]*\]', '', title)
    title = re.sub(r'[–-]\s*\d+.*$', '', title)
    if len(title) > 100:
        title = title[:100]
    return title.strip() # Removed dots per user request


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


def download_product_image(image_url, asin, keyword, log_message):
    """Download and save product image"""
    try:
        script_dir = os.path.dirname(__file__)
        keyword_folder = re.sub(r'[^\w\s-]', '', keyword).replace(' ', '_')
        images_dir = os.path.join(script_dir, 'images', keyword_folder, asin)
        os.makedirs(images_dir, exist_ok=True)
        
        response = requests.get(image_url, timeout=10)
        if response.status_code == 200:
            filename = f"{asin}.jpg"
            filepath = os.path.join(images_dir, filename)
            with open(filepath, 'wb') as f:
                f.write(response.content)
            return f"{keyword_folder}/{asin}/{filename}"
        return ""
    except Exception:
        return ""


def build_description(title, features):
    """Build a simple description from features"""
    if not features:
        return f"The {title} is a high-quality product designed for performance and reliability."
    return " ".join(features[:2])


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
        for i, product_item in enumerate(products, 1):
            product_image = product_item.get('image', '')
            prompt += rf"""
   <tr>
   <td class="product-name"><a href="{product_item['link']}" style="text-decoration: none !important; color: inherit;">{i}. {product_item.get('table_title', product_item['title'])}</a></td>
   <td class="product-image-cell"><a href="{product_item['link']}" style="text-decoration: none !important;"><img src="{product_item['image']}" alt="{product_item['title'][:70]}"></a></td>
   <td class="price-button-cell"><a href="{product_item['link']}" class="price-button">Check Price</a></td>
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
Readability: Keep sentences short and avoid jargon. Use simple language and concise paragraphs for a high Flesch-Kincaid Reading Ease score of 95+.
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
                    content = readability.local_simplify_html(content, config, log_message)
            except Exception as e:
                log_message(f"   ⚠️ Local simplify failed: {e}")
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
        ]
    else:
        title_templates = [
            f"{product_count} Best {keyword.title()} – Expert Tested & Reviewed",
            f"Top {product_count} {keyword.title()} That Are Worth Your Money",
            f"{product_count} {keyword.title()} You Need to See Right Now",
            f"Best {keyword.title()} Reviewed: Our Top {product_count} Picks",
            f"{product_count} Outstanding {keyword.title()} You Should Know About",
            f"The {product_count} Best {keyword.title()} on the Market",
            f"{product_count} {keyword.title()} That Actually Deliver Results",
            f"Top-Rated {keyword.title()}: Our {product_count} Expert Picks",
            f"{product_count} Best {keyword.title()} – Tested & Reviewed",
            f"Ultimate Guide: {product_count} Best {keyword.title()} Available Today",
            f"{product_count} Premium {keyword.title()} Worth Every Penny",
            f"Best {keyword.title()} of the Year: Top {product_count} Choices",
            f"Discover the Top {product_count} {keyword.title()} for Your Needs",
            f"{product_count} Must-Have {keyword.title()} for Smart Buyers",
            f"{product_count} Game-Changing {keyword.title()} You’ll Love",
            f"Expert Guide: Top {product_count} {keyword.title()} to Buy Now",
        ]
    
    return random.choice(title_templates)


def post_to_wordpress(content, keyword, categories, products, config, status, scheduled_time, log_message, generate_ai_content, delay_min=1.5, delay_max=3.0, show_featured_image=True, generation_state=None):
    """Post to WordPress"""
    try:
        if generation_state and not generation_state.get('is_generating', False):
            return None
        wp_sites = config.get('wp_sites', [])
        selected_index = config.get('selected_wp_site', 0)
        wp_config = wp_sites[selected_index] if wp_sites else {}
        
        wp_url = wp_config.get('url', '').rstrip('/')
        wp_user = wp_config.get('user', '')
        wp_password = wp_config.get('app_password', '')
        
        if not all([wp_url, wp_user, wp_password]): return None
        
        category_ids = []
        for cat_name in categories:
            cat_id = get_or_create_category(cat_name, config, log_message)
            if cat_id: category_ids.append(cat_id)
            
        featured_image_id = None
        uploaded_images = {}
        for i, prod in enumerate(products):
            if prod.get('image'):
                # For roundup: Keyword for first(featured), product title for others
                metadata_text = keyword if i == 0 else prod.get('title', keyword)
                img_id = upload_image_to_wordpress(prod['image'], config, log_message, metadata_text=metadata_text)
                if img_id:
                    uploaded_images[prod['image']] = img_id
                    if not featured_image_id: featured_image_id = img_id
        
        # Replace image filenames with WordPress media URLs in content
        for filename, image_id in uploaded_images.items():
            media_url = get_wp_media_url(image_id, wp_url, wp_user, wp_password)
            if media_url:
                content = content.replace(f'src="{filename}"', f'src="{media_url}" loading="lazy" decoding="async"')
                content = content.replace(f"src='{filename}'", f"src='{media_url}' loading='lazy' decoding='async'")
                content = content.replace(filename, media_url) # Fallback for any other occurrences
        
        post_title = generate_ai_title(keyword, len(products), config, generate_ai_content, log_message)
        
        # Generate slug - use keyword if option is enabled
        keyword_as_post_slug = config.get('keyword_as_post_slug', False)
        if keyword_as_post_slug:
            slug = re.sub(r'[^a-z0-9]+', '-', keyword.lower()).strip('-')
        else:
            slug = re.sub(r'[^a-z0-9]+', '-', post_title.lower()).strip('-')
        
        post_data = {
            'title': post_title,
            'content': content,
            'categories': category_ids,
            'slug': slug
        }
        
        if featured_image_id: post_data['featured_media'] = featured_image_id
        
        # If show_featured_image is False, hide the first product's image in the content
        if not show_featured_image and featured_image_id:
            featured_media_url = get_wp_media_url(featured_image_id, wp_url, wp_user, wp_password)
            if featured_media_url:
                # Remove the first occurrence of this image in the content
                content = content.replace(f'<img src="{featured_media_url}"', '<img style="display:none;" src="{featured_media_url}"', 1)
                post_data['content'] = content
                log_message("   ✅ First product image hidden in post body per toggle")

        # Set status and date
        if status in ('schedule', 'future'):
            if scheduled_time:
                if scheduled_time <= datetime.now():
                    scheduled_time = datetime.now() + timedelta(minutes=5)
                post_data['status'] = 'future'
                post_data['date'] = scheduled_time.strftime('%Y-%m-%dT%H:%M:%S')
            else:
                # Fallback if scheduled_time is somehow None
                fallback_time = datetime.now() + timedelta(minutes=5)
                post_data['status'] = 'future'
                post_data['date'] = fallback_time.strftime('%Y-%m-%dT%H:%M:%S')
        elif status == 'publish':
            post_data['status'] = 'publish'
        else:
            post_data['status'] = 'draft'
            
        response = requests.post(f"{wp_url}/wp-json/wp/v2/posts", json=post_data, auth=HTTPBasicAuth(wp_user, wp_password), timeout=30)
        if response.status_code in (200, 201):
            res_data = response.json()
            return res_data.get('link'), res_data.get('id'), post_title
        return None
    except Exception as e:
        log_message(f"   ❌ WordPress error: {str(e)}")
        return None


def get_or_create_category(name, config, log_message):
    """Get or create WordPress category"""
    try:
        wp_sites = config.get('wp_sites', [])
        selected_index = config.get('selected_wp_site', 0)
        wp_config = wp_sites[selected_index] if wp_sites else {}
        wp_url = wp_config.get('url', '').rstrip('/')
        wp_user = wp_config.get('user', '')
        wp_password = wp_config.get('app_password', '')
        
        # Check if exists
        response = requests.get(f"{wp_url}/wp-json/wp/v2/categories?search={name}", auth=HTTPBasicAuth(wp_user, wp_password), timeout=10)
        if response.status_code == 200:
            cats = response.json()
            for cat in cats:
                if cat['name'].lower() == name.lower():
                    return cat['id']
        
        # Create new
        response = requests.post(f"{wp_url}/wp-json/wp/v2/categories", json={'name': name}, auth=HTTPBasicAuth(wp_user, wp_password), timeout=10)
        if response.status_code in (200, 201):
            return response.json().get('id')
        return None
    except Exception:
        return None


def upload_image_to_wordpress(image_path, config, log_message, metadata_text=None):
    """Upload image to WordPress media library"""
    try:
        wp_sites = config.get('wp_sites', [])
        selected_index = config.get('selected_wp_site', 0)
        wp_config = wp_sites[selected_index] if wp_sites else {}
        wp_url = wp_config.get('url', '').rstrip('/')
        wp_user = wp_config.get('user', '')
        wp_password = wp_config.get('app_password', '')
        
        script_dir = os.path.dirname(__file__)
        full_path = os.path.join(script_dir, 'images', image_path)
        
        if not os.path.exists(full_path): return None
        
        with open(full_path, 'rb') as f:
            media_data = f.read()
            
        # Optimize image (resize and convert to WebP)
        media_data = add_exif_metadata(media_data, metadata_text)
            
        # Use .webp extension for the uploaded file
        base_filename = os.path.splitext(os.path.basename(image_path))[0]
        upload_filename = f"{base_filename}.webp"
        
        headers = {
            'Content-Type': 'image/webp',
            'Content-Disposition': f'attachment; filename={upload_filename}'
        }
        
        response = requests.post(f"{wp_url}/wp-json/wp/v2/media", data=media_data, headers=headers, auth=HTTPBasicAuth(wp_user, wp_password), timeout=30)
        if response.status_code in (200, 201):
            return response.json().get('id')
        return None
    except Exception:
        return None


def get_wp_media_url(media_id, wp_url, wp_user, wp_password):
    """Get WordPress media URL"""
    try:
        response = requests.get(f"{wp_url}/wp-json/wp/v2/media/{media_id}", auth=HTTPBasicAuth(wp_user, wp_password), timeout=10)
        if response.status_code == 200:
            return response.json().get('source_url')
        return ""
    except Exception:
        return ""
