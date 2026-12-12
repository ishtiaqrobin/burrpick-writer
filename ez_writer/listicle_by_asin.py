"""
Listicle by ASIN Module - Amazon Product Listicle Article Generator by ASIN
===========================================================================

This module handles all product scraping and listicle article generation functions
for the Amazon Product Listicle by ASIN feature.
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
                     MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS, generate_openrouter_image=None, generate_google_image=None, search_duckduckgo_image=None, include_year_in_title=False, delay_min=1.5, delay_max=3.0, default_category=None, show_featured_image=True):
    """Generate articles in background"""
    try:
        generation_state['is_generating'] = True
        generation_state['progress'] = 0
        generation_state['current_article'] = 0
        generation_state['total_articles'] = len(keywords)
        generation_state['logs'] = []
        
        # Load config
        app_config = load_config()
        
        # Save include_year_in_title setting
        app_config['include_year_in_title'] = include_year_in_title
        
        log_message(f"🚀 Starting generation of {len(keywords)} articles (Listicle by ASIN)")
        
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
            # Support both comma and pipe separators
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
            categories = [default_category if default_category else app_config.get('default_category_listicle', 'Product List')] + user_categories
            # Remove duplicates while preserving order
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
            products = scrape_amazon_products_by_asin(keyword, asins, log_message, generate_ai_content, MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS, load_config)
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Process stopped by user")
                break

            if not products:
                log_message("   ❌ No products found")
                continue
            
            # Update count to actual products found
            count = len(products)
            
            # Generate article
            emit_step_progress(0.60, f"Article {idx + 1}/{len(keywords)}: Writing article with AI...")
            log_message("   ⏳ Generating listicle article with AI...")
            article_html = generate_listicle_article(keyword, products, app_config, log_message, generate_ai_content, show_featured_image=show_featured_image)
            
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
                wp_result = post_to_wordpress(article_html, keyword, categories, products, app_config, post_status, scheduled_time, log_message, generate_ai_content, delay_min, delay_max, show_featured_image=show_featured_image)
                if wp_result:
                    post_url, post_id, post_title = wp_result
                    log_message(f"   ✅ Posted: {post_url}")
                    
                    # Save to history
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
            
            review_selectors = [
                '[data-hook="review-collapsed"]',
                '[data-hook="review-body"]',
                '.review-text',
                '.a-expander-content.review-text'
            ]
            
            for selector in review_selectors:
                review_elements = soup.select(selector)[:2]
                for elem in review_elements:
                    text = elem.get_text(strip=True)
                    if len(text) > 50:
                        reviews.append(text[:300])
                        if len(reviews) >= 2:
                            break
                if len(reviews) >= 2:
                    break
            
            if not reviews:
                reviews_url = f"https://www.amazon.com/product-reviews/{asin}"
                time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))
                response2 = session.get(reviews_url, timeout=REQUEST_TIMEOUT)
                
                if response2.status_code == 200:
                    soup2 = BeautifulSoup(response2.content, 'html.parser')
                    review_texts = soup2.find_all(text=True)
                    potential_reviews = []
                    
                    for text in review_texts:
                        text_str = str(text).strip()
                        if len(text_str) > 100 and len(text_str) < 1000 and not any(skip in text_str.lower() for skip in ['amazon', 'review', 'customer', 'rating', 'stars']):
                            potential_reviews.append(text_str)
                    
                    potential_reviews.sort(key=len, reverse=True)
                    for review in potential_reviews[:2]:
                        if len(review) > 50:
                            reviews.append(review[:300])
            
            if reviews:
                log_message(f"   ✅ Scraped {len(reviews)} reviews for {asin}")
            else:
                log_message(f"   ⚠️ No reviews found for {asin}")
        
        return reviews[:2]
        
    except Exception as e:
        log_message(f"   ⚠️ Error scraping reviews for {asin}: {str(e)[:50]}")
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
                for selector in ['#productTitle', 'span#productTitle', '#title', 'h1', 'meta[property="og:title"]']:
                    elem = soup.select_one(selector)
                    if elem:
                        text = elem.get('content') if selector.startswith('meta') else elem.get_text()
                        if text and len(text.strip()) > 5:
                            title = text.strip()
                            break
                
                if not title:
                    retry_count += 1
                    continue

                raw_title = title
                image_url = extract_high_res_image_url(soup, asin)
                if not image_url:
                    alt_img = soup.select_one('img[src*="images-amazon.com"], img[data-src*="images-amazon.com"]')
                    if alt_img:
                        image_url = alt_img.get('src') or alt_img.get('data-src', '')
                
                image_filename = ''
                if image_url:
                    image_filename = download_product_image(image_url, asin, keyword, log_message)
                
                if not image_filename:
                    break
                
                features = []
                feature_list = soup.select('#feature-bullets ul li span.a-list-item')
                for feat in feature_list[:5]:
                    text = feat.get_text(strip=True)
                    if text and len(text) > 10:
                        features.append(text)
                
                rating = None
                rating_elem = soup.select_one('[data-hook="average-star-rating"] .a-icon-alt')
                if rating_elem:
                    rating_text = rating_elem.get_text(strip=True)
                    match = re.search(r'(\d+\.?\d*)', rating_text)
                    if match:
                        rating = float(match.group(1))
                
                review_count = None
                review_elem = soup.select_one('#acrCustomerReviewText')
                if review_elem:
                    review_text = review_elem.get_text(strip=True)
                    match = re.search(r'(\d+(?:,\d+)*)', review_text)
                    if match:
                        review_count = int(match.group(1).replace(',', ''))
                
                price = None
                price_elem = soup.select_one('.a-price .a-offscreen')
                if price_elem:
                    price = price_elem.get_text(strip=True)
                
                reviews = extract_customer_reviews(soup)
                
                return {
                    'title': raw_title,
                    'raw_title': raw_title,
                    'description': build_description(raw_title, features),
                    'link': f"https://www.amazon.com/dp/{asin}?tag={partner_tag}",
                    'image': image_filename,
                    'asin': asin,
                    'rating': rating,
                    'review_count': review_count,
                    'price': price,
                    'features': features,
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


def scrape_amazon_products_by_asin(keyword, asins, log_message, generate_ai_content, MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS, load_config):
    """Scrape specific products from Amazon by ASIN"""
    try:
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
        referers = ['https://www.google.com/', 'https://www.bing.com/', 'https://www.amazon.com/']
        
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_asin = {
                executor.submit(
                    scrape_individual_product_worker, 
                    asin, keyword, partner_tag, log_message, 
                    MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS, referers
                ): asin for asin in asins
            }
            
            for future in as_completed(future_to_asin):
                asin = future_to_asin[future]
                try:
                    product = future.result()
                    if product:
                        products.append(product)
                        if 'raw_titles' not in locals():
                            raw_titles = []
                        raw_titles.append(product['raw_title'])
                        log_message(f"   ✅ Parallel Scrape: {asin} ({len(products)}/{len(asins)} found)")
                except Exception as e:
                    log_message(f"   ⚠️ Parallel Error for {asin}: {str(e)[:50]}")
        
        if products:
            cleaned_titles, table_titles = clean_product_titles_batch(raw_titles, keyword, load_config, generate_ai_content, log_message)
            for i, product in enumerate(products):
                if i < len(cleaned_titles):
                    product['title'] = cleaned_titles[i]
                    product['description'] = build_description(product['title'], product['features'])
                else:
                    product['title'] = clean_product_title(product['raw_title'])
                    product['description'] = build_description(product['title'], product['features'])
                
                if i < len(table_titles):
                    product['table_title'] = table_titles[i]
                else:
                    product['table_title'] = product['title']
                    
                if 'raw_title' in product:
                    del product['raw_title']
        
        return products
    except Exception as e:
        log_message(f"   ❌ Scraping error: {str(e)}")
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
        
        return [clean_product_title(title) for title in raw_titles], [title for title in raw_titles]
    except Exception as e:
        log_message(f"   ⚠️ Batch title cleaning error: {str(e)[:50]}")
        return [clean_product_title(title) for title in raw_titles], [title for title in raw_titles]


def extract_high_res_image_url(soup, asin):
    """Extract highest resolution image URL from product page"""
    try:
        image_url = ''
        img_elem = soup.select_one('img[data-old-hires]')
        if img_elem:
            image_url = img_elem.get('data-old-hires', '')
            if image_url: return get_highest_resolution_url(image_url)
        
        scripts = soup.find_all('script')
        for script in scripts:
            if script.string and 'hiRes' in script.string:
                match = re.search(r'"hiRes":"([^"]+)"', script.string)
                if match:
                    image_url = match.group(1).replace('\\/', '/')
                    if image_url: return get_highest_resolution_url(image_url)
                    break
        
        for script in soup.find_all('script'):
            if script.string and 'colorImages' in script.string:
                match = re.search(r'"large":"([^"]+)"', script.string)
                if match:
                    image_url = match.group(1).replace('\\/', '/')
                    if image_url: return get_highest_resolution_url(image_url)
                    break
        
        main_img = soup.select_one('#landingImage, #imgBlkFront')
        if main_img:
            image_url = main_img.get('src', '')
            if image_url: return get_highest_resolution_url(image_url)
            
        return ''
    except Exception:
        return ''


def get_highest_resolution_url(url):
    """Convert image URL to highest resolution"""
    if not url: return url
    if url.startswith('//'): url = 'https:' + url
    elif not url.startswith('http'): url = 'https:' + url
    base_url = url.split('?')[0]
    
    max_quality_replacements = [
        (r'_AC_UL\d+_', '_AC_UL700_'),
        (r'_SX\d+_', '_SX700_'),
        (r'_SY\d+_', '_SY700_'),
        (r'_SR\d+,\d+_', '_SR700,700_'),
        (r'_AC_SX\d+_', '_AC_SX700_'),
        (r'_AC_SY\d+_', '_AC_SY700_')
    ]
    
    enhanced_url = base_url
    for pattern, replacement in max_quality_replacements:
        enhanced_url = re.sub(pattern, replacement, enhanced_url)
    
    if enhanced_url == base_url and '.jpg' in enhanced_url:
        enhanced_url = enhanced_url.replace('.jpg', '_SY700_.jpg')
    
    return enhanced_url


def download_product_image(image_url, asin, keyword, log_message):
    """Download and save product image"""
    script_dir = os.path.dirname(__file__)
    try:
        keyword_folder = re.sub(r'[^\w\s-]', '', keyword).replace(' ', '_')
        images_dir = os.path.join(script_dir, 'images', keyword_folder, asin)
        os.makedirs(images_dir, exist_ok=True)
        
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        response = requests.get(image_url, headers=headers, timeout=20)
        
        if response.status_code == 200:
            image_path = os.path.join(images_dir, 'image_0.jpg')
            with open(image_path, 'wb') as f:
                f.write(response.content)
            
            main_image_path = os.path.join(script_dir, 'images', f'product_{asin}.jpg')
            os.makedirs(os.path.dirname(main_image_path), exist_ok=True)
            with open(main_image_path, 'wb') as f:
                f.write(response.content)
            
            return f'product_{asin}.jpg'
        return ''
    except Exception as e:
        log_message(f"   ❌ Image download error: {str(e)[:50]}")
        return ''


def build_description(title, features):
    """Build product description"""
    desc = f"The {title} is a top-rated choice for anyone looking for quality and performance."
    if features:
        desc += " Key features include " + ", ".join(features[:3]) + "."
    return desc


def generate_listicle_article(keyword, products, config, log_message, generate_ai_content, show_featured_image=True):
    """Generate listicle article using AI"""
    try:
        prompt = rf"""
