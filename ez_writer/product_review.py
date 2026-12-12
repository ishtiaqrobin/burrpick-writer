"""
Product Review Article Generator Module
Generates comprehensive single product review articles with AI
"""

import os
import re
import time
import random
import requests
import base64
from datetime import datetime, timedelta
from bs4 import BeautifulSoup
import readability
from image_utils import add_exif_metadata


def get_new_session():
    """Create a fresh session with rotated headers and identity"""
    from app import USER_AGENTS # Try to get from app if possible
    # Fallback to local if needed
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
    """Extract review snippets from the product page itself"""
    reviews = []
    review_selectors = [
        '[data-hook="review-collapsed"]',
        '[data-hook="review-body"]',
        '.review-text',
        '.a-expander-content.review-text'
    ]
    
    for selector in review_selectors:
        review_elements = soup.select(selector)
        for elem in review_elements:
            text = elem.get_text(strip=True)
            if len(text) > 50 and text not in reviews:
                reviews.append(text[:500])
        if len(reviews) >= 5:
            break
    return reviews[:3]

# Import partner tag helper
from app import get_partner_tag


def generate_articles(asins_data, post_status, schedule_date, schedule_time, posts_per_day, word_count,
                     socketio, generation_state, load_config, save_history, load_history, log_message, generate_ai_content,
                     MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS, generate_openrouter_image=None, generate_google_image=None, search_duckduckgo_image=None, include_year_in_title=False, delay_min=1.5, delay_max=3.0, default_category=None, show_featured_image=True):
    """Generate product review articles"""
    generation_state['is_generating'] = True
    generation_state['progress'] = 0
    generation_state['current_article'] = 0
    generation_state['total_articles'] = len(asins_data)
    generation_state['logs'] = []
    
    config = load_config()
    
    # Save include_year_in_title setting
    config['include_year_in_title'] = include_year_in_title
    
    # Calculate schedule times if scheduling
    post_times = []
    if post_status in ('schedule', 'future') and schedule_date and schedule_time:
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
        total_posts = len(asins_data)
        days_needed = (total_posts + posts_per_day - 1) // posts_per_day  # Ceiling division
        
        # Calculate hours available per day from start time to next day 00:00
        start_hour = start_dt.hour + start_dt.minute / 60.0
        hours_available_per_day = 24.0 - start_hour
        
        # Calculate interval between posts within each day
        if posts_per_day > 1:
            hours_between_posts_per_day = hours_available_per_day / posts_per_day
        else:
            hours_between_posts_per_day = 0
        
        log_message(f"📅 Scheduling {total_posts} reviews: {posts_per_day} per day over {days_needed} days")
        log_message(f"   ⏰ Daily schedule: {posts_per_day} posts with {hours_between_posts_per_day:.1f}h intervals")
        
        post_index = 0
        for day in range(days_needed):
            day_start = start_dt + timedelta(days=day)
            
            for post_in_day in range(posts_per_day):
                if post_index >= total_posts:
                    break
                
                # Calculate post time within the day
                post_time = day_start + timedelta(hours=post_in_day * hours_between_posts_per_day)
                post_times.append(post_time)
                post_index += 1
    else:
        post_times = [None] * len(asins_data)
    
    log_message(f"🚀 Starting generation of {len(asins_data)} product review(s)")
    log_message(f"📝 Post Status: {post_status.upper()}")
    log_message(f"📊 Target Word Count: {word_count} words")
    
    successful = 0
    failed = 0
    
    def emit_step_progress(step_fraction, status_text):
        if not generation_state.get('is_generating', False):
            return
        base_pct = (idx / len(asins_data)) * 100.0
        chunk_pct = (1.0 / len(asins_data)) * 100.0
        calc_pct = min(99, int(base_pct + (step_fraction * chunk_pct)))
        generation_state['progress'] = calc_pct
        socketio.emit('progress', {
            'current': idx + 1,
            'total': len(asins_data),
            'percent': calc_pct,
            'progress': calc_pct,
            'status': status_text
        })

    for idx, asin_info in enumerate(asins_data):
        if not generation_state.get('is_generating', False):
            log_message("⏹ Generation stopped by user")
            break
        
        generation_state['current_article'] = idx + 1
        asin = asin_info.get('asin', '').strip()
        user_categories = asin_info.get('category', '').strip()
        
        # Add default category and combine with user categories
        default_category_value = default_category if default_category else config.get('default_category_product_review', 'Product Review')
        categories = [default_category_value]
        if user_categories:
            # Split by comma if multiple categories provided
            user_cat_list = [cat.strip() for cat in user_categories.split(',') if cat.strip()]
            categories.extend(user_cat_list)
        # Remove duplicates while preserving order
        categories = list(dict.fromkeys(categories))
        
        emit_step_progress(0.05, f"Review {idx + 1}/{len(asins_data)}: Initializing ASIN {asin}...")
        log_message(f"\n{'='*60}")
        log_message(f"📦 Review {idx + 1}/{len(asins_data)}: ASIN {asin}")
        if categories:
            log_message(f"📂 Categories: {', '.join(categories)}")
        
        if not generation_state.get('is_generating', False):
            log_message("⏹ Generation stopped by user")
            break
        
        try:
            # Scrape product data
            emit_step_progress(0.20, f"Review {idx + 1}/{len(asins_data)}: Scraping Amazon product...")
            log_message(f"🔍 Scraping product data...")
            product_data = scrape_product(asin, config, log_message, MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS)
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Generation stopped by user")
                break

            if not product_data:
                log_message(f"❌ Failed to scrape product {asin}")
                failed += 1
                continue
            
            log_message(f"✅ Product scraped: {product_data['title'][:80]}...")
            
            # Generate review article
            emit_step_progress(0.60, f"Review {idx + 1}/{len(asins_data)}: Writing review with AI...")
            log_message(f"🤖 Generating AI review article...")
            article_html = generate_review_article(product_data, categories, config, word_count, log_message, generate_ai_content, show_featured_image=show_featured_image)
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Generation stopped by user")
                break

            if not article_html:
                log_message(f"❌ Failed to generate article for {asin}")
                failed += 1
                continue
            
            log_message(f"✅ Review article generated successfully")
            
            # Post to WordPress
            if not generation_state.get('is_generating', False):
                log_message("⏹ Generation stopped by user")
                break

            emit_step_progress(0.85, f"Review {idx + 1}/{len(asins_data)}: Publishing to WordPress...")
            scheduled_time = post_times[idx] if idx < len(post_times) else None
            log_message(f"📤 Posting to WordPress...")
            
            wp_result = post_to_wordpress(article_html, product_data, categories, post_status, scheduled_time, config, log_message, generate_ai_content, delay_min, delay_max)
            
            if wp_result:
                post_url, post_id = wp_result
                log_message(f"✅ Posted successfully: {post_url}")
                successful += 1
                
                # Save to history
                history = load_history()
                history.insert(0, {
                    'type': 'Product Review',
                    'title': product_data['title'],
                    'category': ', '.join(categories),
                    'url': post_url,
                    'date': scheduled_time.strftime("%Y-%m-%d %H:%M:%S") if scheduled_time else datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    'status': 'schedule' if post_status in ('schedule', 'future') else post_status,
                    'asin': asin
                })
                save_history(history)
            else:
                log_message(f"❌ Failed to post article")
                failed += 1
            
        except Exception as e:
            log_message(f"❌ Error processing {asin}: {str(e)}")
            failed += 1
            import traceback
            traceback.print_exc()
        
        emit_step_progress(1.0, f"Review {idx + 1}/{len(asins_data)}: Completed")
        
        # Small delay between articles
        if idx < len(asins_data) - 1:
            time.sleep(random.uniform(2, 4))
    
    # Final summary
    log_message(f"\n{'='*60}")
    log_message(f"✅ Generation Complete!")
    log_message(f"📊 Summary: {successful} successful, {failed} failed")
    log_message(f"{'='*60}\n")
    
    was_stopped = not generation_state.get('is_generating', True)
    generation_state['is_generating'] = False
    if not was_stopped:
        generation_state['progress'] = 100
        socketio.emit('progress', {
            'current': len(asins_data),
            'total': len(asins_data),
            'percent': 100,
            'progress': 100,
            'status': 'Completed'
        })
    socketio.emit('generation_complete', {'success': not was_stopped, 'stopped': was_stopped})
    socketio.emit('complete', {
        'successful': successful,
        'failed': failed,
        'total': len(asins_data),
        'stopped': was_stopped
    })


