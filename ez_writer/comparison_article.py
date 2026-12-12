"""
Comparison Article Generator Module
Generates comparison articles between two Amazon products
"""

import os
import re
import time
import random
import requests
import base64
from datetime import datetime, timedelta
from bs4 import BeautifulSoup
from image_utils import add_exif_metadata, create_comparison_featured_image
import readability

def get_new_session():
    """Create a fresh session with rotated headers and identity"""
    from app import USER_AGENTS 
    uas = [
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36',
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36',
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:122.0) Gecko/20100101 Firefox/122.0'
    ]
    ua = random.choice(uas)
    session = requests.Session()
    session.headers.update({
        'User-Agent': ua,
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.9',
        'Accept-Encoding': 'gzip, deflate, br',
        'DNT': '1',
        'Connection': 'keep-alive',
        'Upgrade-Insecure-Requests': '1',
        'Sec-Fetch-Dest': 'document',
        'Sec-Fetch-Mode': 'navigate',
        'Sec-Fetch-Site': 'none',
        'Sec-Fetch-User': '?1',
        'Cache-Control': 'max-age=0'
    })
    return session

def extract_customer_reviews_from_soup(soup):
    """Extract review snippets from the product page soup"""
    reviews = []
    review_selectors = [
        '[data-hook="review-collapsed"]',
        '[data-hook="review-body"]',
        '.review-text',
        '.a-expander-content.review-text'
    ]
    for selector in review_selectors:
        elements = soup.select(selector)
        for elem in elements:
            text = elem.get_text(strip=True)
            if len(text) > 50 and text not in reviews:
                reviews.append(text[:500])
        if len(reviews) >= 5: break
    return reviews[:3]

# Import partner tag helper
from app import get_partner_tag


def scrape_customer_reviews(asin, session, log_message, MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS):
    """Scrape 2-3 customer reviews from Amazon product page reviews section"""
    try:
        reviews = []
        # Try the main product page first, as it might have some reviews
        product_url = f"https://www.amazon.com/dp/{asin}"
        
        time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))
        user_agent = random.choice(USER_AGENTS)
        session.headers['User-Agent'] = user_agent
        
        response = session.get(product_url, timeout=REQUEST_TIMEOUT)
        
        if response.status_code == 200:
            soup = BeautifulSoup(response.content, 'html.parser')
            
            # Look for reviews in the product page
            review_selectors = [
                '[data-hook="review-collapsed"]',
                '[data-hook="review-body"]',
                '.review-text',
                '.a-expander-content.review-text'
            ]
            
            for selector in review_selectors:
                review_elements = soup.select(selector)[:3]
                for elem in review_elements:
                    text = elem.get_text(strip=True)
                    if len(text) > 50:
                        reviews.append(text[:300])
                        if len(reviews) >= 3:
                            break
                if len(reviews) >= 3:
                    break
            
            # If no reviews found, try the reviews page
            if not reviews:
                reviews_url = f"https://www.amazon.com/product-reviews/{asin}"
                time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))
                response2 = session.get(reviews_url, timeout=REQUEST_TIMEOUT)
                
                if response2.status_code == 200:
                    soup2 = BeautifulSoup(response2.content, 'html.parser')
                    
                    # Try different selectors
                    review_texts = soup2.find_all(text=True)
                    potential_reviews = []
                    
                    for text in review_texts:
                        text_str = str(text).strip()
                        if len(text_str) > 100 and len(text_str) < 1000 and not any(skip in text_str.lower() for skip in ['amazon', 'review', 'customer', 'rating', 'stars']):
                            potential_reviews.append(text_str)
                    
                    # Take the longest ones as reviews
                    potential_reviews.sort(key=len, reverse=True)
                    for review in potential_reviews[:3]:
                        if len(review) > 50:
                            reviews.append(review[:300])
            
            if reviews:
                log_message(f"      ✅ Scraped {len(reviews)} reviews for {asin}")
            else:
                log_message(f"      ⚠️ No reviews found for {asin}")
        
        return reviews[:3]  # Return up to 3 reviews
        
    except Exception as e:
        log_message(f"      ⚠️ Error scraping reviews for {asin}: {str(e)[:50]}")
        return []