Write an SEO optimized listicle article about "{keyword}".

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
            prompt += rf"""
   <tr>
   <td class="product-name"><a href="{prod['link']}" style="text-decoration: none !important; color: inherit;">{i}. {prod.get('table_title', prod['title'])}</a></td>
   <td class="product-image-cell"><a href="{prod['link']}" style="text-decoration: none !important;"><img src="{prod['image']}" alt="{prod['title'][:70]}"></a></td>
   <td class="price-button-cell"><a href="{prod['link']}" class="price-button">Check Price</a></td>
   </tr>"""

        prompt += r"""
   </tbody>
   </table>
   </div>

3. Main section heading: <h2>Our Top {len(products)} {keyword.title()} – Expert Tested & Recommended</h2>

3. Then list each product with detailed reviews

For each product section, use this redesigned HTML structure:
- Add this CSS at the beginning of each product card (right after the opening div tag): <style> h3 {{ transition: color 0.2s ease; }} h3:hover {{ color: #ff6b35; }} @media (max-width: 768px) {{ .product-card {{ padding: 15px !important; margin: 20px 0 !important; }} .landscape-layout {{ flex-direction: column !important; gap: 15px !important; }} .product-title {{ font-size: 20px !important; }} .key-features h4, .best-for h4 {{ font-size: 16px !important; }} .key-features p, .best-for p {{ font-size: 14px !important; }} }}</style>
- Wrap entire product in a redesigned card div with ribbon:
  <div class="product-card" style="position: relative; border: 1px solid #ddd; padding: 20px; margin: 25px 0; border-radius: 12px; background: linear-gradient(135deg, #ffffff 0%, #f8f9fa 100%); box-shadow: 0 8px 25px rgba(0,0,0,0.1); transition: transform 0.3s ease, box-shadow 0.3s ease;">
  * For product #1: Add this at the very start of the card div: <a href="AFFILIATE_LINK" style="text-decoration: none;"><div style="position: absolute; top: -1px; right: -1px; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 8px 18px; font-weight: bold; box-shadow: 0 4px 12px rgba(0,0,0,0.3); z-index: 10; border-radius: 0 12px 0 12px; font-size: 14px;">🏆 Best Choice</div></a>
  * For product #2: Add this at the very start of the card div: <a href="AFFILIATE_LINK" style="text-decoration: none;"><div style="position: absolute; top: -1px; right: -1px; background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%); color: white; padding: 8px 18px; font-weight: bold; box-shadow: 0 4px 12px rgba(0,0,0,0.3); z-index: 10; border-radius: 0 12px 0 12px; font-size: 14px;">⭐ Editor's Choice</div></a>
  * For product #3: Add this at the very start of the card div: <a href="AFFILIATE_LINK" style="text-decoration: none;"><div style="position: absolute; top: -1px; right: -1px; background: linear-gradient(135deg, #11998e 0%, #38ef7d 100%); color: white; padding: 8px 18px; font-weight: bold; box-shadow: 0 4px 12px rgba(0,0,0,0.3); z-index: 10; border-radius: 0 12px 0 12px; font-size: 14px;">💰 Best Budget</div></a>
- Product heading with affiliate link: <h3 class="product-title" style="margin: 15px 0 20px 0; padding: 0; line-height: 1.4; font-size: 24px; font-weight: 700;"><a href="AFFILIATE_LINK" style="text-decoration: none !important; color: inherit;">[number]. [Product Title]</a></h3>
- Landscape layout container: <div class="landscape-layout" style="display: flex; flex-direction: column; gap: 20px; align-items: center; margin-bottom: 20px; text-align: center;">
  - Image: <div style="flex-shrink: 0;"><a href="AFFILIATE_LINK"><img src="EXACT_IMAGE_FILENAME_PROVIDED" alt="product name" style="max-height: 250px; width: auto; border-radius: 8px; box-shadow: 0 4px 12px rgba(0,0,0,0.1);"></a></div>
  - Key features: <div class="key-features" style="width: 100%; text-align: left;">
    - Key Features subheading: <h4 style="color: #2d3748; font-size: 18px; font-weight: 600; margin: 15px 0 10px 0; border-bottom: 2px solid #ff6b35; padding-bottom: 5px;">✓ Key Features</h4>
    - Bullet list WITHOUT default bullets, using checkmark/tick (✓) at the start of each list item text (3-5 key features only)
  - Close landscape container: </div>
- Best For section below: <div class="best-for" style="margin-top: 20px; padding-top: 15px; border-top: 1px solid #eee;">
  - Best For subheading: <h4 style="color: #2d3748; font-size: 18px; font-weight: 600; margin: 0 0 10px 0; border-bottom: 2px solid #ff6b35; padding-bottom: 5px;">🎯 Best For</h4>
  - Paragraph: <p style="font-size: 16px; line-height: 1.6; margin: 0;">best for text (1-2 sentences)</p>
  - $Check Price on Amazon button centered: <div style="text-align: center; margin-top: 15px;"><a href="AFFILIATE_LINK" style="display: inline-block; background: linear-gradient(135deg, #ff9900 0%, #ff6b35 100%); color: white; padding: 10px 20px; text-decoration: none !important; border-radius: 6px; font-weight: 600; font-size: 14px; box-shadow: 0 4px 12px rgba(255,153,0,0.3); transition: transform 0.2s ease;"><span style="color: white;">🛒</span> Check Price on Amazon</a></div>
  - Close the product card div: </div>

5. Add a buying guide section:
   <h2>Complete Buying Guide for {keyword.title()}</h2>
   <h3>Essential Factors We Consider</h3>
   <p>content</p>
   <h3>Budget Planning</h3>
   <p>content</p>
   <h3>Final Thoughts</h3>
   <p>content</p>

6. Conclusion paragraph and call to action
"""

        for i, prod in enumerate(products, 1):
            ribbon = ""
            if i == 1:
                ribbon = f'<a href="{prod["link"]}" style="text-decoration: none;"><div style="position: absolute; top: -1px; right: -1px; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 8px 18px; font-weight: bold; box-shadow: 0 4px 12px rgba(0,0,0,0.3); z-index: 10; border-radius: 0 12px 0 12px; font-size: 14px;">🏆 Best Choice</div></a>'
            elif i == 2:
                ribbon = f'<a href="{prod["link"]}" style="text-decoration: none;"><div style="position: absolute; top: -1px; right: -1px; background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%); color: white; padding: 8px 18px; font-weight: bold; box-shadow: 0 4px 12px rgba(0,0,0,0.3); z-index: 10; border-radius: 0 12px 0 12px; font-size: 14px;">⭐ Editor\'s Choice</div></a>'
            elif i == 3:
                ribbon = f'<a href="{prod["link"]}" style="text-decoration: none;"><div style="position: absolute; top: -1px; right: -1px; background: linear-gradient(135deg, #11998e 0%, #38ef7d 100%); color: white; padding: 8px 18px; font-weight: bold; box-shadow: 0 4px 12px rgba(0,0,0,0.3); z-index: 10; border-radius: 0 12px 0 12px; font-size: 14px;">💰 Best Budget</div></a>'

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
3. ONE "$ Check Price on Amazon" button per product (centered after the Best For section)
4. Use ONLY the exact image filename provided
5. DO NOT truncate or shorten the article. Write complete, detailed content for EVERY product.
6. For Key Features: Generate 3-5 key features based on the product features and reviews, using checkmark (✓) at the start of each bullet, with the feature title (before the colon) wrapped in <strong> tags.
7. For Best For: Generate 1-2 sentences explaining who this product is best suited for.
8. Use the vertical layout structure exactly as specified (Layout should be vertical, not horizontal)
"""

        content, api_used = generate_ai_content(prompt, config, topic=keyword)
        if content:
            log_message(f"   ✅ Article generated using {api_used}")
            return content
        return None
    except Exception as e:
        log_message(f"   ❌ AI generation error: {str(e)}")
        return None


def generate_ai_title(keyword, product_count, config, generate_ai_content, log_message):
    """Generate AI-powered article title"""
    try:
        include_year = config.get('include_year_in_title', False)
        year = config.get('year', '2025')
        prompt = f"Generate an SEO title for '{keyword}' with {product_count} products. {f'Include {year}' if include_year else ''}. Return ONLY the title."
        content, _ = generate_ai_content(prompt, config)
        if content:
            return content.strip().strip('"')
        return f"Best {product_count} {keyword.title()}"
    except Exception:
        return f"Best {product_count} {keyword.title()}"


def post_to_wordpress(content, keyword, categories, products, config, status, scheduled_time, log_message, generate_ai_content, delay_min=1.5, delay_max=3.0, show_featured_image=True):
    """Post to WordPress"""
    try:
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
        for i, prod in enumerate(products):
            if prod.get('image'):
                # For listicle: Keyword for first(featured), product title for others
                metadata_text = keyword if i == 0 else prod.get('title', keyword)
                img_id = upload_image_to_wordpress(prod['image'], config, log_message, metadata_text=metadata_text)
                if img_id:
                    media_url = get_wp_media_url(img_id, wp_url, wp_user, wp_password)
                    if media_url:
                        # Replace only inside src attributes to be safe, adding lazy loading
                        content = content.replace(f'src="{prod["image"]}"', f'src="{media_url}" loading="lazy" decoding="async"')
                        content = content.replace(f"src='{prod['image']}'", f"src='{media_url}' loading='lazy' decoding='async'")
                        # Fallback for just the filename if not already replaced
                        content = content.replace(prod['image'], media_url)
                
                    if not featured_image_id: featured_image_id = img_id
        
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
        if not show_featured_image and products and products[0].get('image'):
            # Find the first image tag that uses the first product's image URL and hide it
            # We'll just replace the first occurrence of the image tag with an empty string or a hidden one
            # Actually, it's better to find the <img> tag and remove it.
            first_prod_image_filename = prod['image'] # Wait, prod here is from the loop above, which is the last product.
            # I should use products[0]['image']
            
        # Let's use a more robust approach: replace the first occurrence of an <img> tag that contains the media URL of the featured image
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
                post_data['status'] = 'publish'
        elif status == 'publish':
            post_data['status'] = 'publish'
        else:
            post_data['status'] = 'draft'
            
        response = requests.post(f"{wp_url}/wp-json/wp/v2/posts", json=post_data, auth=HTTPBasicAuth(wp_user, wp_password), timeout=30)
        if response.status_code in [200, 201]:
            return (response.json().get('link'), response.json().get('id'), post_title)
        return None
    except Exception as e:
        log_message(f"   ❌ WordPress error: {str(e)}")
        return None


def get_wp_media_url(media_id, wp_url, user, password):
    try:
        res = requests.get(f"{wp_url}/wp-json/wp/v2/media/{media_id}", auth=HTTPBasicAuth(user, password), timeout=10)
        return res.json().get('source_url', '')
    except: return ''


def get_or_create_category(name, config, log_message):
    try:
        wp_sites = config.get('wp_sites', [])
        selected_index = config.get('selected_wp_site', 0)
        wp_config = wp_sites[selected_index]
        wp_url = wp_config['url'].rstrip('/')
        auth = HTTPBasicAuth(wp_config['user'], wp_config['app_password'])
        
        res = requests.get(f"{wp_url}/wp-json/wp/v2/categories?search={name}", auth=auth)
        if res.status_code == 200 and res.json():
            for cat in res.json():
                if cat['name'].lower() == name.lower(): return cat['id']
        
        res = requests.post(f"{wp_url}/wp-json/wp/v2/categories", json={'name': name}, auth=auth)
        return res.json().get('id') if res.status_code in [200, 201] else None
    except: return None


def upload_image_to_wordpress(filename, config, log_message, metadata_text=None):
    try:
        script_dir = os.path.dirname(__file__)
        path = os.path.join(script_dir, 'images', filename)
        if not os.path.exists(path): return None
        
        wp_sites = config.get('wp_sites', [])
        selected_index = config.get('selected_wp_site', 0)
        wp_config = wp_sites[selected_index]
        wp_url = wp_config['url'].rstrip('/')
        auth = HTTPBasicAuth(wp_config['user'], wp_config['app_password'])
        
        with open(path, 'rb') as f:
            image_data = f.read()
            
        # Optimize image (resize and convert to WebP)
        image_data = add_exif_metadata(image_data, metadata_text)
            
        # Use .webp extension for the uploaded file
        base_filename = os.path.splitext(filename)[0]
        upload_filename = f"{base_filename}.webp"
            
        res = requests.post(f"{wp_url}/wp-json/wp/v2/media", files={'file': (upload_filename, image_data, 'image/webp')}, auth=auth)
        return res.json().get('id') if res.status_code in [200, 201] else None
    except: return None