def scrape_product(asin, config, log_message, MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, USER_AGENTS):
    """Scrape product data from Amazon using robust methods"""
    try:
        amazon_url = f"https://www.amazon.com/dp/{asin}?th=1&psc=1"
        
        retry_count = 0
        success = False
        soup = None
        
        while retry_count < 3 and not success:
            try:
                # Identity reset and cooldown
                session = get_new_session()
                session.headers['Referer'] = "https://www.google.com/"
                
                # Heavy delay to bypass bot detection (Must Scrape strategy)
                wait_time = random.uniform(5.0, 10.0) + (retry_count * 25)
                if retry_count > 0:
                    log_message(f"   ⏳ Waiting {int(wait_time)}s before retry {retry_count+1} for {asin}...")
                
                time.sleep(wait_time)
                response = session.get(amazon_url, timeout=REQUEST_TIMEOUT)
                html_lower = response.text.lower()
                
                if response.status_code != 200 or "robot check" in html_lower or "captcha" in html_lower:
                    log_message(f"   ⚠️ Blocked by Amazon robot check for {asin}. Rotating identity...")
                    retry_count += 1
                    continue
                
                soup = BeautifulSoup(response.content, 'html.parser')
                success = True
            except Exception as e:
                log_message(f"   ⚠️ Request error for {asin}: {str(e)[:50]}")
                retry_count += 1
                time.sleep(10)
                
        if not soup:
            log_message(f"   ❌ Final failure for {asin} after {retry_count} attempts.")
            return None
            
        # 1. Title Extraction
        title = None
        title_selectors = ['#productTitle', 'span#productTitle', '#title', 'h1#title', 'h1']
        for selector in title_selectors:
            element = soup.select_one(selector)
            if element and element.get_text().strip():
                title = element.get_text().strip()
                break
        
        if not title:
            meta_title = soup.find('meta', {'name': 'title'})
            if meta_title: title = meta_title.get('content', '').strip()
            
        if not title:
            log_message(f"   ❌ Could not find product title for {asin}")
            return None
            
        # Clean Title (Remove "..." and truncate)
        title = re.sub(r'\s+', ' ', title).strip()
        title = re.sub(r'\(.*?\)|\[.*?\]', '', title).strip()
        title = re.sub(r'[–-]\s*\d+.*$', '', title)
        title = title[:120] # No dots!
        
        # 2. Price Extraction
        price = "Check Amazon for current price"
        price_selectors = ['.a-price .a-offscreen', '#priceblock_ourprice', '#priceblock_dealprice', '.a-color-price']
        for selector in price_selectors:
            element = soup.select_one(selector)
            if element:
                price = element.get_text().strip()
                break
        
        # 3. Rating & Review Count
        rating = None
        review_count = None
        rating_elem = soup.select_one('[data-hook="average-star-rating"] .a-icon-alt')
        if rating_elem:
            rating_text = rating_elem.get_text(strip=True)
            match = re.search(r'(\d+\.?\d*)', rating_text)
            if match: rating = match.group(1)
            
        review_elem = soup.select_one('#acrCustomerReviewText')
        if review_elem:
            text = review_elem.get_text(strip=True)
            match = re.search(r'([\d,]+)', text)
            if match: review_count = match.group(1)
            
        # 4. Images (Multiple)
        image_urls = []
        img_elem = soup.select_one('#landingImage, #imgBlkFront, .a-dynamic-image')
        if img_elem:
            if img_elem.get('data-old-hires'):
                image_urls.append(img_elem.get('data-old-hires'))
            elif img_elem.get('data-a-dynamic-image'):
                try:
                    img_data = json.loads(img_elem.get('data-a-dynamic-image'))
                    image_urls.append(list(img_data.keys())[-1])
                except: pass
            
            if not image_urls and img_elem.get('src'):
                image_urls.append(img_elem.get('src'))

        # Add alt images
        alt_images = soup.select('#altImages ul li img')
        for img in alt_images:
            src = img.get('src')
            if src and 'thumbnail' not in src.lower():
                # Clean URL transform if needed
                clean_url = re.sub(r'\._(.*?)_\.', '.', src)
                if clean_url not in image_urls:
                    image_urls.append(clean_url)
            if len(image_urls) >= 5: break
            
        image_url = image_urls[0] if image_urls else None
        
        # 5. Features
        features = []
        feature_bullets = soup.select('#feature-bullets ul li span.a-list-item')
        if not feature_bullets:
             feature_bullets = soup.select('div#featurebullets_feature_div ul li span')
             
        if feature_bullets:
            features = [f.get_text().strip() for f in feature_bullets if f.get_text().strip()]
        
        # 6. Customer Reviews (Now from soup, no extra request)
        customer_reviews = extract_customer_reviews_from_soup(soup)
        
        partner_tag = get_partner_tag(config)
        affiliate_link = f"https://www.amazon.com/dp/{asin}?tag={partner_tag}"
        
        return {
            'asin': asin,
            'title': title,
            'price': price,
            'rating': rating or "4.5",
            'review_count': review_count or "100",
            'image_url': image_url,
            'image_urls': image_urls[:3],
            'features': features[:8],
            'url': amazon_url,
            'reviews': customer_reviews, 
            'affiliate_link': affiliate_link
        }
        
    except Exception as e:
        log_message(f"   ❌ Final Scraping error for {asin}: {str(e)}")
        import traceback
        traceback.print_exc()
        return None
        
    except Exception as e:
        log_message(f"   ❌ Scraping error: {str(e)}")
        import traceback
        traceback.print_exc()
        return None