def generate_articles(keywords, post_status, schedule_date, schedule_time, posts_per_day, word_count,
                     socketio, generation_state, load_config, save_history, load_history, log_message, generate_ai_content,
                     MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS, generate_openrouter_image=None, generate_google_image=None, search_duckduckgo_image=None, delay_min=1.5, delay_max=3.0, default_category=None, year=None, include_year_in_title=False, show_featured_image=True):
    """
    Generate comparison articles between two Amazon products
    keywords: List of dicts with format: {'asin1': 'B08...', 'asin2': 'B09...', 'category': 'Product Comparison'}
    """
    try:
        generation_state['is_generating'] = True
        generation_state['logs'] = []
        generation_state['progress'] = 0
        generation_state['current_article'] = 0
        generation_state['total_articles'] = len(keywords)
        
        app_config = load_config()
        
        # Save include_year_in_title setting
        app_config['include_year_in_title'] = include_year_in_title
        
        log_message("="*60)
        log_message("🔄 Starting Comparison Article Generation")
        log_message(f"📊 Total comparisons to generate: {len(keywords)}")
        log_message(f"📝 Target word count: {word_count} words")
        log_message(f"📮 Post status: {post_status}")
        if post_status in ('schedule', 'future'):
            log_message(f"📅 Scheduling: {posts_per_day} posts/day starting {schedule_date} at {schedule_time}")
        log_message("="*60)
        
        # Calculate scheduling
        scheduled_times = []
        if post_status in ('schedule', 'future'):
            log_message(f"   🗓️ Schedule requested: date='{schedule_date}' time='{schedule_time}'")

            if not schedule_date:
                tomorrow = datetime.now() + timedelta(days=1)
                schedule_date = tomorrow.strftime('%Y-%m-%d')
                schedule_time = schedule_time or '10:00'
                log_message(f"   No schedule date provided, defaulting to tomorrow {schedule_date} at {schedule_time}")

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

            log_message(f"📅 Scheduling {total_posts} comparisons: {posts_per_day} per day over {days_needed} days")
            log_message(f"   ⏰ Daily schedule: {posts_per_day} posts with {hours_between_posts_per_day:.1f}h intervals")

            post_index = 0
            for day in range(days_needed):
                day_start = start_dt + timedelta(days=day)

                for post_in_day in range(posts_per_day):
                    if post_index >= total_posts:
                        break

                    # Calculate post time within the day
                    post_time = day_start + timedelta(hours=post_in_day * hours_between_posts_per_day)
                    scheduled_times.append(post_time)
                    post_index += 1
        
        def emit_step_progress(step_fraction, status_text):
            if not generation_state.get('is_generating', False):
                return
            base_pct = ((idx - 1) / len(keywords)) * 100.0
            chunk_pct = (1.0 / len(keywords)) * 100.0
            calc_pct = min(99, int(base_pct + (step_fraction * chunk_pct)))
            generation_state['progress'] = calc_pct
            socketio.emit('progress', {
                'current': idx,
                'total': len(keywords),
                'percent': calc_pct,
                'status': status_text
            })

        # Process each ASIN pair
        for idx, pair_data in enumerate(keywords, 1):
            if not generation_state.get('is_generating', False):
                log_message("⏹ Generation stopped by user")
                break
            
            generation_state['current_article'] = idx
            
            asin1 = pair_data.get('asin1', '').strip()
            asin2 = pair_data.get('asin2', '').strip()
            user_categories = pair_data.get('category', '').strip()
            
            # Add default category and combine with user categories
            default_category_value = default_category if default_category else app_config.get('default_category_comparison_article', 'Comparison')
            categories = [default_category_value]
            if user_categories:
                # Split by comma if multiple categories provided
                user_cat_list = [cat.strip() for cat in user_categories.split(',') if cat.strip()]
                categories.extend(user_cat_list)
            # Remove duplicates while preserving order
            categories = list(dict.fromkeys(categories))
            
            category = categories[0]  # Keep backward compatibility for some functions
            
            emit_step_progress(0.05, f"Comparison {idx}/{len(keywords)}: Initializing {asin1} vs {asin2}...")
            log_message(f"\n{'='*60}")
            log_message(f"📝 Comparison {idx}/{len(keywords)}: {asin1} vs {asin2}")
            log_message(f"📁 Categories: {', '.join(categories)}")
            log_message(f"{'='*60}")
            
            if not asin1 or not asin2:
                log_message(f"   ❌ Both ASINs required")
                continue
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Generation stopped by user")
                break

            log_message(f"   🔍 Product 1 ASIN: {asin1}")
            log_message(f"   🔍 Product 2 ASIN: {asin2}")
            
            # Scrape both products
            emit_step_progress(0.20, f"Comparison {idx}/{len(keywords)}: Scraping products...")
            log_message(f"   📦 Scraping product information...")
            product1 = scrape_product(asin1, app_config, log_message, MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS)
            if not product1:
                log_message(f"   ❌ Failed to scrape Product 1: {asin1}")
                continue
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Generation stopped by user")
                break

            time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))
            
            product2 = scrape_product(asin2, app_config, log_message, MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS)
            if not product2:
                log_message(f"   ❌ Failed to scrape Product 2: {asin2}")
                continue
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Generation stopped by user")
                break

            log_message(f"   ✅ Product 1: {product1['title'][:50]}...")
            log_message(f"   ✅ Product 2: {product2['title'][:50]}...")
            
            # Generate comparison article
            emit_step_progress(0.60, f"Comparison {idx}/{len(keywords)}: Generating comparison article with AI...")
            log_message(f"   🤖 Generating comparison article with AI...")
            result = generate_comparison_article(product1, product2, categories, app_config, word_count, log_message, generate_ai_content, year, show_featured_image=show_featured_image)
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Generation stopped by user")
                break

            if not result:
                log_message(f"   ❌ Failed to generate article")
                continue
            
            # Unpack title and content
            comparison_title, article_html = result
            
            # Download images
            log_message(f"   🖼️ Downloading product images...")
            images_dir = os.path.join(os.path.dirname(__file__), 'images', 'comparisons', f"{asin1}_vs_{asin2}")
            os.makedirs(images_dir, exist_ok=True)
            
            image1_path = download_image(product1['image'], images_dir, f"{asin1}.jpg", log_message)
            image2_path = download_image(product2['image'], images_dir, f"{asin2}.jpg", log_message)
            
            if not image1_path:
                log_message(f"   ⚠️ Failed to download Product 1 image")
            if not image2_path:
                log_message(f"   ⚠️ Failed to download Product 2 image")
            
            # Post to WordPress
            if not generation_state.get('is_generating', False):
                log_message("⏹ Generation stopped by user")
                break

            emit_step_progress(0.85, f"Comparison {idx}/{len(keywords)}: Publishing to WordPress...")
            scheduled_time = scheduled_times[idx-1] if scheduled_times else None
            log_message(f"   📤 Posting to WordPress...")
            log_message(f"   🔍 Posting article #{idx}: post_status='{post_status}', scheduled_time='{scheduled_time}'")
            
            wp_result = post_to_wordpress(
                article_html, comparison_title, product1, product2, app_config, post_status, 
                scheduled_time, image1_path, image2_path, categories, log_message, generate_ai_content, delay_min, delay_max,
                show_featured_image=show_featured_image
            )
            
            if wp_result:
                post_id, post_url = wp_result
                log_message(f"   ✅ Successfully posted! Post ID: {post_id}")
                log_message(f"   🔗 URL: {post_url}")
                
                # Save to history
                history = load_history()
                history.insert(0, {
                    'id': post_id,
                    'title': comparison_title,  # Use the generated short title
                    'keyword': f"{asin1}, {asin2}",  # Use ASIN pair as keyword
                    'type': 'Comparison',
                    'category': ', '.join(categories),
                    'status': post_status,
                    'url': post_url,
                    'date': scheduled_time.strftime('%Y-%m-%d %H:%M') if scheduled_time else datetime.now().strftime('%Y-%m-%d %H:%M'),
                    'word_count': len(re.sub(r'<[^>]+>', '', article_html).split()),
                    'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                })
                save_history(history)
            else:
                log_message(f"   ❌ Failed to post to WordPress")
            
            emit_step_progress(1.0, f"Comparison {idx}/{len(keywords)}: Completed")

            # Add delay between articles
            if idx < len(keywords):
                delay = random.uniform(MIN_DELAY * 2, MAX_DELAY * 2)
                log_message(f"   ⏳ Waiting {delay:.1f}s before next comparison...")
                time.sleep(delay)
        
        if generation_state.get('is_generating', False):
            generation_state['progress'] = 100
            socketio.emit('progress', {
                'current': len(keywords),
                'total': len(keywords),
                'percent': 100,
                'status': 'Completed'
            })
            log_message("\n" + "="*60)
            log_message("✅ Comparison article generation completed!")
            log_message("="*60)
        
    except Exception as e:
        log_message(f"❌ Error in article generation: {str(e)}")
        import traceback
        traceback.print_exc()
    finally:
        was_stopped = not generation_state.get('is_generating', True)
        generation_state['is_generating'] = False
        socketio.emit('generation_complete', {'success': not was_stopped, 'stopped': was_stopped})


def scrape_product(asin, config, log_message, MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS):
    """Scrape product data from Amazon using robust methods"""
    try:
        amazon_url = f"https://www.amazon.com/dp/{asin}?th=1&psc=1"
        retry_count = 0
        success = False
        soup = None
        while retry_count < 3 and not success:
            try:
                session = get_new_session()
                session.headers['Referer'] = "https://www.google.com/"
                wait_time = random.uniform(5.0, 10.0) + (retry_count * 25)
                time.sleep(wait_time)
                response = session.get(amazon_url, timeout=REQUEST_TIMEOUT)
                if response.status_code != 200 or "robot check" in response.text.lower() or "captcha" in response.text.lower():
                    log_message(f"      ⚠️ Block for {asin}, rotating identity...")
                    retry_count += 1
                    time.sleep(30)
                    continue
                soup = BeautifulSoup(response.content, 'html.parser')
                success = True
            except:
                retry_count += 1
                time.sleep(10)
        if not soup: return None
        
        # 1. Title Extraction
        title = None
        for sel in ['#productTitle', 'span#productTitle', '#title', 'h1#title', 'h1']:
            elem = soup.select_one(sel)
            if elem and elem.get_text().strip():
                title = elem.get_text().strip()
                break
        if not title: 
            # Fallback to meta tags
            meta_title = soup.find('meta', {'name': 'title'}) or soup.find('meta', {'property': 'og:title'})
            if meta_title and meta_title.get('content'):
                title = meta_title['content'].split(' - Amazon')[0].strip()
        
        if not title: return None
        title = re.sub(r'\s+', ' ', title).strip()
        title = re.sub(r'\(.*?\)|\[.*?\]', '', title).strip()
        title = title[:80] # Clean truncation, no dots
        
        # 2. Image
        image_url = ""
        img_elem = soup.select_one('#landingImage, #imgBlkFront, .a-dynamic-image')
        if img_elem:
            image_url = img_elem.get('src') or img_elem.get('data-old-hires', '')
            if 'data:image' in image_url: image_url = ""
            if image_url and '._' in image_url:
                image_url = image_url.split('._')[0] + '.jpg'
        
        # 3. Features
        feature_elems = soup.select('#feature-bullets ul li span.a-list-item')
        features = [f.get_text().strip() for f in feature_elems if f.get_text().strip()]
        
        # 4. Description
        description = ""
        desc_elem = soup.find('div', {'id': 'productDescription'})
        if desc_elem:
            description = desc_elem.get_text(strip=True)[:500]
            
        # 5. Reviews
        reviews = extract_customer_reviews_from_soup(soup)
        
        partner_tag = get_partner_tag(config)
        return {
            'asin': asin,
            'title': title,
            'image': image_url,
            'link': f"https://www.amazon.com/dp/{asin}?tag={partner_tag}",
            'features': features[:8],
            'description': description,
            'reviews': reviews
        }
    except Exception as e:
        log_message(f"      ❌ Error scraping {asin}: {str(e)}")
        return None


def generate_comparison_article(product1, product2, categories, config, word_count, log_message, generate_ai_content, year=None, show_featured_image=True):
    """Generate comparison article using AI"""
    try:
        # Extract category for use in prompts
        category = categories[0] if categories else 'Product Comparison'
        
        # Get include_year_in_title setting
        include_year = config.get('include_year_in_title', False)
        
        # Use provided year or fallback to config/default
        if not year:
            year = config.get('year', '2025')
        
        # First, generate an SEO-optimized title
        # Extract short brand names and product types for concise title
        def extract_short_name(full_title):
            """Extract brand and key product type from long product title"""
            # Split by common delimiters
            parts = full_title.split(',')[0].split('-')[0].split('|')[0].strip()
            # Take first 3-4 words (usually brand + product type)
            words = parts.split()[:4]
            short_name = ' '.join(words)
            # Remove sizes, quantities, colors in parentheses
            short_name = re.sub(r'\([^)]*\)', '', short_name).strip()
            return short_name
        
        product1_short = extract_short_name(product1['title'])
        product2_short = extract_short_name(product2['title'])
        
        if include_year:
            title_prompt = f"""Generate a SHORT, compelling comparison article title for these two products:

Product 1: {product1_short}
Product 2: {product2_short}
Category: {category if category != 'Product Comparison' else 'products'}

Requirements:
- Maximum 60 characters (STRICT)
- Use format: "[Brand1 Product] vs [Brand2 Product]" or "[Product Type] Comparison: [Brand1] vs [Brand2]"
- Include year {year} if space allows
- Natural and engaging
- SEO-friendly

Examples:
- "Typhur Air Fryer vs Nuwave Brio Plus {year}"
- "Gaming Mouse Showdown: Logitech vs Razer"
- "Sony WH-1000XM5 vs Bose QC45: Best Headphones?"

Return only the title, nothing else."""
        else:
            title_prompt = f"""Generate a SHORT, compelling comparison article title for these two products:

Product 1: {product1_short}
Product 2: {product2_short}
Category: {category if category != 'Product Comparison' else 'products'}

Requirements:
- Maximum 60 characters (STRICT)
- Use format: "[Brand1 Product] vs [Brand2 Product]" or "[Product Type] Comparison: [Brand1] vs [Brand2]"
- Natural and engaging
- SEO-friendly

Examples:
- "Typhur Air Fryer vs Nuwave Brio Plus"
- "Gaming Mouse Showdown: Logitech vs Razer"
- "Sony WH-1000XM5 vs Bose QC45: Best Headphones?"

Return only the title, nothing else."""

        title, _ = generate_ai_content(title_prompt, config)
        if not title:
            # Fallback: Create short title manually
            if include_year:
                title = f"{product1_short} vs {product2_short} {year}"
            else:
                title = f"{product1_short} vs {product2_short}"
            if len(title) > 60:
                # If still too long, use even shorter version
                brand1 = product1_short.split()[0]
                brand2 = product2_short.split()[0]
                title = f"{brand1} vs {brand2}: {category} Comparison 2025"
        else:
            title = title.strip().strip('"').strip("'")
            # Enforce length limit
            if len(title) > 80:
                title = title[:80] # Removed dots per user request
        
        log_message(f"      📝 Title: {title} ({len(title)} chars)")
        
        # Generate comparison content
        prompt = f"""Write a comprehensive, engaging comparison article between these two Amazon products.

TITLE: {title}
**IMPORTANT: Do NOT include the title as a heading in the article content. WordPress will display the title separately. Start directly with the introduction paragraph.**

PRODUCT 1:
Full Title: {product1['title']}
Short Name: {product1_short} (USE THIS SHORT NAME in all H2 headers and throughout content)
ASIN: {product1['asin']}
Features:
{chr(10).join(['- ' + f for f in product1['features']])}
Customer Reviews: {product1.get('reviews', [])}
Affiliate Link: {product1['link']}
Image Filename: {product1['asin']}.jpg

PRODUCT 2:
Full Title: {product2['title']}
Short Name: {product2_short} (USE THIS SHORT NAME in all H2 headers and throughout content)
ASIN: {product2['asin']}
Features:
{chr(10).join(['- ' + f for f in product2['features']])}
Customer Reviews: {product2.get('reviews', [])}
Affiliate Link: {product2['link']}
Image Filename: {product2['asin']}.jpg

CRITICAL WORD COUNT: The article MUST be {word_count} words. This is MANDATORY. Write complete, detailed content.

IMPORTANT: Use the SHORT NAMES ({product1_short} and {product2_short}) in all section headers and content.
Only use full titles in image alt text and first mention in introduction.

ARTICLE STRUCTURE:
1. Hero Images Section (at the very top, before introduction)
   (LEAVE THIS SECTION OUT - DO NOT INCLUDE IN CONTENT. WordPress will use the featured VS image separately.)

2. Introduction (2-3 paragraphs)
   - Brief overview of both products
   - Why this comparison matters
   - What readers will learn

3. Quick Comparison Table (Make it ATTRACTIVE with modern styling!)
   <div style="overflow-x: auto; margin: 30px 0; box-shadow: 0 4px 6px rgba(0,0,0,0.1); border-radius: 10px;">
   <table style="width: 100%; border-collapse: collapse; border-radius: 10px; overflow: hidden;">
   <thead>
   <tr style="background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);">
   <th style="padding: 18px 15px; color: white; font-weight: 600; text-align: left; font-size: 16px; border-bottom: 3px solid #fff;">Feature</th>
   <th style="padding: 18px 15px; color: white; font-weight: 600; text-align: center; font-size: 16px; border-bottom: 3px solid #fff; border-left: 2px solid rgba(255,255,255,0.2);">{product1_short}</th>
   <th style="padding: 18px 15px; color: white; font-weight: 600; text-align: center; font-size: 16px; border-bottom: 3px solid #fff; border-left: 2px solid rgba(255,255,255,0.2);">{product2_short}</th>
   </tr>
   </thead>
   <tbody>
   (Create 6-8 comparison rows with these styling rules:
   - Alternate row colors: even rows use background: #f8f9fa, odd rows use background: white
   - Each cell: padding: 15px; border-bottom: 1px solid #e9ecef;
   - Feature column (first): font-weight: 600; color: #495057; text-align: left;
   - Product columns: text-align: center; color: #212529;
   - Add checkmarks ✓ for Yes/Available features in green: <span style="color: #28a745; font-weight: bold;">✓</span>
   - Add X marks ✗ for No/Unavailable features in red: <span style="color: #dc3545; font-weight: bold;">✗</span>
   - Use icons/emojis where appropriate (⭐ for rating, � for dimensions, ⚡ for power, 🎨 for color options, etc.)
   - Last row should have border-bottom: none;
   )
   Example row structure:
   <tr style="background: #f8f9fa;">
   <td style="padding: 15px; font-weight: 600; color: #495057; border-bottom: 1px solid #e9ecef;">Capacity</td>
   <td style="padding: 15px; text-align: center; border-bottom: 1px solid #e9ecef; border-left: 1px solid #dee2e6;">8 Quart</td>
   <td style="padding: 15px; text-align: center; border-bottom: 1px solid #e9ecef; border-left: 1px solid #dee2e6;">8 Quart</td>
   </tr>
   )
   </tbody>
   </table>
   </div>
   
   <div style="text-align: center; margin: 25px 0; display: flex; justify-content: center; gap: 20px; flex-wrap: wrap;">
   <a href="{product1['link']}" style="display: inline-block; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 14px 28px; text-decoration: none; border-radius: 25px; font-weight: 600; box-shadow: 0 4px 15px rgba(102, 126, 234, 0.4); transition: transform 0.3s;">View {product1_short} on Amazon →</a>
   <a href="{product2['link']}" style="display: inline-block; background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%); color: white; padding: 14px 28px; text-decoration: none; border-radius: 25px; font-weight: 600; box-shadow: 0 4px 15px rgba(245, 87, 108, 0.4); transition: transform 0.3s;">View {product2_short} on Amazon →</a>
   </div>

4. Product 1 Deep Dive
   <h2>In-Depth Look: {product1_short}</h2>
   <div style="text-align: center; margin: 25px 0;">
     <a href="{product1['link']}"><img src="{product1['asin']}.jpg" alt="{product1['title']}" loading="lazy" decoding="async" style="max-width: 100%; height: auto; border-radius: 12px; box-shadow: 0 4px 12px rgba(0,0,0,0.1); border: 1px solid #eee;"></a>
     <p style="margin-top: 10px; font-style: italic; color: #666; font-size: 14px;">{product1_short}</p>
   </div>
   [PRODUCT1_INFO_CARD]
   - Key features analysis (refer to product as "{product1_short}" in content)
   - Pros and cons
   - Customer reviews section with 2-3 real reviews
   - Best for (who should buy this)

5. Product 2 Deep Dive
   <h2>In-Depth Look: {product2_short}</h2>
   <div style="text-align: center; margin: 25px 0;">
     <a href="{product2['link']}"><img src="{product2['asin']}.jpg" alt="{product2['title']}" loading="lazy" decoding="async" style="max-width: 100%; height: auto; border-radius: 12px; box-shadow: 0 4px 12px rgba(0,0,0,0.1); border: 1px solid #eee;"></a>
     <p style="margin-top: 10px; font-style: italic; color: #666; font-size: 14px;">{product2_short}</p>
   </div>
   [PRODUCT2_INFO_CARD]
   - Key features analysis (refer to product as "{product2_short}" in content)
   - Pros and cons
   - Customer reviews section with 2-3 real reviews
   - Best for (who should buy this)

6. Head-to-Head Comparison
   <h2>Head-to-Head Comparison</h2>
   - Compare on multiple aspects (performance, value, quality, etc.)
   - Use H3 subheadings for each comparison aspect

7. FAQs Section
   <h2>Frequently Asked Questions</h2>
   Create 5-7 relevant FAQs about choosing between these products:
   <h3>Q: [Question]?</h3>
   <p>A: [Answer with affiliate links where relevant]</p>

8. Final Verdict
   <h2>Final Verdict: Which One Should You Choose?</h2>
   - Clear recommendation
   - Summary of key differences
   - Call to action with affiliate links to both products

#Writing Guidelines
Tone: Write conversationally, like sharing your experience with a friend. Use empathy, relatable anecdotes, and a natural flow to engage readers.
Readability: Keep sentences short and avoid jargon. Use simple language and concise paragraphs for a high Flesch-Kincaid Reading Ease score of 95+. Flesch-Kincaid Reading Ease = 206.835 - 1.015 x (words/sentences) - 84.6 x (syllables/words).
Authenticity: Avoid promotional language. Offer truthful insights by balancing strengths and areas for improvement.
SEO Best Practices:
Incorporate the focus keyword naturally throughout the review, especially in headings and body text.
Address related search intents by including relevant keywords naturally.
Structure content with headings, subheadings, and bullet points for easy scanning.

FORMATTING RULES:
- Use HTML only (NO MARKDOWN - use <strong></strong> NOT **text**)
- Include affiliate links prominently
- Use exact image filenames provided
- Include "Check Price on Amazon" buttons
- Make comparison fair and balanced
- Use <strong> for bold text, <em> for italic text
- DO NOT USE: **bold**, *italic*, ***bold italic*** - these are FORBIDDEN
- CRITICAL: Article MUST be {word_count} words - THIS IS MANDATORY. Write complete, detailed, comprehensive content.

Return complete HTML article with NO MARKDOWN formatting."""

        # Readability snippet is injected by app.generate_ai_content centrally to avoid duplicates

        content, api_used = generate_ai_content(prompt, config, topic=title)
        
        if content:
            # Clean content - remove markdown code blocks and excessive line breaks
            if content.startswith('```html'):
                content = content[7:].strip()
            if content.endswith('```'):
                content = content[:-3].strip()
            # Remove excessive line breaks (more than 2)
            content = re.sub(r'\n{3,}', '\n\n', content)
            
            # Convert any remaining markdown to HTML
            # Bold: **text** or ***text*** -> <strong>text</strong>
            content = re.sub(r'\*\*\*([^\*]+)\*\*\*', r'<strong>\1</strong>', content)  # ***bold***
            content = re.sub(r'\*\*([^\*]+)\*\*', r'<strong>\1</strong>', content)  # **bold**
            # Italic: *text* -> <em>text</em>
            content = re.sub(r'(?<!\*)\*(?!\*)([^\*]+)\*(?!\*)', r'<em>\1</em>', content)  # *italic*
            
            # Replace placeholders with actual product info cards
            product1_card = f"""
<div style="display: flex; justify-content: center; align-items: center; gap: 20px; margin: 20px 0; padding: 15px; background: linear-gradient(135deg, rgba(102, 126, 234, 0.1) 0%, rgba(118, 75, 162, 0.1) 100%); border-radius: 10px; max-width: 500px; margin-left: auto; margin-right: auto;">
  <!-- <div style="text-align: center;">
    <p style="margin: 0; font-size: 13px; color: #666; font-weight: 600;">RATING</p>
    <p id="rating-{product1['asin']}" style="margin: 5px 0 0 0; font-size: 20px; font-weight: 700; color: #667eea;">⏳ Loading...</p>
  </div>
  <div style="width: 2px; height: 40px; background: linear-gradient(to bottom, #667eea, #764ba2);"></div> -->
  <div style="text-align: center;">
    <p style="margin: 0; font-size: 13px; color: #666; font-weight: 600;">CUSTOMER REVIEWS</p>
    <p id="reviews-{product1['asin']}" style="margin: 5px 0 0 0; font-size: 20px; font-weight: 700; color: #667eea;">⏳ Loading...</p>
  </div>
</div>

<div style="text-align: center; margin: 25px 0;"><a href="{product1['link']}" style="display: inline-block; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 16px 40px; text-decoration: none; border-radius: 30px; font-weight: 700; font-size: 16px; box-shadow: 0 8px 25px rgba(102, 126, 234, 0.4); transition: transform 0.3s, box-shadow 0.3s; text-transform: uppercase; letter-spacing: 1px;">🛒 Check Price on Amazon</a></div>
"""
            
            product2_card = f"""
<div style="display: flex; justify-content: center; align-items: center; gap: 20px; margin: 20px 0; padding: 15px; background: linear-gradient(135deg, rgba(240, 147, 251, 0.1) 0%, rgba(245, 87, 108, 0.1) 100%); border-radius: 10px; max-width: 500px; margin-left: auto; margin-right: auto;">
  <!-- <div style="text-align: center;">
    <p style="margin: 0; font-size: 13px; color: #666; font-weight: 600;">RATING</p>
    <p id="rating-{product2['asin']}" style="margin: 5px 0 0 0; font-size: 20px; font-weight: 700; color: #f5576c;">⏳ Loading...</p>
  </div>
  <div style="width: 2px; height: 40px; background: linear-gradient(to bottom, #f093fb, #f5576c);"></div> -->
  <div style="text-align: center;">
    <p style="margin: 0; font-size: 13px; color: #666; font-weight: 600;">CUSTOMER REVIEWS</p>
    <p id="reviews-{product2['asin']}" style="margin: 5px 0 0 0; font-size: 20px; font-weight: 700; color: #f5576c;">⏳ Loading...</p>
  </div>
</div>

<div style="text-align: center; margin: 25px 0;"><a href="{product2['link']}" style="display: inline-block; background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%); color: white; padding: 16px 40px; text-decoration: none; border-radius: 30px; font-weight: 700; font-size: 16px; box-shadow: 0 8px 25px rgba(245, 87, 108, 0.4); transition: transform 0.3s, box-shadow 0.3s; text-transform: uppercase; letter-spacing: 1px;">🛒 Check Price on Amazon</a></div>
"""
            
            content = content.replace('[PRODUCT1_INFO_CARD]', product1_card)
            content = content.replace('[PRODUCT2_INFO_CARD]', product2_card)
            
            # Count words
            text_only = re.sub(r'<[^>]+>', '', content)
            actual_word_count = len(text_only.split())
            
            log_message(f"      ✅ Article generated using {api_used}")
            # Optionally run a local simplification pass to further improve readability without API calls
            try:
                if config.get('readability_local_simplify', False):
                    if config.get('readability_log_score', False):
                        try:
                            pre_score = readability.compute_flesch_reading_ease(content)
                            log_message(f"      📊 Readability before local simplify: {pre_score}")
                        except Exception:
                            pass
                    content = readability.local_simplify_html(content, config, log_message)
                    if config.get('readability_log_score', False):
                        try:
                            post_score = readability.compute_flesch_reading_ease(content)
                            log_message(f"      📊 Readability after local simplify: {post_score}")
                        except Exception:
                            pass
            except Exception as e:
                log_message(f"      ⚠️ Local simplify failed: {e}")
            log_message(f"      📊 Word count: {actual_word_count} words (target: {word_count})")
            # Readability guidelines are injected in the AI call by app.generate_ai_content; no rewrite performed to save quota
            
            # Add JavaScript for real-time Amazon data fetching
            partner_tag = get_partner_tag(config)
            asin1 = product1['asin']
            asin2 = product2['asin']
            
            realtime_script = f"""
<script>
// Fetch real-time product data for comparison products
(function() {{
    const products = ['{asin1}', '{asin2}'];
    
    async function fetchLiveProductData(asin) {{
        try {{
            const updateTimeEl = document.getElementById('update-time-' + asin);
            if (updateTimeEl) updateTimeEl.innerHTML = '⏳ Fetching...';
            
            const amazonUrl = 'https://www.amazon.com/dp/' + asin;
            const response = await fetch('https://api.allorigins.win/raw?url=' + encodeURIComponent(amazonUrl));
            const html = await response.text();
            const parser = new DOMParser();
            const doc = parser.parseFromString(html, 'text/html');
            
            let rating = null;
            const ratingEl = doc.querySelector('[data-hook="average-star-rating"] .a-icon-alt');
            if (ratingEl) {{
                const match = ratingEl.textContent.match(/(\\d+\\.\\d+)/);
                if (match) rating = match[1];
            }}
            
            let reviewCount = null;
            const reviewEl = doc.querySelector('#acrCustomerReviewText');
            if (reviewEl) reviewCount = reviewEl.textContent.trim();
            
            if (rating) {{
                const ratingEl = document.getElementById('rating-' + asin);
                if (ratingEl) {{
                    const stars = '⭐'.repeat(Math.floor(parseFloat(rating)));
                    ratingEl.innerHTML = stars + ' ' + rating + '/5';
                    ratingEl.style.animation = 'pulse 0.5s';
                }}
            }}
            
            if (reviewCount) {{
                const reviewsEl = document.getElementById('reviews-' + asin);
                if (reviewsEl) {{
                    reviewsEl.innerHTML = reviewCount;
                    reviewsEl.style.animation = 'pulse 0.5s';
                }}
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
            
            # Return both title and content as tuple
            return (title, content)
        else:
            log_message(f"      ❌ AI generation failed")
            return None
            
    except Exception as e:
        log_message(f"      ❌ Error generating article: {str(e)}")
        return None


def download_image(image_url, save_dir, filename, log_message, max_retries=3):
    """Download product image with retry logic"""
    try:
        if not image_url:
            return None
        
        # Clean up image URL (remove size parameters for higher quality)
        if '._' in image_url:
            image_url = image_url.split('._')[0] + '.jpg'
        
        for attempt in range(max_retries):
            try:
                response = requests.get(image_url, timeout=30)
                if response.status_code == 200:
                    filepath = os.path.join(save_dir, filename)
                    with open(filepath, 'wb') as f:
                        f.write(response.content)
                    log_message(f"      ✅ Downloaded: {filename}")
                    return filepath
                else:
                    log_message(f"      ⚠️ Failed to download {filename}: HTTP {response.status_code} (attempt {attempt + 1}/{max_retries})")
                    if attempt < max_retries - 1:
                        time.sleep(2)  # Wait 2 seconds before retry
            except Exception as e:
                log_message(f"      ⚠️ Image download error for {filename}: {str(e)} (attempt {attempt + 1}/{max_retries})")
                if attempt < max_retries - 1:
                    time.sleep(2)  # Wait 2 seconds before retry
        
        log_message(f"      ❌ Failed to download {filename} after {max_retries} attempts")
        return None
            
    except Exception as e:
        log_message(f"      ⚠️ Image download error for {filename}: {str(e)}")
        return None




def post_to_wordpress(content, title, product1, product2, config, status, scheduled_time, image1_path, image2_path, categories, log_message, generate_ai_content, delay_min=1.5, delay_max=3.0, show_featured_image=True):
    """Post comparison article to WordPress"""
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
            log_message("      ❌ WordPress credentials missing")
            return None
        
        # Get or create categories
        category_ids = []
        for cat_name in categories:
            time.sleep(random.uniform(delay_min, delay_max))
            category_id = get_or_create_category(cat_name, wp_url, wp_user, wp_password, log_message)
            if category_id:
                category_ids.append(category_id)
        
        # Create and upload combined featured image
        featured_image_id = None
        if image1_path and image2_path and os.path.exists(image1_path) and os.path.exists(image2_path):
            try:
                with open(image1_path, 'rb') as f1, open(image2_path, 'rb') as f2:
                    content1 = f1.read()
                    content2 = f2.read()
                    
                    # Create comparison image
                    comp_image_data = create_comparison_featured_image(content1, content2, keyword=title)
                    
                    if comp_image_data:
                        # Upload to WP
                        upload_filename = f"comparison_{product1['asin']}_vs_{product2['asin']}.webp"
                        files = {
                            'file': (upload_filename, comp_image_data, 'image/webp')
                        }
                        headers = {
                            'Content-Disposition': f'attachment; filename={upload_filename}'
                        }
                        
                        response = requests.post(
                            f"{wp_url}/wp-json/wp/v2/media",
                            files=files,
                            headers=headers,
                            auth=(wp_user, wp_password)
                        )
                        
                        if response.status_code == 201:
                            featured_image_id = response.json().get('id')
                            log_message(f"         📤 Uploaded VS featured image (ID: {featured_image_id})")
            except Exception as e:
                log_message(f"      ⚠️ Error creating/uploading VS image: {e}")

        # Upload Product 1 image (for in-content)
        product1_image_id = None
        if image1_path and os.path.exists(image1_path):
            # For Comparison: use product title for other images
            metadata_text = product1['title']
            product1_image_id = upload_image_to_wordpress(image1_path, product1['title'], wp_url, wp_user, wp_password, log_message, metadata_text=metadata_text)
            
        # Upload Product 2 image
        product2_image_id = None
        if image2_path and os.path.exists(image2_path):
            # For Comparison: use product title for other images
            metadata_text = product2['title']
            product2_image_id = upload_image_to_wordpress(image2_path, product2['title'], wp_url, wp_user, wp_password, log_message, metadata_text=metadata_text)
        
        # Replace image filenames with WordPress URLs
        if product1_image_id:
            media_url = f"{wp_url}/wp-json/wp/v2/media/{product1_image_id}"
            media_response = requests.get(media_url, auth=(wp_user, wp_password))
            if media_response.status_code == 200:
                image_url = media_response.json().get('source_url', '')
                content = content.replace(f'{product1["asin"]}.jpg', image_url)
        
        if product2_image_id:
            media_url = f"{wp_url}/wp-json/wp/v2/media/{product2_image_id}"
            media_response = requests.get(media_url, auth=(wp_user, wp_password))
            if media_response.status_code == 200:
                image_url = media_response.json().get('source_url', '')
                content = content.replace(f'{product2["asin"]}.jpg', image_url)
        
        # If show_featured_image is False, remove the hero images section from the content
        if not show_featured_image:
            # Using a regex to find and remove the hero images div
            hero_images_pattern = r'<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin: 30px 0; max-width: 700px; margin-left: auto; margin-right: auto;">.*?</div>\s*</div>'
            content = re.sub(hero_images_pattern, '', content, flags=re.DOTALL)
            log_message("   ✅ Hero images removed from post body per toggle")
        
        # Create post with the SHORT generated title
        post_data = {
            'title': title,  # Use the AI-generated short title instead of full product names
            'content': content,
            'categories': category_ids if category_ids else [1],  # Use categories or default to Uncategorized
            'slug': re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-'),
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
        log_message(f"      ⏳ WordPress API delay: {delay_time:.1f}s")
        time.sleep(delay_time)
        response = requests.post(
            f"{wp_url}/wp-json/wp/v2/posts",
            json=post_data,
            auth=(wp_user, wp_password)
        )
        
        if response.status_code == 201:
            response_data = response.json()
            post_id = response_data.get('id')
            post_url = response_data.get('link', '')
            log_message(f"      ✅ WordPress post created: ID {post_id}")
            return (post_id, post_url)
        else:
            log_message(f"      ❌ WordPress post failed: HTTP {response.status_code}")
            log_message(f"      Error: {response.text[:200]}")
            return None
            
    except Exception as e:
        log_message(f"      ❌ WordPress posting error: {str(e)}")
        return None


def get_or_create_category(category_name, wp_url, wp_user, wp_password, log_message):
    """Get category ID by name, or create if it doesn't exist"""
    try:
        # Search for existing category
        response = requests.get(
            f"{wp_url}/wp-json/wp/v2/categories",
            params={'search': category_name},
            auth=(wp_user, wp_password)
        )
        
        if response.status_code == 200:
            categories = response.json()
            # Check for exact match
            for cat in categories:
                if cat.get('name', '').lower() == category_name.lower():
                    log_message(f"      📁 Using existing category: {category_name} (ID: {cat['id']})")
                    return cat['id']
        
        # Category doesn't exist, create it
        create_response = requests.post(
            f"{wp_url}/wp-json/wp/v2/categories",
            json={'name': category_name},
            auth=(wp_user, wp_password)
        )
        
        if create_response.status_code == 201:
            category_id = create_response.json().get('id')
            log_message(f"      ✨ Created new category: {category_name} (ID: {category_id})")
            return category_id
        else:
            log_message(f"      ⚠️ Category creation failed: HTTP {create_response.status_code}")
            return None
            
    except Exception as e:
        log_message(f"      ⚠️ Category lookup error: {str(e)}")
        return None




def upload_image_to_wordpress(image_path, title, wp_url, wp_user, wp_password, log_message, metadata_text=None):
    """Upload image to WordPress media library"""
    try:
        with open(image_path, 'rb') as img:
            image_data = img.read()
            
            # Detect image format
            import imghdr
            image_format = imghdr.what(None, image_data)
            if image_format == 'jpeg':
                mime_type = 'image/jpeg'
            elif image_format == 'png':
                mime_type = 'image/png'
            elif image_format == 'webp':
                mime_type = 'image/webp'
            else:
                mime_type = 'image/jpeg'  # Default fallback
            
            # Optimize image (resize and convert to WebP)
            image_data = add_exif_metadata(image_data, metadata_text)
            
            # Use .webp extension for the uploaded file
            base_filename = os.path.splitext(os.path.basename(image_path))[0]
            upload_filename = f"{base_filename}.webp"
            
            files = {
                'file': (upload_filename, image_data, 'image/webp')
            }
            headers = {
                'Content-Disposition': f'attachment; filename={upload_filename}'
            }
            
            response = requests.post(
                f"{wp_url}/wp-json/wp/v2/media",
                files=files,
                headers=headers,
                auth=(wp_user, wp_password)
            )
            
            if response.status_code == 201:
                media_id = response.json().get('id')
                log_message(f"         📤 Uploaded: {os.path.basename(image_path)} (ID: {media_id})")
                return media_id
            else:
                log_message(f"         ⚠️ Image upload failed: HTTP {response.status_code}")
                log_message(f"         📄 Response: {response.text[:200]}")
                return None
                
    except Exception as e:
        log_message(f"         ⚠️ Image upload error: {str(e)}")
        return None