def generate_review_article(product_data, categories, config, word_count, log_message, generate_ai_content, show_featured_image=True):
    """Generate comprehensive review article using AI"""
    year = config.get('year', '2025')
    include_year = config.get('include_year_in_title', False)
    partner_tag = get_partner_tag(config)
    
    # Create short title for review
    short_name = extract_short_name(product_data['title'])
    
    # Generate SEO-optimized title
    title_prompt = f"""Generate a SHORT, compelling product review title for: {product_data['title']}

Requirements:
- Maximum 80 characters (STRICT)
{f"- Include year {year} in the title" if include_year else ""}
- NEVER use past years in the title, subtitles and content
- Natural and engaging
- SEO-friendly
- Include main keywords from product name
- Format: "[Product Name] Review{f" [{year}]" if include_year else ""}: [Descriptive SEO phrase]"

Example: "Keurig K-Supreme Coffee Maker Review{f" {year}" if include_year else ""}: Best Reviewed Coffee Maker with MultiStream Tech?"
Example: "Sony WH-1000XM5 Headphone Review{f" {year}" if include_year else ""}: Best Budget Option for Beginners"

Product: {product_data['title']}

Generate ONLY the title (max 80 chars):"""
    title, _ = generate_ai_content(title_prompt, config)
    if not title:
        if include_year:
            title = f"{short_name} Review {year}: Best {short_name} for {year}"
        else:
            title = f"{short_name} Review: Best {short_name}"
    title = title.strip().strip('"\'')[:80]
    
    log_message(f"   📝 Review Title: {title}")
    
    # Build affiliate link
    affiliate_link = f"{product_data['url']}?tag={partner_tag}"
    
    # Generate comprehensive review content
    prompt = f"""Write an in-depth, comprehensive product review article about: {product_data['title']}

SHORT NAME: {short_name} (USE THIS in headers and throughout content)

PRODUCT DETAILS:
- Price: {product_data['price']}
- Rating: {product_data['rating']} stars ({product_data['review_count']} reviews)
- Key Features: {', '.join(product_data['features'][:5])}
- Customer Reviews: {product_data.get('reviews', [])}

ARTICLE STRUCTURE:

1. INTRODUCTION (2-3 paragraphs)
   - Hook with relatable problem/need
   - Brief overview of {short_name}
   - What makes this product noteworthy

2. PRODUCT OVERVIEW (H2: "What is the {short_name}?")
   - Detailed product description
   - Key specifications
   - Target audience

3. KEY FEATURES & BENEFITS (H2: "Key Features of {short_name}")
   - 5-7 main features as H3 subheadings
   - Detailed explanation of each
   - Real-world benefits

4. PERFORMANCE TESTING (H2: "How Does {short_name} Perform?")
   - Real-world usage scenarios (3-4 H3 sections)
   - Performance analysis
   - Comparison to expectations

5. PROS & CONS (H2: "Pros and Cons of {short_name}")
   - Detailed pros list (5-7 items with ✅)
   - Honest cons list (3-5 items with ❌)
   - Context for each point

6. CUSTOMER REVIEWS (H2: "What Customers Are Saying About {short_name}")
   - Include 2-3 real customer reviews scraped from Amazon
   - Format as blockquotes with "Customer Review:" prefix
   - If no reviews available, generate realistic reviews based on product features

7. WHO SHOULD BUY THIS? (H2: "Is {short_name} Right for You?")
   - Ideal user profiles (3-4 types)
   - Use cases
   - Who should skip it

8. VALUE FOR MONEY (H2: "Is {short_name} Worth the Price?")
   - Price analysis
   - Comparison to alternatives
   - Long-term value assessment

9. FAQs (H2: "Frequently Asked Questions")
   - 7-10 practical questions with detailed answers
   - Address common concerns

10. FINAL VERDICT (H2: "Final Verdict: Should You Buy {short_name}?")
    - Overall rating summary
    - Key takeaways
    - Final recommendation

11. CONCLUSION
    - Summarize main points
    - Clear buying recommendation
    - Call-to-action

WRITING GUIDELINES:
- CRITICAL: Article MUST be {word_count} words - THIS IS MANDATORY. Write complete, comprehensive, detailed content.
- Expert, trustworthy, and conversational tone
- First-person perspective ("I tested", "In my experience")
- Use SHORT NAME "{short_name}" in all headers
- SEO-optimized with natural keyword placement
- Specific, detailed examples
- Honest and balanced review
- Include ratings (★★★★☆ format)
- Format lists with emojis (✅, ❌, ⭐, 💡, 🎯)
- USE HTML ONLY - NO MARKDOWN (use <strong></strong> NOT **text**)
- DO NOT USE: **bold**, *italic*, ***bold italic*** - these are FORBIDDEN
- NEVER mention or reference past years (2024 or earlier) anywhere in the content
- NEVER create subtitles or subheadings that include past years
- Focus on timeless, current content without date references

#Writing Guidelines
Tone: Write conversationally, like sharing your experience with a friend. Use empathy, relatable anecdotes, and a natural flow to engage readers.
Readability: Keep sentences short and avoid jargon. Use simple language and concise paragraphs for a high Flesch-Kincaid Reading Ease score of 95+. Flesch-Kincaid Reading Ease = 206.835 - 1.015 x (words/sentences) - 84.6 x (syllables/words).
Authenticity: Avoid promotional language. Offer truthful insights by balancing strengths and areas for improvement.
SEO Best Practices:
Incorporate the focus keyword naturally throughout the review, especially in headings and body text.
Address related search intents by including relevant keywords naturally.
Structure content with headings, subheadings, and bullet points for easy scanning.

Generate the complete review article in HTML format with NO MARKDOWN:"""
    
    # Readability snippet is injected by app.generate_ai_content centrally to avoid duplicates

    content, api_used = generate_ai_content(prompt, config, topic=title)
    
    if not content:
        log_message(f"   ❌ Failed to generate review content")
        return None
    
    log_message(f"   ✅ Content generated using {api_used}")
    # Optionally run a local simplification pass to further improve readability without API calls
    try:
        if config.get('readability_local_simplify', False):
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
    
    # Clean and format content
    content = content.strip()
    
    # Remove markdown code blocks if present
    if content.startswith('```html'):
        content = content[7:].strip()
    elif content.startswith('```'):
        content = content[3:].strip()
    
    if content.endswith('```'):
        content = content[:-3].strip()
    
    # Remove excessive line breaks (more than 2 consecutive)
    import re
    content = re.sub(r'\n{3,}', '\n\n', content)
    
    # Clean up excessive HTML spacing - remove multiple consecutive <br> tags
    content = re.sub(r'(<br\s*/?\s*>){3,}', '<br><br>', content, flags=re.IGNORECASE)
    
    # Remove empty paragraphs and excessive whitespace
    content = re.sub(r'<p>\s*</p>', '', content, flags=re.IGNORECASE)
    content = re.sub(r'<p>\s*<br\s*/?\s*>\s*</p>', '', content, flags=re.IGNORECASE)
    
    # Clean up multiple consecutive empty lines in HTML
    content = re.sub(r'(\s*<br\s*/?\s*>\s*){3,}', '<br><br>', content, flags=re.IGNORECASE)
    
    # Convert any remaining markdown to HTML
    # Bold: **text** or ***text*** -> <strong>text</strong>
    content = re.sub(r'\*\*\*([^\*]+)\*\*\*', r'<strong>\1</strong>', content)  # ***bold***
    content = re.sub(r'\*\*([^\*]+)\*\*', r'<strong>\1</strong>', content)  # **bold**
    # Italic: *text* -> <em>text</em>
    content = re.sub(r'(?<!\*)\*(?!\*)([^\*]+)\*(?!\*)', r'<em>\1</em>', content)  # *italic*
    
    if not content.startswith('<'):
        content = f"<div>{content}</div>"
    
    # Create redesigned Amazon button (modern design, placed before H2 tags)
    amazon_button = f"""
<div style="text-align: center; margin: 25px 0 35px 0;">
    <div style="display: inline-block; background: linear-gradient(135deg, #ff6b35 0%, #f7931e 100%); border-radius: 50px; padding: 3px; box-shadow: 0 8px 25px rgba(255, 107, 53, 0.4); transition: all 0.3s ease;">
        <a href="{affiliate_link}" target="_blank" rel="nofollow" style="display: inline-flex; align-items: center; gap: 12px; background: linear-gradient(135deg, #ff8c42 0%, #ff6b35 100%); color: white; padding: 16px 32px; text-decoration: none; border-radius: 50px; font-weight: 700; font-size: 16px; box-shadow: 0 4px 15px rgba(0,0,0,0.2); transition: all 0.3s ease; border: 2px solid transparent; transform: scale(1);" onmouseover="this.style.transform='scale(1.05)'; this.parentElement.style.boxShadow='0 12px 35px rgba(255, 107, 53, 0.6)';" onmouseout="this.style.transform='scale(1)'; this.parentElement.style.boxShadow='0 8px 25px rgba(255, 107, 53, 0.4)';">
            <span style="font-size: 20px;">🛒</span>
            <span>Check Price on Amazon</span>
            <span style="font-size: 18px;">→</span>
        </a>
    </div>
</div>
"""

    # Insert buttons just before H2 tags (modern placement strategy)
    # Exclude buttons from specific sections: Introduction, Key Features, How Does, Is Worth the Price
    def add_button_before_h2(match):
        h2_full = match.group(0)
        h2_content = h2_full.lower()

        # Skip buttons for these sections
        excluded_patterns = [
            'introduction',
            'key features',
            'how does',
            'is.*worth.*price',
            'what is.*worth.*price'
        ]

        for pattern in excluded_patterns:
            if re.search(pattern, h2_content, re.IGNORECASE):
                return h2_full  # Return H2 without button

        # Add button before H2 for all other sections
        return amazon_button + h2_full

    content = re.sub(r'(<h2[^>]*>.*?</h2>)', add_button_before_h2, content, flags=re.DOTALL | re.IGNORECASE)    # Add all product images (3 images distributed throughout)
    image_urls = product_data.get('image_urls', [])
    if image_urls:
        # Add main image at the top
        if show_featured_image:
            image_html = f"""
<div style="text-align: center; margin: 30px 0;">
    <img src="{image_urls[0]}" alt="{product_data['title']}" style="max-width: 100%; height: auto; max-height: 400px; border-radius: 15px; box-shadow: 0 10px 30px rgba(0,0,0,0.2);" loading="lazy" decoding="async">
</div>
"""
            content = image_html + content.lstrip()
        
        # Clean up spacing after image insertion
        content = re.sub(r'</div>\s*\n\s*<', '</div>\n<', content)  # Remove extra spaces between divs
        content = re.sub(r'\n{3,}', '\n\n', content)  # Limit consecutive newlines

        # Insert additional images throughout the article
        if len(image_urls) > 1:
            # Split content by H2 tags to insert images between sections
            sections = content.split('</h2>')

            if len(sections) > 3:
                # Insert 2nd image after ~1/3 of content
                img_pos1 = len(sections) // 3
                if img_pos1 < len(sections):
                    image2_html = f"""
<figure style="margin: 30px 0; text-align: center;">
    <img src="{image_urls[1]}" alt="{product_data['title']} - Detailed View" style="max-width: 100%; height: auto; max-height: 400px; border-radius: 15px; box-shadow: 0 10px 30px rgba(0,0,0,0.2);" loading="lazy" decoding="async">
</figure>
"""
                    sections[img_pos1] = sections[img_pos1] + '</h2>' + image2_html

                # Insert 3rd image after ~2/3 of content
                if len(image_urls) > 2:
                    img_pos2 = (len(sections) * 2) // 3
                    if img_pos2 < len(sections) and img_pos2 != img_pos1:
                        image3_html = f"""
<figure style="margin: 30px 0; text-align: center;">
    <img src="{image_urls[2]}" alt="{product_data['title']} - Additional View" style="max-width: 100%; height: auto; max-height: 400px; border-radius: 15px; box-shadow: 0 10px 30px rgba(0,0,0,0.2);" loading="lazy" decoding="async">
</figure>
"""
                        sections[img_pos2] = sections[img_pos2] + '</h2>' + image3_html

                content = '</h2>'.join(sections)
    elif product_data['image_url']:
        # Fallback to single image
        if show_featured_image:
            image_html = f"""
<div style="text-align: center; margin: 30px 0;">
    <img src="{product_data['image_url']}" alt="{product_data['title']}" style="max-width: 100%; height: auto; max-height: 400px; border-radius: 15px; box-shadow: 0 10px 30px rgba(0,0,0,0.2);">
</div>
"""
            content = image_html + content.lstrip()
        
        # Clean up spacing after image insertion
        content = re.sub(r'</div>\s*\n\s*<', '</div>\n<', content)  # Remove extra spaces between divs
        content = re.sub(r'\n{3,}', '\n\n', content)  # Limit consecutive newlines
    
    # Add final CTA
    final_cta = f"""
    <div style="
        background: linear-gradient(135deg, #fdfbfb 0%, #ebedee 100%);
        border-radius: 18px;
        padding: 32px 28px;
        margin: 40px 0;
        text-align: center;
        box-shadow: 0 15px 35px rgba(0,0,0,0.12);
        border: 1px solid rgba(0,0,0,0.05);
    ">
        <h3 style="
            margin: 0 0 12px;
            font-size: 26px;
            color: #111;
            font-weight: 700;
        ">
            Ready to Experience {short_name}?
        </h3>

        <p style="
            font-size: 17px;
            margin: 0 0 26px;
            color: #555;
            line-height: 1.6;
        ">
            Get the best price and verified reviews on Amazon today.
        </p>

        <a href="{affiliate_link}"
        target="_blank"
        rel="nofollow"
        style="
            display: inline-flex;
            align-items: center;
            gap: 10px;
            background: linear-gradient(135deg, #ff9900, #ff6a00);
            color: #fff;
            padding: 16px 46px;
            text-decoration: none;
            border-radius: 999px;
            font-size: 18px;
            font-weight: 700;
            letter-spacing: 0.3px;
            box-shadow: 0 10px 25px rgba(255,153,0,0.35);
            transition: all 0.25s ease;
        "
        onmouseover="this.style.transform='translateY(-2px)'; this.style.boxShadow='0 14px 30px rgba(255,153,0,0.5)';"
        onmouseout="this.style.transform='translateY(0)'; this.style.boxShadow='0 10px 25px rgba(255,153,0,0.35)';"
        >
            🔥 Buy on Amazon
        </a>
    </div>

"""
    
    content = content.rstrip() + final_cta
    
    # Final comprehensive spacing cleanup after all content modifications
    # Remove excessive whitespace and clean up formatting
    content = re.sub(r'\n{4,}', '\n\n\n', content)  # Limit to maximum 3 consecutive newlines
    content = re.sub(r'</div>\s*\n\s*<', '</div>\n<', content)  # Clean spacing between divs
    content = re.sub(r'</p>\s*\n\s*<', '</p>\n<', content)  # Clean spacing between paragraphs
    content = re.sub(r'<br\s*/?\s*>\s*<br\s*/?\s*>', '<br><br>', content, flags=re.IGNORECASE)  # Clean multiple br tags
    content = re.sub(r'\s*<br\s*/?\s*>\s*', '<br>', content, flags=re.IGNORECASE)  # Clean spacing around br tags
    
    # Readability instructions were included in the prompt where enabled; no post-generation rewrite to save API quota

    return (title, content)


def extract_short_name(title):
    """Extract short product name from full title"""
    # Remove common suffixes and patterns
    short = re.sub(r'\(.*?\)', '', title)  # Remove parentheses
    short = re.sub(r'\[.*?\]', '', short)  # Remove brackets
    short = re.sub(r',.*$', '', short)     # Remove everything after comma
    short = re.sub(r'\s*-\s*.*$', '', short)  # Remove everything after dash
    
    # Take first 3-4 words
    words = short.strip().split()[:4]
    return ' '.join(words).strip()


def post_to_wordpress(article_data, product_data, categories, post_status, scheduled_time, config, log_message, generate_ai_content, delay_min=1.5, delay_max=3.0):
    """Post review article to WordPress"""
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
        wp_app_password = wp_config.get('app_password', '')
        
        if not all([wp_url, wp_user, wp_app_password]):
            log_message(f"   ⚠️ WordPress credentials not configured")
            return None
        
        title, content = article_data
        
        # Get or create categories
        category_ids = []
        for cat in categories:
            cat_id = get_or_create_category(cat, config, log_message)
            if cat_id:
                category_ids.append(cat_id)
        
        # Upload featured image
        featured_media_id = None
        if product_data.get('image_url'):
            try:
                log_message(f"   📸 Uploading featured image...")
                image_response = requests.get(product_data['image_url'], timeout=30)
                if image_response.status_code == 200:
                    # Detect image format from content
                    import imghdr
                    image_format = imghdr.what(None, image_response.content)
                    if image_format == 'jpeg':
                        mime_type = 'image/jpeg'
                        filename = 'product_image.jpg'
                    elif image_format == 'png':
                        mime_type = 'image/png'
                        filename = 'product_image.png'
                    elif image_format == 'webp':
                        mime_type = 'image/webp'
                        filename = 'product_image.webp'
                    else:
                        # Default to JPEG if format unknown
                        mime_type = 'image/jpeg'
                        filename = 'product_image.jpg'
                        log_message(f"   ℹ️ Unknown image format '{image_format}', defaulting to JPEG")
                    
                    # Add EXIF metadata (Keywords) - This also resizes and converts to WebP
                    image_content = add_exif_metadata(image_response.content, product_data['title'])
                    
                    # Since add_exif_metadata returns WebP
                    mime_type = 'image/webp'
                    filename = 'product_image.webp'
                    
                    media_url = f"{wp_url}/wp-json/wp/v2/media"
                    files = {'file': (filename, image_content, mime_type)}
                    media_response = requests.post(
                        media_url,
                        files=files,
                        auth=(wp_user, wp_app_password),
                        timeout=60
                    )
                    if media_response.status_code in [200, 201]:
                        media_data = media_response.json()
                        featured_media_id = media_data.get('id')
                        log_message(f"   ✅ Featured image uploaded: {featured_media_id}")
                    else:
                        log_message(f"   ⚠️ Failed to upload image: {media_response.status_code}")
                        log_message(f"   📄 Response: {media_response.text[:200]}")
                else:
                    log_message(f"   ⚠️ Failed to download image: {image_response.status_code}")
            except Exception as e:
                log_message(f"   ⚠️ Image upload error: {str(e)}")
        
        # Add delay before WordPress API calls
        delay_time = random.uniform(delay_min, delay_max)
        log_message(f"   ⏳ WordPress API delay: {delay_time:.1f}s")
        time.sleep(delay_time)
        
        # Prepare post data
        # Generate slug from title (remove everything after colon for clean URL)
        title_for_slug = title.split(':')[0].strip() if ':' in title else title
        post_data = {
            'title': title,
            'content': content,
            'categories': category_ids,
            'slug': re.sub(r'[^a-z0-9]+', '-', title_for_slug.lower()).strip('-')
        }
        
        # Add featured image if available
        if featured_media_id:
            post_data['featured_media'] = featured_media_id
        
        # Set status and date
        if post_status in ('schedule', 'future'):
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
        else:
            post_data['status'] = 'publish' if post_status == 'publish' else 'draft'
        
        # Post to WordPress
        posts_url = f"{wp_url}/wp-json/wp/v2/posts"
        response = requests.post(
            posts_url,
            json=post_data,
            auth=(wp_user, wp_app_password),
            timeout=60
        )
        
        if response.status_code in [200, 201]:
            response_data = response.json()
            post_url = response_data.get('link', '')
            post_id = response_data.get('id', 0)
            return (post_url, post_id)
        else:
            log_message(f"   ❌ WordPress error: {response.status_code} - {response.text[:200]}")
            return None
            
    except Exception as e:
        log_message(f"   ❌ WordPress posting error: {str(e)}")
        return None


def get_or_create_category(category_name, config, log_message):
    """Get existing category ID or create new one"""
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
        wp_app_password = wp_config.get('app_password', '')
        
        # Check if category exists
        categories_url = f"{wp_url}/wp-json/wp/v2/categories"
        response = requests.get(
            categories_url,
            params={'search': category_name},
            auth=(wp_user, wp_app_password),
            timeout=30
        )
        
        if response.status_code == 200:
            categories = response.json()
            for cat in categories:
                if cat['name'].lower() == category_name.lower():
                    return cat['id']
        
        # Create new category
        response = requests.post(
            categories_url,
            json={'name': category_name},
            auth=(wp_user, wp_app_password),
            timeout=30
        )
        
        if response.status_code in [200, 201]:
            return response.json()['id']
        
        return None
        
    except Exception as e:
        log_message(f"   ⚠️ Category error: {str(e)}")
        return None
