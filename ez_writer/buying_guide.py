"""
Buying Guide Article Generator Module
Generates comprehensive buying guide articles for product categories
"""

import os
import re
import time
import random
import requests
import os
import sys
import urllib.parse
import urllib.request

# Add better_bing_images to path
sys.path.append(os.path.join(os.path.dirname(__file__), 'better_bing_images'))
from bing import Bing
import io
import json
import hmac
import hashlib
import base64
from urllib.parse import urlencode, quote
from datetime import datetime, timedelta
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFont
from image_utils import add_exif_metadata
import readability
from bing_image_urls import bing_image_urls

# Global constants for robust scraping
MIN_DELAY = 3.0
MAX_DELAY = 6.0
REQUEST_TIMEOUT = 30
USER_AGENTS = [
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36',
    'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:122.0) Gecko/20100101 Firefox/122.0',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:122.0) Gecko/20100101 Firefox/122.0',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36 Edg/121.0.0.0'
]

def get_new_session():
    """Create a fresh session with rotated headers and identity"""
    session = requests.Session()
    ua = random.choice(USER_AGENTS)
    
    # Extract browser info from UA
    is_chrome = "Chrome" in ua
    is_edge = "Edg" in ua
    is_firefox = "Firefox" in ua
    
    headers = {
        'User-Agent': ua,
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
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
    }
    
    # Add modern platform hints for Chromium
    if is_chrome or is_edge:
        headers.update({
            'sec-ch-ua': '"Not A(Brand";v="99", "Google Chrome";v="121", "Chromium";v="121"',
            'sec-ch-ua-mobile': '?0',
            'sec-ch-ua-platform': '"Windows"'
        })
    
    session.headers.update(headers)
    return session

def extract_customer_reviews(soup):
    """Robustly extract customer review count and rating from product page soup"""
    rating = None
    review_count = None
    
    # 1. Try average-star-rating
    rating_elem = soup.select_one('[data-hook="average-star-rating"] .a-icon-alt')
    if rating_elem:
        rating_text = rating_elem.get_text(strip=True)
        match = re.search(r'(\d+\.?\d*)', rating_text)
        if match:
            rating = float(match.group(1))
            
    # 2. Try acrCustomerReviewText
    review_elem = soup.select_one('#acrCustomerReviewText')
    if review_elem:
        review_text = review_elem.get_text(strip=True)
        match = re.search(r'(\d+(?:,\d+)*)', review_text)
        if match:
            review_count = int(match.group(1).replace(',', ''))
            
    # 3. Fallback for rating
    if not rating:
        rating_elem = soup.select_one('i.a-star-5, i.a-star-4-5, i.a-star-4')
        if rating_elem:
            classes = rating_elem.get('class', [])
            for cls in classes:
                if cls.startswith('a-star-'):
                    try:
                        rating = float(cls.replace('a-star-', '').replace('-', '.'))
                        break
                    except: pass

    # 4. Fallback for review count
    if not review_count:
        review_elem = soup.select_one('[data-hook="total-review-count"]')
        if review_elem:
            text = review_elem.get_text(strip=True)
            match = re.search(r'(\d+(?:,\d+)*)', text)
            if match:
                review_count = int(match.group(1).replace(',', ''))
                
    return rating, review_count

def clean_product_titles_batch(raw_titles, keyword, load_config, generate_ai_content, log_message):
    """Batch clean product titles using AI for better formatting and concise table versions"""
    if not raw_titles:
        return [], []
        
    try:
        log_message(f"   🤖 Cleaning {len(raw_titles)} product titles using AI...")
        
        # Prepare the list for AI
        titles_list_str = "\n".join([f"{i+1}. {t}" for i, t in enumerate(raw_titles)])
        
        prompt = f"""
        I have a list of Amazon product titles for the category "{keyword}".
        Please clean them to be professional, SEO-friendly, and natural.
        
        For each title, provide:
        1. "Clean Title": A title between 50-80 characters. Remove filler words like "Upgrade", "2024", "Professional", "Updated Version", "Amazon's Choice", shipping info, and technical specs that aren't core to the model name.
        2. "Table Title": A very short version (Brand + Model) strictly under 40 characters for a comparison table.
        
        Input Titles:
        {titles_list_str}
        
        Format your response exactly like this for each:
        Product 1:
        Clean: [Clean Title]
        Table: [Table Title]
        
        Product 2:
        ...
        """
        
        config = load_config()
        response = scoped_generate_ai_content(prompt, config)
        
        cleaned_list = []
        table_list = []
        
        if response:
            # Parse responses
            for i in range(1, len(raw_titles) + 1):
                clean_match = re.search(rf"Product {i}:.*?Clean:\s*(.*?)(?:\n|$)", response, re.S | re.I)
                table_match = re.search(rf"Product {i}:.*?Table:\s*(.*?)(?:\n|$)", response, re.S | re.I)
                
                if clean_match:
                    cleaned_list.append(clean_match.group(1).strip())
                else:
                    # Fallback
                    t = raw_titles[i-1]
                    t = re.sub(r'\(.*?\)|\[.*?\]', '', t).strip()
                    cleaned_list.append(t[:80])
                    
                if table_match:
                    table_list.append(table_match.group(1).strip())
                else:
                    # Fallback
                    t = cleaned_list[-1]
                    table_list.append(t[:35])
        else:
            # Full fallback if AI fails
            for t in raw_titles:
                t_clean = re.sub(r'\(.*?\)|\[.*?\]', '', t).strip()
                cleaned_list.append(t_clean[:80])
                table_list.append(t_clean[:35])
                
        return cleaned_list, table_list
        
    except Exception as e:
        log_message(f"   ⚠️ AI title cleaning failed: {str(e)}")
        # Simple fallback
        res = []
        tab = []
        for t in raw_titles:
            tc = re.sub(r'\(.*?\)|\[.*?\]', '', t).strip()[:80]
            res.append(tc)
            tab.append(tc[:35])
        return res, tab

# Import partner tag helper
from app import get_partner_tag

def search_amazon_products(keyword, config, log_message, partner_tag=None):
    """Search Amazon products using web scraping (same approach as product_roundup.py)"""
    try:
        # Use web scraping approach (same as product_roundup.py)
        if partner_tag is None:
            partner_tag = get_partner_tag(config)
        log_message("   🛒 Searching Amazon using web scraping...")
        return search_amazon_scraping(keyword, partner_tag, log_message)

    except Exception as e:
        log_message(f"   ❌ Amazon search error: {str(e)[:100]}")
        return []


def search_amazon_paapi(keyword, access_key, secret_key, region, partner_tag, log_message):
    """Search Amazon products using official Product Advertising API"""
    try:
        # PA API 5.0 endpoint
        endpoint = f"https://webservices.amazon.{region}.amazonaws.com/paapi5/searchitems"

        # Create request payload
        payload = {
            "Keywords": keyword,
            "SearchIndex": "All",
            "ItemCount": 3,
            "Resources": [
                "ItemInfo.Title",
                "ItemInfo.Features",
                "ItemInfo.ProductInfo",
                "Images.Primary.Medium",
                "Offers.Listings.Price",
                "Offers.Listings.MerchantInfo",
                "CustomerReviews.Count",
                "CustomerReviews.StarRating"
            ]
        }

        # Create canonical request
        target = "com.amazon.paapi5.v1.ProductAdvertisingAPIv1.SearchItems"
        canonical_uri = "/paapi5/searchitems"
        canonical_querystring = ""
        canonical_headers = f"host:webservices.amazon.{region}.amazonaws.com\nx-amz-date:{get_amazon_timestamp()}\n"
        signed_headers = "host;x-amz-date"
        payload_str = json.dumps(payload)
        canonical_request = f"POST\n{canonical_uri}\n{canonical_querystring}\n{canonical_headers}\n{signed_headers}\n{hashlib.sha256(payload_str.encode('utf-8')).hexdigest()}"

        # Create signature
        algorithm = "AWS4-HMAC-SHA256"
        credential_scope = f"{get_amazon_date()}/{region}/ProductAdvertisingAPI/aws4_request"
        string_to_sign = f"{algorithm}\n{get_amazon_timestamp()}\n{credential_scope}\n{hashlib.sha256(canonical_request.encode('utf-8')).hexdigest()}"

        signing_key = get_signature_key(secret_key, get_amazon_date(), region, "ProductAdvertisingAPI")
        signature = hmac.new(signing_key, string_to_sign.encode('utf-8'), hashlib.sha256).hexdigest()

        # Create authorization header
        authorization_header = f"{algorithm} Credential={access_key}/{credential_scope}, SignedHeaders={signed_headers}, Signature={signature}"

        # Make request
        headers = {
            "Authorization": authorization_header,
            "Content-Type": "application/json; charset=UTF-8",
            "X-Amz-Date": get_amazon_timestamp(),
            "X-Amz-Target": target
        }

        response = requests.post(endpoint, headers=headers, data=payload_str, timeout=30)

        if response.status_code == 200:
            data = response.json()
            products = []

            if 'SearchResult' in data and 'Items' in data['SearchResult']:
                for item in data['SearchResult']['Items'][:3]:
                    product = extract_product_from_paapi_item(item, partner_tag)
                    if product:
                        products.append(product)
                        log_message(f"   ✅ Found product: {product['title'][:50]}...")

            return products
        else:
            log_message(f"   ❌ PA API error: {response.status_code} - {response.text[:200]}")
            return []

    except Exception as e:
        log_message(f"   ❌ PA API search failed: {str(e)[:100]}")
        return []


def search_amazon_scraping(keyword, partner_tag, log_message):
    """Fallback: Search Amazon products using web scraping (same approach as product_roundup.py)"""
    try:
        products = []
        log_message(f"   🔍 Searching Amazon for: {keyword}")
        
        # Add delay to avoid rate limiting
        time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))
        
        session = get_new_session()
        
        # Search with FULL KEYWORD - Try multiple pages if needed
        asins_found = []
        log_message(f"   📋 Searching Amazon with full keyword: '{keyword}'")
        
        # Try up to 3 pages to get enough ASINs
        max_pages = 3
        for page in range(1, max_pages + 1):
            if len(asins_found) >= 12:  # Get plenty 
                break
                
            search_url = f"https://www.amazon.com/s?k={keyword.replace(' ', '+')}&page={page}&ref=nb_sb_noss"
            
            # Use multi-UA loop for search page (following amazon_video_maker strategy)
            page_success = False
            for ua_idx, ua in enumerate(USER_AGENTS):
                try:
                    time.sleep(random.uniform(4.0, 7.0))
                    headers = {
                        "User-Agent": ua,
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
                        "Accept-Encoding": "gzip, deflate, br",
                        "Accept-Language": "en-US,en;q=0.9",
                        "Referer": "https://www.google.com/",
                    }
                    
                    response = requests.get(search_url, headers=headers, timeout=REQUEST_TIMEOUT, allow_redirects=True)
                    html_lower = response.text.lower()
                    
                    if response.status_code == 200 and len(response.text) > 10000 and "robot check" not in html_lower and "captcha" not in html_lower:
                        page_success = True
                        break
                except:
                    continue
                
            if page_success:
                try:
                    soup = BeautifulSoup(response.content, 'html.parser')
                    
                    # Extraction methods
                    current_asins = []
                    
                    # Method 1 & 2 combined
                    asin_elements = soup.find_all(attrs={'data-asin': True})
                    for elem in asin_elements:
                        asin = elem.get('data-asin', '').strip()
                        # Ensure uniqueness by checking both asins_found and current_asins
                        if asin and len(asin) == 10 and asin not in asins_found and asin not in current_asins:
                            current_asins.append(asin)
                    
                    # Method 3: /dp/ links
                    if not current_asins:
                        dp_links = soup.find_all('a', href=re.compile(r'/dp/([A-Z0-9]{10})'))
                        for link in dp_links:
                            match = re.search(r'/dp/([A-Z0-9]{10})', link['href'])
                            if match:
                                asin = match.group(1)
                                if asin and asin not in asins_found and asin not in current_asins:
                                    current_asins.append(asin)
                                    
                    asins_found.extend(current_asins)
                    log_message(f"   ✅ Page {page}: Found {len(current_asins)} new ASINs (Total: {len(asins_found)})")
                except Exception as e:
                    log_message(f"   ⚠️ Page {page} parse error: {str(e)[:50]}")
            else:
                log_message(f"   ⚠️ Page {page} unavailable, trying shift...")
                time.sleep(10)
                continue
        
        if not asins_found:
            log_message(f"   ❌ No ASINs found")
            return []
        
        # Limit to 3-5 products for Buying Guide
        target_asins = asins_found[:5]
        log_message(f"   📦 Found {len(asins_found)} ASINs, scraping top {len(target_asins)}...")
        
        raw_titles = []
        temp_products = []

        # Scrape individual product pages
        for i, asin in enumerate(target_asins):
            retry_count = 0
            success = False
            
            while retry_count < 3 and not success:
                # Try multiple user agents for THIS product attempt (following amazon_video_maker strategy)
                for ua_idx, ua in enumerate(USER_AGENTS):
                    try:
                        # Heavy delay between attempts, slight delay between UAs
                        wait_time = random.uniform(MIN_DELAY, MAX_DELAY) + (retry_count * 10)
                        if ua_idx > 0: wait_time = random.uniform(2.0, 4.0)
                        time.sleep(wait_time)
                        
                        headers = {
                            "User-Agent": ua,
                            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
                            "Accept-Encoding": "gzip, deflate, br",
                            "Accept-Language": "en-US,en;q=0.9",
                            "Referer": "https://www.google.com/",
                        }
                        
                        product_url = f"https://www.amazon.com/dp/{asin}?th=1&psc=1"
                        response = requests.get(product_url, headers=headers, timeout=REQUEST_TIMEOUT)
                        html_lower = response.text.lower()
                        
                        if response.status_code == 200 and len(response.text) > 10000 and "robot check" not in html_lower and "captcha" not in html_lower:
                            soup = BeautifulSoup(response.content, 'html.parser')
                            
                            # 1. Title Extraction
                            title_str = None
                            title_selectors = ['#productTitle', 'span#productTitle', '#title', 'h1#title', 'h1']
                            for selector in title_selectors:
                                element = soup.select_one(selector)
                                if element and element.get_text().strip():
                                    title_str = element.get_text().strip()
                                    break
                            
                            if not title_str:
                                meta_title = soup.find('meta', {'name': 'title'})
                                if meta_title:
                                    title_str = meta_title.get('content', '').strip()
                                    
                            if not title_str:
                                og_title = soup.find('meta', {'property': 'og:title'})
                                if og_title:
                                    title_str = og_title.get('content', '').strip()

                            if not title_str:
                                if ua_idx == len(USER_AGENTS) - 1:
                                    log_message(f"   ⚠️ Could not find title for {asin}, skipping...")
                                continue

                            # 2. Rating/Reviews
                            rating, review_count = extract_customer_reviews(soup)
                            
                            # 3. Price
                            price = None
                            price_selectors = [
                                '.a-price .a-offscreen', 
                                '#priceblock_ourprice', 
                                '#priceblock_dealprice',
                                '.a-section.a-spacing-none.a-spacing-top-mini .a-color-price'
                            ]
                            for sel in price_selectors:
                                p_elem = soup.select_one(sel)
                                if p_elem:
                                    price = p_elem.get_text().strip()
                                    break
                            
                            # 4. Image
                            image_url = None
                            img_elem = soup.select_one('#landingImage, #imgBlkFront, .a-dynamic-image')
                            if img_elem:
                                if img_elem.get('data-old-hires'):
                                    image_url = img_elem.get('data-old-hires')
                                elif img_elem.get('data-a-dynamic-image'):
                                    try:
                                        img_data = json.loads(img_elem.get('data-a-dynamic-image'))
                                        image_url = list(img_data.keys())[-1]
                                    except: pass
                                
                                if not image_url:
                                    image_url = img_elem.get('src')

                            # 5. Build Product Object
                            affiliate_link = f"https://www.amazon.com/dp/{asin}?tag={partner_tag}"
                            
                            product = {
                                'asin': asin,
                                'raw_title': title_str,
                                'price': price or "Check Price",
                                'rating': rating or 4.5,
                                'review_count': review_count or 100,
                                'image_url': image_url,
                                'affiliate_link': affiliate_link
                            }
                            
                            temp_products.append(product)
                            raw_titles.append(title_str)
                            log_message(f"   ✅ Scraped {i+1}/{len(target_asins)}: {asin}")
                            success = True
                            break
                        else:
                            if ua_idx == len(USER_AGENTS) - 1:
                                log_message(f"   ⚠️ Block for {asin}, retry {retry_count+1}...")
                            continue

                    except Exception as e:
                        if ua_idx == len(USER_AGENTS) - 1:
                            log_message(f"   ⚠️ Error ASIN {asin}: {str(e)[:50]}")
                        continue
                
                if success:
                    break
                
                retry_count += 1
                time.sleep(20) # Delay between retries

        # Batch Clean Titles if we have products
        if temp_products:
            # We need load_config and generate_ai_content which aren't passed here
            # But search_amazon_products (caller) has config.
            # However, for simplicity let's just use manual cleaning here or assume
            # titles are cleaned later.
            
            # Since this module doesn't use comparison tables, we just need clean titles
            for prod in temp_products:
                t = prod['raw_title']
                t = re.sub(r'\s+', ' ', t).strip()
                t = re.sub(r'\(.*?\)|\[.*?\]', '', t).strip()
                t = re.sub(r'[–-]\s*\d+.*$', '', t)
                # Remove common filler
                t = t.replace("Upgrade", "").replace("2024", "").replace("2023", "").strip()
                prod['title'] = t[:120] # No dots!
                products.append(prod)

        return products
        
    except Exception as e:
        log_message(f"   ❌ Amazon scraping fully failed: {str(e)}")
        return []


def extract_product_from_paapi_item(item, partner_tag):
    """Extract product information from PA API response item"""
    try:
        asin = item.get('ASIN', '')

        # Title
        title = ""
        if 'ItemInfo' in item and 'Title' in item['ItemInfo']:
            title = item['ItemInfo']['Title'].get('DisplayValue', '')

        # Price
        price = None
        if 'Offers' in item and 'Listings' in item['Offers']:
            for listing in item['Offers']['Listings']:
                if 'Price' in listing:
                    amount = listing['Price'].get('DisplayAmount', '')
                    if amount:
                        price = amount
                        break

        # Rating
        rating = None
        if 'CustomerReviews' in item and 'StarRating' in item['CustomerReviews']:
            rating = float(item['CustomerReviews']['StarRating'].get('Value', 0))

        # Review count
        review_count = None
        if 'CustomerReviews' in item and 'Count' in item['CustomerReviews']:
            review_count = int(item['CustomerReviews']['Count'])

        # Image
        image_url = None
        if 'Images' in item and 'Primary' in item['Images']:
            image_url = item['Images']['Primary'].get('URL', '')

        # Affiliate link
        affiliate_link = f"https://www.amazon.com/dp/{asin}?tag={partner_tag}"

        return {
            'title': title,
            'price': price,
            'rating': rating,
            'review_count': review_count,
            'image_url': image_url,
            'affiliate_link': affiliate_link,
            'asin': asin
        }

    except Exception as e:
        return None


def get_amazon_timestamp():
    """Get current timestamp in Amazon format"""
    return datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')


def get_amazon_date():
    """Get current date in Amazon format"""
    return datetime.utcnow().strftime('%Y%m%d')


def sign(key, msg):
    """Sign message with key"""
    return hmac.new(key, msg.encode('utf-8'), hashlib.sha256).digest()


def get_signature_key(key, date_stamp, region_name, service_name):
    """Generate AWS signature key"""
    k_date = sign(("AWS4" + key).encode('utf-8'), date_stamp)
    k_region = sign(k_date, region_name)
    k_service = sign(k_region, service_name)
    k_signing = sign(k_service, "aws4_request")
    return k_signing


def insert_amazon_products_into_article(article_html, products, keyword, log_message):
    """Insert Amazon product cards at strategic positions in the article"""
    try:
        if not products or len(products) == 0:
            log_message(f"   🛒 No products to insert")
            return article_html

        log_message(f"   🛒 Inserting {len(products)} Amazon product cards...")

        # Generate product cards
        product_cards = []
        for i, product in enumerate(products[:3]):
            card_html = generate_product_card_html(product, i + 1)
            product_cards.append(card_html)

        # Strategic insertion at multiple positions
        result_parts = []
        content_to_process = article_html

        # Position 1: Before first H2
        if '<h2' in content_to_process and len(product_cards) > 0:
            h2_pos = content_to_process.find('<h2')
            result_parts.append(content_to_process[:h2_pos])
            result_parts.append(product_cards[0])
            content_to_process = content_to_process[h2_pos:]
        else:
            result_parts.append(content_to_process)
            content_to_process = ""

        # Position 2: After table (if exists)
        if content_to_process and '</table>' in content_to_process and len(product_cards) > 1:
            table_end_pos = content_to_process.find('</table>') + 8
            result_parts.append(content_to_process[:table_end_pos])
            result_parts.append(product_cards[1])
            content_to_process = content_to_process[table_end_pos:]
        # If no table, keep processing for next position

        # Position 3: Before FAQ (if exists)
        if content_to_process and 'Frequently Asked Questions' in content_to_process and len(product_cards) > 2:
            faq_pos = content_to_process.find('<h2>Frequently Asked Questions</h2>')
            if faq_pos != -1:
                result_parts.append(content_to_process[:faq_pos])
                result_parts.append(product_cards[2])
                result_parts.append(content_to_process[faq_pos:])
            else:
                result_parts.append(content_to_process)
        else:
            # If no FAQ or no more cards, append remaining content
            result_parts.append(content_to_process)

        final_html = ''.join(result_parts)
        log_message(f"   ✅ Successfully inserted {len(product_cards)} product cards")
        return final_html

    except Exception as e:
        log_message(f"   ⚠️ Failed to insert Amazon products: {str(e)[:100]}")
        return article_html


def generate_product_card_html(product, position):
    """Generate HTML for Amazon product card"""
    try:
        title = product.get('title', 'Product Title')[:80]
        rating = product.get('rating', 0)
        review_count = product.get('review_count', 0)
        image_url = product.get('image_url', '')
        affiliate_link = product.get('affiliate_link', '#')

        # Generate star rating HTML
        stars_html = ""
        if rating and rating > 0:
            full_stars = int(rating)
            half_star = rating - full_stars >= 0.5
            empty_stars = 5 - full_stars - (1 if half_star else 0)

            stars_html += "⭐" * full_stars
            if half_star:
                stars_html += "⭐"  # Could use half star, but keeping simple
            stars_html += "☆" * empty_stars
            stars_html += f" {rating}/5"

        # Format review count
        if review_count and review_count > 0:
            if review_count >= 1000:
                review_text = f"({review_count//1000}K+ reviews)"
            else:
                review_text = f"({review_count} reviews)"
        else:
            review_text = ""

        # Card colors based on position
        card_styles = [
            "border: 2px solid #ff9900; background: linear-gradient(135deg, #fff8e1 0%, #ffffff 100%);",
            "border: 2px solid #146eb4; background: linear-gradient(135deg, #e3f2fd 0%, #ffffff 100%);",
            "border: 2px solid #5cb85c; background: linear-gradient(135deg, #e8f5e8 0%, #ffffff 100%);"
        ]

        ribbon_styles = [
            "background: linear-gradient(135deg, #ff6b35 0%, #f7931e 100%);",
            "background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);",
            "background: linear-gradient(135deg, #11998e 0%, #38ef7d 100%);"
        ]

        ribbon_texts = ["🔥 Hot Pick", "⭐ Editor's Choice", "💰 Best Value"]

        card_style = card_styles[position - 1] if position <= len(card_styles) else card_styles[0]
        ribbon_style = ribbon_styles[position - 1] if position <= len(ribbon_styles) else ribbon_styles[0]
        ribbon_text = ribbon_texts[position - 1] if position <= len(ribbon_texts) else ribbon_texts[0]

        card_html = f'''
<div style="position: relative; {card_style} border-radius: 15px; padding: 20px; margin: 30px 0; box-shadow: 0 8px 25px rgba(0,0,0,0.15); overflow: hidden;">
    <div style="position: absolute; top: -1px; right: -1px; {ribbon_style} color: white; padding: 8px 15px; font-weight: bold; box-shadow: 0 3px 8px rgba(0,0,0,0.2); z-index: 10; border-radius: 0 15px 0 15px; font-size: 12px;">
        {ribbon_text}
    </div>

    <div style="display: flex; gap: 20px; align-items: center;">
        <div style="flex: 0 0 150px;">
            <a href="{affiliate_link}" target="_blank" rel="nofollow sponsored" style="text-decoration: none;">
                <img src="{image_url}" alt="{title}" loading="lazy" decoding="async" style="width: 150px; height: 150px; object-fit: contain; border-radius: 10px; border: 1px solid #ddd;">
            </a>
        </div>

        <div style="flex: 1;">
            <h3 style="margin: 0 0 10px 0; font-size: 18px; line-height: 1.3;">
                <a href="{affiliate_link}" target="_blank" rel="nofollow sponsored" style="text-decoration: none; color: #333;">
                    {title}
                </a>
            </h3>

            <div style="margin-top: 25px; text-align: center;">
                <a href="{affiliate_link}" target="_blank" rel="nofollow sponsored" style="display: inline-block; background: linear-gradient(135deg, #FF9900 0%, #FFB347 100%); color: white; padding: 15px 35px; text-decoration: none; border-radius: 50px; font-weight: bold; font-size: 18px; box-shadow: 0 5px 20px rgba(255, 153, 0, 0.4); transition: all 0.3s ease; border: 2px solid #FF8C00;">🛒 Check Price on Amazon</a>
            </div>
        </div>
    </div>
</div>
'''

        return card_html

    except Exception as e:
        return f'<p>Error generating product card: {str(e)}</p>'


def generate_articles(keywords, post_status, schedule_date, schedule_time, posts_per_day, word_count, year,
                     socketio, generation_state, load_config, save_history, load_history, log_message, generate_ai_content, generate_openrouter_image=None, generate_google_image=None, search_duckduckgo_image=None, include_year_in_title=False, keyword_as_post_slug=False, delay_min=1.5, delay_max=3.0, default_category=None, show_featured_image=True):
    """
    Generate buying guide articles for product categories
    keywords: List of dicts with format: {'keyword': 'Gaming Laptops', 'category': 'Technology'} or list of strings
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
        app_config['keyword_as_post_slug'] = keyword_as_post_slug
        # Note: We don't save the config here as it's done in the main app
        
        log_message("="*60)
        log_message("🔄 Starting Buying Guide Article Generation")
        log_message(f"📊 Total guides to generate: {len(keywords)}")
        log_message(f"📝 Target word count: {word_count} words")
        log_message(f"📮 Post status: {post_status}")
        if post_status in ('schedule', 'future'):
            log_message(f"📅 Scheduling: {posts_per_day} posts/day starting {schedule_date} at {schedule_time}")
        log_message("="*60)
        
        # Calculate scheduling
        scheduled_times = []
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
            
            log_message(f"📅 Scheduling {total_posts} guides: {posts_per_day} per day over {days_needed} days")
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

        # Process each keyword
        for idx, keyword_data in enumerate(keywords, 1):
            if not generation_state.get('is_generating', False):
                log_message("⏹ Generation stopped by user")
                break
            
            generation_state['current_article'] = idx
            
            # Handle both dict format (new) and string format (backward compatibility)
            if isinstance(keyword_data, dict):
                keyword = keyword_data.get('keyword', '').strip()
                user_categories = [x.strip() for x in keyword_data.get('category', '').split(',') if x.strip()]
            else:
                # Parse string format: keyword, cat1, cat2, cat3
                parts = [x.strip() for x in str(keyword_data).split(',')]
                keyword = parts[0] if parts else ''
                user_categories = parts[1:] if len(parts) > 1 else []
            
            # Add default categories for Buying Guide
            default_categories = [default_category if default_category else app_config.get('default_category_buying_guide', 'Buying Guide')]
            categories = default_categories + user_categories
            # Remove duplicates while preserving order
            seen = set()
            categories = [x for x in categories if not (x in seen or seen.add(x))]
            
            # Extract category for use in image processing
            category = categories[0] if categories else 'Buying Guide'
            
            emit_step_progress(0.05, f"Guide {idx}/{len(keywords)}: Initializing {keyword}...")
            log_message(f"\n{'='*60}")
            log_message(f"📝 Guide {idx}/{len(keywords)}: {keyword}")
            log_message(f"📁 Categories: {', '.join(categories)}")
            log_message(f"{'='*60}")
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Generation stopped by user")
                break
            
            # Generate buying guide article
            emit_step_progress(0.35, f"Guide {idx}/{len(keywords)}: Writing buying guide with AI...")
            log_message(f"   🤖 Generating buying guide with AI...")
            article_html, guide_title = generate_buying_guide_article(keyword, category, app_config, word_count, year, log_message, generate_ai_content)
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Generation stopped by user")
                break

            if not article_html:
                log_message(f"   ❌ Failed to generate article")
                continue
            
            # Search and add Amazon products (3 products with affiliate links)
            emit_step_progress(0.60, f"Guide {idx}/{len(keywords)}: Searching Amazon products...")
            amazon_products = []
            if app_config.get('use_paapi', False) or get_partner_tag(app_config):
                log_message(f"   🛒 Searching for Amazon products...")
                amazon_products = search_amazon_products(keyword, app_config, log_message)
                
                if amazon_products:
                    article_html = insert_amazon_products_into_article(article_html, amazon_products, keyword, log_message)
                    log_message(f"   ✅ Added {len(amazon_products)} Amazon product cards")
                else:
                    log_message(f"   ⚠️ No Amazon products found")
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Generation stopped by user")
                break

            # Search and add Amazon product images (3 images from products)
            emit_step_progress(0.75, f"Guide {idx}/{len(keywords)}: Processing images...")
            log_message(f"   🖼️ Processing Amazon product images...")
            used_image_urls = set()
            content_with_images, featured_image_id = add_images_to_content(
                article_html, keyword, guide_title, category, amazon_products, 
                used_image_urls, app_config, log_message, generate_ai_content,
                generate_openrouter_image, generate_google_image, search_duckduckgo_image,
                show_featured_image=show_featured_image
            )
            article_html = content_with_images
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Generation stopped by user")
                break

            # Post to WordPress
            emit_step_progress(0.85, f"Guide {idx}/{len(keywords)}: Publishing to WordPress...")
            scheduled_time = scheduled_times[idx-1] if scheduled_times else None
            log_message(f"   📤 Posting to WordPress...")
            
            wp_result = post_to_wordpress(
                article_html, guide_title, keyword, categories, app_config, post_status, 
                scheduled_time, log_message, generate_ai_content, featured_image_id, delay_min, delay_max
            )
            
            if wp_result:
                post_id, post_url = wp_result
                log_message(f"   ✅ Successfully posted! Post ID: {post_id}")
                log_message(f"   🔗 URL: {post_url}")
                
                # Save to history
                history = load_history()
                history.insert(0, {
                    'id': post_id,
                    'title': guide_title,
                    'keyword': keyword,
                    'type': 'Buying Guide',
                    'category': ', '.join(categories),
                    'status': 'schedule' if post_status in ('schedule', 'future') else post_status,
                    'url': post_url,
                    'date': scheduled_time.strftime('%Y-%m-%d %H:%M') if scheduled_time else datetime.now().strftime('%Y-%m-%d %H:%M'),
                    'word_count': len(re.sub(r'<[^>]+>', '', article_html).split()),
                    'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                })
                save_history(history)
                
            else:
                log_message(f"   ❌ Failed to post to WordPress")
            
            emit_step_progress(1.0, f"Guide {idx}/{len(keywords)}: Completed")

            # Add delay between articles
            if idx < len(keywords):
                delay = random.uniform(3, 6)
                log_message(f"   ⏳ Waiting {delay:.1f}s before next guide...")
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
            log_message("✅ Buying guide generation completed!")
            log_message("="*60)
        
    except Exception as e:
        log_message(f"❌ Error in article generation: {str(e)}")
    finally:
        was_stopped = not generation_state.get('is_generating', True)
        generation_state['is_generating'] = False
        socketio.emit('generation_complete', {'success': not was_stopped, 'stopped': was_stopped})


def generate_buying_guide_article(keyword, category, config, word_count, year, log_message, generate_ai_content, show_featured_image=True):
    """Generate buying guide article using AI"""
    try:
        # Wrap generate_ai_content to ensure the module prompt key is used for all generation steps
        def scoped_generate_ai_content(prompt, cfg, topic=None, module_prompt_key=None):
            return generate_ai_content(prompt, cfg, topic=topic, 
                                     module_prompt_key=module_prompt_key or 'prompt_buying_guide')

        # Get include_year_in_title setting
        include_year = config.get('include_year_in_title', False)
        
        # Use provided year or fallback to config/default
        if not year:
            year = config.get('year', '2025')
        
        # 12 different title format variations
        if include_year:
            title_formats = [
                "[Product] Buying Guide {year}",
                "Best [Product] Buying Guide {year}",
                "[Product] Shopping Guide {year}",
                "Ultimate [Product] Buying Guide {year}",
                "Complete [Product] Buying Guide {year}",
                "[Product] Buyer's Guide {year}",
                "How to Choose [Product] {year}",
                "[Product] Selection Guide {year}",
                "Expert [Product] Buying Guide {year}",
                "[Product] Purchase Guide {year}",
                "Smart [Product] Buying Guide {year}",
                "Best [Product] Buying Guide {year}"
            ]
        else:
            title_formats = [
                "[Product] Buying Guide",
                "Best [Product] Buying Guide",
                "[Product] Shopping Guide",
                "Ultimate [Product] Buying Guide",
                "Complete [Product] Buying Guide",
                "[Product] Buyer's Guide",
                "How to Choose [Product]",
                "[Product] Selection Guide",
                "Expert [Product] Buying Guide",
                "[Product] Purchase Guide",
                "Smart [Product] Buying Guide",
                "Best [Product] Buying Guide"
            ]
        
        # Randomly select a format
        selected_format = random.choice(title_formats)
        
        # Generate SEO-optimized title
        if include_year:
            title_prompt = f"""Generate a SHORT, compelling buying guide title for: {keyword}

Requirements:
- Maximum 60 characters (STRICT)
- Include year {year}
- Use this format style: "{selected_format}"
- Natural and engaging
- SEO-friendly

Examples:
- "Gaming Laptop Buying Guide 2025"
- "Best Wireless Headphones Guide 2025"
- "Ultimate Air Purifier Guide 2025"
- "Complete Smart TV Buying Guide 2025"
- "How to Choose Running Shoes 2025"

Return only the title, nothing else."""
        else:
            title_prompt = f"""Generate a SHORT, compelling buying guide title for: {keyword}

Requirements:
- Maximum 60 characters (STRICT)
- Use this format style: "{selected_format}"
- Natural and engaging
- SEO-friendly

Examples:
- "Gaming Laptop Buying Guide"
- "Best Wireless Headphones Guide"
- "Ultimate Air Purifier Guide"
- "Complete Smart TV Buying Guide"
- "How to Choose Running Shoes"

Return only the title, nothing else."""

        title, _ = scoped_generate_ai_content(title_prompt, config)
        if not title:
            # Fallback: Create short title manually
            if include_year:
                title = f"{keyword} Buying Guide {year}"
            else:
                title = f"{keyword} Buying Guide"
        else:
            title = title.strip().strip('"').strip("'")
            # Enforce length limit
            if len(title) > 80:
                title = title[:80] # Removed dots per user request
        
        log_message(f"      📝 Title: {title} ({len(title)} chars)")
    
    # Generate buying guide content
        prompt = f"""Write a comprehensive, expert-level buying guide article about: {keyword}

TITLE: {title}
**IMPORTANT: Do NOT include the title in the article content. WordPress will display the title separately.**

CRITICAL WORD COUNT: The article MUST be {word_count} words. This is MANDATORY. Write complete, comprehensive, detailed content.

ARTICLE STRUCTURE:

[FEATURED_IMAGE_PLACEHOLDER]

1. Introduction (2-3 paragraphs)
   - Why this guide matters
   - What readers will learn
   - Brief overview of the market

2. Key Factors to Consider
   <h2>What to Look for When Buying {category}</h2>
   Create 6-8 major factors with H3 subheadings:
   <h3>1. [Factor Name]</h3>
   <p>Detailed explanation of this factor, why it matters, what to look for...</p>
   
   Examples of factors:
   - Budget & Price Range
   - Performance Specifications
   - Build Quality & Durability
   - Features & Functionality
   - Brand Reputation
   - Warranty & Support
   - Size & Portability (if applicable)
   - User Reviews & Ratings

3. Types/Categories Comparison
   <h2>Different Types of {category}</h2>
   <div style="overflow-x: auto; margin: 30px 0; box-shadow: 0 4px 6px rgba(0,0,0,0.1); border-radius: 10px;">
   <table style="width: 100%; border-collapse: collapse; border-radius: 10px; overflow: hidden;">
   <thead>
   <tr style="background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);">
   <th style="padding: 18px 15px; color: white; font-weight: 600; text-align: left; font-size: 16px;">Type</th>
   <th style="padding: 18px 15px; color: white; font-weight: 600; text-align: center; font-size: 16px; border-left: 2px solid rgba(255,255,255,0.2);">Best For</th>
   <th style="padding: 18px 15px; color: white; font-weight: 600; text-align: center; font-size: 16px; border-left: 2px solid rgba(255,255,255,0.2);">Price Range</th>
   <th style="padding: 18px 15px; color: white; font-weight: 600; text-align: center; font-size: 16px; border-left: 2px solid rgba(255,255,255,0.2);">Key Advantage</th>
   </tr>
   </thead>
   <tbody>
   (Create 3-5 rows comparing different types/categories, use alternating colors)
   </tbody>
   </table>
   </div>

4. Common Mistakes to Avoid
   <h2>Common Buying Mistakes to Avoid</h2>
   List 5-7 mistakes with explanations:
   <h3>❌ Mistake: [Mistake Name]</h3>
   <p><strong>Why it's bad:</strong> Explanation...</p>
   <p><strong>What to do instead:</strong> Better approach...</p>

5. Budget Breakdown
   <h2>Budget Guidelines: How Much Should You Spend?</h2>
   Create price tier breakdown:
   - Entry-Level ($X - $Y): What to expect...
   - Mid-Range ($X - $Y): Sweet spot for most buyers...
   - Premium ($X - $Y): For enthusiasts and professionals...
   - Luxury ($X+): Top-tier features...

6. Expert Tips & Pro Advice
   <h2>Expert Tips for Getting the Best Deal</h2>
   Provide 5-8 actionable tips:
   - When to buy (seasonal sales, timing)
   - Where to buy (retailers, online vs in-store)
   - How to spot deals
   - Warranty considerations
   - Return policies
   - Testing before buying
   - etc.

7. FAQs Section
   <h2>Frequently Asked Questions</h2>
   Create 7-10 relevant FAQs:
   <h3>Q: [Common Question]?</h3>
   <p>A: [Detailed Answer]</p>

8. Final Recommendations
   <h2>Our Final Recommendations</h2>
   - Best for Budget-Conscious Buyers
   - Best Overall Value
   - Best Premium Option
   - Best for Beginners
   - Best for Advanced Users
   (Provide specific recommendations with reasoning)

9. Conclusion
   <h2>Conclusion: Making the Right Choice</h2>
   - Summary of key points
   - Encourage readers to prioritize their needs
   - Call to action

WRITING GUIDELINES:
- Use an expert, authoritative tone
- Be comprehensive but accessible
- Include specific examples and scenarios
- Use bullet points and lists where appropriate
- Add helpful tips in callout boxes: <div style="background: #f8f9fa; border-left: 4px solid #667eea; padding: 15px; margin: 20px 0;"><strong>💡 Pro Tip:</strong> [Tip content]</div>
- Make it actionable and practical
- Focus on educating the reader
- Use transition words for flow
- Include real-world examples
- Be honest about pros and cons
- USE HTML ONLY - NO MARKDOWN (use <strong></strong> NOT **text**)
- DO NOT USE: **bold**, *italic*, ***bold italic*** - these are FORBIDDEN

#Writing Guidelines
Tone: Write conversationally, like sharing your experience with a friend. Use empathy, relatable anecdotes, and a natural flow to engage readers.
Readability: Keep sentences short and avoid jargon. Use simple language and concise paragraphs for a high Flesch-Kincaid Reading Ease score of 95+. Flesch-Kincaid Reading Ease = 206.835 - 1.015 x (words/sentences) - 84.6 x (syllables/words).
Authenticity: Avoid promotional language. Offer truthful insights by balancing strengths and areas for improvement.
SEO Best Practices:
Incorporate the focus keyword naturally throughout the review, especially in headings and body text.
Address related search intents by including relevant keywords naturally.
Structure content with headings, subheadings, and bullet points for easy scanning.

**CRITICAL: Start the article content directly with the introduction paragraph. Do NOT include any H1 title tag. The title will be displayed separately by WordPress.**

Return ONLY the complete HTML article with proper HTML formatting and NO MARKDOWN. Do NOT include any markdown code blocks or explanations."""

        # Readability snippet is injected by app.generate_ai_content centrally to avoid duplicates

        content, api_used = scoped_generate_ai_content(prompt, config, topic=keyword)
        
        if content:
            # Clean up the content
            content = content.strip()
            if content.startswith('```html'):
                content = content[7:]
            if content.startswith('```'):
                content = content[3:]
            if content.endswith('```'):
                content = content[:-3]
            content = content.strip()
            
            # Convert any remaining markdown to HTML
            # Bold: **text** or ***text*** -> <strong>text</strong>
            content = re.sub(r'\*\*\*([^\*]+)\*\*\*', r'<strong>\1</strong>', content)  # ***bold***
            content = re.sub(r'\*\*([^\*]+)\*\*', r'<strong>\1</strong>', content)  # **bold**
            # Italic: *text* -> <em>text</em>
            content = re.sub(r'(?<!\*)\*(?!\*)([^\*]+)\*(?!\*)', r'<em>\1</em>', content)  # *italic*
            
            # Remove any H1 title from the content (WordPress post title is enough)
            # Remove leading H1 if present
            if content.startswith('<h1>'):
                first_h1_end = content.find('</h1>')
                if first_h1_end != -1:
                    content = content[first_h1_end + 5:].strip()
            
            # Calculate word count
            text_only = re.sub(r'<[^>]+>', '', content)
            actual_word_count = len(text_only.split())
            log_message(f"      📊 Word count: {actual_word_count} words (target: {word_count})")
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
            log_message(f"      ✅ Article generated with {api_used}")
            
            return (content, title)
        else:
            log_message(f"      ❌ AI generation failed")
            return (None, None)
            
    except Exception as e:
        log_message(f"      ❌ Error generating article: {str(e)}")
        import traceback
        traceback.print_exc()
        return (None, None)


def post_to_wordpress(content, title, keyword, categories, config, status, scheduled_time, log_message, generate_ai_content, featured_image_id=None, delay_min=1.5, delay_max=3.0):
    """Post buying guide article to WordPress"""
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
        
        # Get or create categories (handle multiple)
        category_ids = []
        for category_name in categories:
            category_id = get_or_create_category(category_name, config, log_message)
            if category_id:
                category_ids.append(category_id)
        
        # Create post
        # Generate slug - use keyword if option is enabled
        keyword_as_post_slug = config.get('keyword_as_post_slug', False)
        if keyword_as_post_slug:
            slug = re.sub(r'[^a-z0-9]+', '-', keyword.lower()).strip('-')
            log_message(f"      ✓ Using keyword as post slug: {slug}")
        else:
            slug = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')
        
        post_data = {
            'title': title,
            'content': content,
            'categories': category_ids if category_ids else [1],
            'slug': slug,
        }
        
        # Add featured image if provided
        if featured_image_id:
            post_data['featured_media'] = featured_image_id
            log_message(f"      🖼️ Featured image set (ID: {featured_image_id})")
        
        # Set status and date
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
        
        time.sleep(random.uniform(delay_min, delay_max))
        delay_time = random.uniform(delay_min, delay_max)
        log_message(f"   ⏳ WordPress API delay: {delay_time:.1f}s")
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
        wp_password = wp_config.get('app_password', '')
        
        # Search for existing category
        search_url = f"{wp_url}/wp-json/wp/v2/categories?search={category_name}"
        response = requests.get(search_url, auth=(wp_user, wp_password))
        
        if response.status_code == 200:
            categories = response.json()
            # Check if exact match exists
            for cat in categories:
                if cat.get('name', '').lower() == category_name.lower():
                    log_message(f"      📁 Using existing category: {category_name} (ID: {cat['id']})")
                    return cat['id']
        
        # Create new category if not found
        create_url = f"{wp_url}/wp-json/wp/v2/categories"
        create_data = {'name': category_name}
        response = requests.post(create_url, json=create_data, auth=(wp_user, wp_password))
        
        if response.status_code == 201:
            category_id = response.json().get('id')
            log_message(f"      ✅ Created new category: {category_name} (ID: {category_id})")
            return category_id
        else:
            log_message(f"      ⚠️ Failed to create category, using default (Uncategorized)")
            return 1  # Default to Uncategorized
            
    except Exception as e:
        log_message(f"      ⚠️ Category error: {str(e)}, using default")
        return 1




def add_images_to_content(content, keyword, title, category, products, used_image_urls, config, log_message, generate_ai_content=None, generate_openrouter_image=None, generate_google_image=None, search_duckduckgo_image=None, show_featured_image=True):
    """Add Amazon product images with text overlay to content"""
    try:
        featured_image_id = None
        
        # Use up to 3 product images
        if not products or len(products) == 0:
            log_message(f"   ⚠️ No products available for images")
            content = re.sub(r'\[FEATURED_IMAGE_PLACEH?OLDER\]', '', content, flags=re.IGNORECASE)
            return content, featured_image_id
        
        num_images = min(len(products), 3)
        
        for i in range(num_images):
            product = products[i]
            image_url = product.get('image_url', '')
            
            if image_url:
                # Download the Amazon product image
                try:
                    img_headers = {
                        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                        'Accept': 'image/avif,image/webp,image/apng,image/*,*/*;q=0.8',
                        'Referer': 'https://www.amazon.com/'
                    }
                    
                    img_response = requests.get(image_url, timeout=30, headers=img_headers, allow_redirects=True)
                    
                    if img_response.status_code != 200:
                        log_message(f"      🔄 Amazon image failed (HTTP {img_response.status_code}). Trying Bing/Better Bing...")
                        # Fallback to Bing
                        image_data, source_url = search_bing_image(product['title'], title, used_image_urls, config, log_message)
                        if not image_data:
                            image_data, source_url = search_better_bing_image(product['title'], title, used_image_urls, config, log_message)
                    else:
                        image_data = img_response.content

                    if image_data:
                        # Check if it's actually an image and large enough
                        if len(image_data) > 5000:  # At least 5KB
                            try:
                                img = Image.open(io.BytesIO(image_data))
                                
                                # Check image dimensions
                                width, height = img.size
                                if width >= 200 and height >= 200:  # Minimum dimensions
                                    # Convert to RGB if necessary
                                    if img.mode in ('RGBA', 'LA', 'P'):
                                        img = img.convert('RGB')
                                    
                                    # Save as WebP
                                    webp_buffer = io.BytesIO()
                                    img.save(webp_buffer, format='WebP', quality=85, optimize=True)
                                    webp_content = webp_buffer.getvalue()
                                    
                                    log_message(f"      ✅ Downloaded Amazon image {i+1} ({width}x{height}, {len(webp_content)} bytes)")
                                    
                                    # Resize image to max 700px width without cropping
                                    resized_image = resize_image_to_max_width(webp_content, 700)
                                    
                                    # Upload to WordPress (no text overlay)
                                    product_title = product.get('title', f'Product {i+1}')[:30]
                                    # Use keyword for first image (featured), product title for others
                                    metadata_text = keyword if i == 0 else product_title
                                    image_id = upload_image_to_wordpress(resized_image, keyword, product_title, i, config, log_message, metadata_text=metadata_text)
                                    
                                    if image_id:
                                        # Set the last image (3rd if available, otherwise the last one) as featured image
                                        if i == num_images - 1:
                                            featured_image_id = image_id
                                        
                                        # Get image URL
                                        uploaded_image_url = get_image_url(image_id, config)
                                        
                                        if uploaded_image_url:
                                            # Create image HTML with gradient border and credit
                                            image_credit = ""
                                            # Check if this was a fallback Bing image (has source_url)
                                            is_bing_image = 'source_url' in locals() and source_url
                                            
                                            if is_bing_image:
                                                try:
                                                    from urllib.parse import urlparse
                                                    parsed_url = urlparse(source_url)
                                                    domain = parsed_url.netloc
                                                    if domain.startswith('www.'):
                                                        domain = domain[4:]
                                                    image_credit = f'<p style="font-size: 0.75em; color: #888; margin-top: 8px; text-align: center;">Image source: {domain}</p>'
                                                except:
                                                    pass

                                            if i == 0:
                                                # Featured image at the beginning (first product)
                                                if show_featured_image:
                                                    if is_bing_image:
                                                        # Bing image with plain styling
                                                        image_html = f'''<div style="text-align: center; margin: 15px 0 20px 0;">
    <img src="{uploaded_image_url}" alt="{title}" style="max-width: 100%; height: auto; border-radius: 8px;" loading="lazy" decoding="async" />
    <p style="font-style: italic; color: #666; margin-top: 10px; font-size: 0.9em; font-weight: 500;">{product.get('title', '')}</p>
    {image_credit}
</div>'''
                                                    else:
                                                        # Standard Amazon product image
                                                        image_html = f'''<div style="text-align: center; margin: 20px 0;">
    <img src="{uploaded_image_url}" alt="{title}" style="max-width: 100%; height: auto; border-radius: 10px; display: block; margin: 0 auto;" loading="lazy" decoding="async" />
</div>'''
                                                    content = re.sub(r'\[\s*FEATURED_IMAGE_PLACEH?O?LDER\s*\]', lambda m: image_html, content, count=1, flags=re.IGNORECASE)
                                                else:
                                                    # Remove placeholder if toggle is off
                                                    content = re.sub(r'\[\s*FEATURED_IMAGE_PLACEH?O?LDER\s*\]', '', content, count=1, flags=re.IGNORECASE)
                                            else:
                                                # Content images (2nd and 3rd products)
                                                if is_bing_image:
                                                    image_html = f'''<div style="text-align: center; margin: 30px 0;">
    <img src="{uploaded_image_url}" alt="{title}" style="max-width: 100%; height: auto; border-radius: 8px;" loading="lazy" decoding="async" />
    <p style="font-style: italic; color: #666; margin-top: 12px; font-size: 0.9em; font-weight: 500;">{product.get('title', '')}</p>
    {image_credit}
</div>'''
                                                else:
                                                    # Standard Amazon product image
                                                    image_html = f'''<div style="text-align: center; margin: 35px 0;">
    <img src="{uploaded_image_url}" alt="{title}" style="max-width: 100%; height: auto; border-radius: 10px; display: block; margin: 0 auto;" loading="lazy" decoding="async" />
</div>'''
                                                # Insert into content at specific positions
                                                if i == 1:  # 2nd image - after "Common Buying Mistakes to Avoid" H2
                                                    content = insert_image_after_specific_h2(content, image_html, "Common Buying Mistakes to Avoid")
                                                elif i == 2:  # 3rd image - before "Expert Tips for Getting the Best Deal" H2
                                                    content = insert_image_before_specific_h2(content, image_html, "Expert Tips for Getting the Best Deal")
                                    else:
                                        log_message(f"      ⚠️ Failed to upload Amazon image {i+1}")
                                else:
                                    log_message(f"      ⚠️ Amazon image {i+1} too small: {width}x{height}")
                            except Exception as img_error:
                                log_message(f"      ⚠️ Error processing Amazon image {i+1}: {str(img_error)[:50]}")
                        else:
                            log_message(f"      ⚠️ Amazon image {i+1} too small: {len(image_data)} bytes")
                    else:
                        log_message(f"      ⚠️ Failed to download Amazon image {i+1}: HTTP {img_response.status_code}")
                except Exception as download_error:
                    log_message(f"      ⚠️ Error downloading Amazon image {i+1}: {str(download_error)[:50]}")
            else:
                log_message(f"      ⚠️ No image URL for product {i+1}")
        
        # Remove placeholder if still present
        content = re.sub(r'\[\s*FEATURED_IMAGE_PLACEH?O?LDER\s*\]', '', content, flags=re.IGNORECASE)
        
        return content, featured_image_id
        
    except Exception as e:
        log_message(f"   ⚠️ Image processing error: {str(e)}")
        content = re.sub(r'\[\s*FEATURED_IMAGE_PLACEH?O?LDER\s*\]', '', content, flags=re.IGNORECASE)
        return content, None


def insert_content_image(content, image_html, image_index):
    """Insert image at strategic position with multiple fallbacks"""
    try:
        # 1. Try to find HTML H2 tags
        h2_matches = list(re.finditer(r'<h2[^>]*>.*?</h2>', content, re.IGNORECASE | re.DOTALL))
        
        # 2. Try to find Markdown H2 tags if no HTML H2s found
        if not h2_matches:
            h2_matches = list(re.finditer(r'^##\s+.*$', content, re.MULTILINE))
            
        # If we have H2s, use them
        if h2_matches:
            # If plenty of H2s, skip the first one to avoid crowding the top
            # If few H2s, use whatever we have including the first one
            target_index = image_index + 1 if len(h2_matches) > image_index + 1 else image_index
            
            if target_index < len(h2_matches):
                target_h2_end = h2_matches[target_index].end()
                
                remaining_content = content[target_h2_end:]
                paragraphs = remaining_content.split('</p>')
                
                if len(paragraphs) >= 2:
                    insert_pos = target_h2_end + len(paragraphs[0]) + 4
                    return content[:insert_pos] + f"\n{image_html}\n" + content[insert_pos:]
                else:
                    return content[:target_h2_end] + f"\n{image_html}\n" + content[target_h2_end:]
        
        # 3. Fallback: Insert after every few paragraphs if H2s not found or not enough
        paragraphs = re.split(r'</p>', content, flags=re.IGNORECASE)
        # We need at least some paragraphs to insert into
        if len(paragraphs) > 3:
            # Spread images: after 3rd, 6th, 9th paragraph etc.
            insert_at = min((image_index + 1) * 3, len(paragraphs) - 1)
            new_content = ""
            for i, p in enumerate(paragraphs):
                new_content += p
                if i < len(paragraphs) - 1:
                    new_content += "</p>"
                if i == insert_at:
                    new_content += f"\n{image_html}\n"
            return new_content

        # 4. Last resort: Just append to the end
        return content + f"\n{image_html}\n"
        
    except Exception:
        return content + f"\n{image_html}\n"


def insert_image_after_specific_h2(content, image_html, h2_text):
    """Insert image after a specific H2 section"""
    try:
        # Find the H2 with the specific text
        h2_pattern = f'<h2[^>]*>\\s*{re.escape(h2_text)}\\s*</h2>'
        h2_match = re.search(h2_pattern, content, re.IGNORECASE | re.DOTALL)
        
        if h2_match:
            insert_pos = h2_match.end()
            content = content[:insert_pos] + f"\n{image_html}\n" + content[insert_pos:]
        
        return content
        
    except Exception as e:
        return content


def insert_image_before_specific_h2(content, image_html, h2_text):
    """Insert image before a specific H2 section"""
    try:
        # Find the H2 with the specific text
        h2_pattern = f'<h2[^>]*>\\s*{re.escape(h2_text)}\\s*</h2>'
        h2_match = re.search(h2_pattern, content, re.IGNORECASE | re.DOTALL)
        
        if h2_match:
            insert_pos = h2_match.start()
            content = content[:insert_pos] + f"\n{image_html}\n" + content[insert_pos:]
        
        return content
        
    except Exception as e:
        return content


def resize_image_to_max_width(image_data, max_width=700):
    """Resize image based on orientation: Landscape (max-w 700), Portrait/Square (max-h 400)"""
    try:
        img = Image.open(io.BytesIO(image_data))
        
        # Convert to RGB if necessary
        if img.mode in ('RGBA', 'LA', 'P'):
            img = img.convert('RGB')
        
        # Resize logic: Landscape (max-w 700), Portrait/Square (max-h 400)
        width, height = img.size
        needs_resize = False
        
        if height >= width:  # Portrait or Square
            if height > 400:
                new_height = 400
                new_width = int(width * (400 / height))
                needs_resize = True
        else:  # Landscape
            if width > max_width:
                new_width = max_width
                new_height = int(height * (max_width / width))
                needs_resize = True
        
        if needs_resize:
            img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)
        
        # Convert to WebP
        img_byte_arr = io.BytesIO()
        img.save(img_byte_arr, format='WebP', quality=85, optimize=True)
        return img_byte_arr.getvalue()
        
    except Exception as e:
        # Return original image data if resize fails
        return image_data
        return image_data


def create_placeholder_image(keyword, title):
    """Create a professional placeholder image using PIL"""
    try:
        width, height = 1200, 630
        
        # Create gradient background
        img = Image.new('RGB', (width, height), color='#1e3a8a')
        draw = ImageDraw.Draw(img)
        
        # Try to load font
        try:
            font_title = ImageFont.truetype("arial.ttf", 48)
            font_keyword = ImageFont.truetype("arial.ttf", 32)
        except:
            font_title = font_keyword = ImageFont.load_default()
        
        # Draw title
        title_words = title.split()
        title_lines = []
        current_line = []
        
        for word in title_words:
            test_line = ' '.join(current_line + [word])
            if font_title:
                bbox = draw.textbbox((0, 0), test_line, font=font_title)
                if bbox[2] - bbox[0] < width - 120:
                    current_line.append(word)
                else:
                    if current_line:
                        title_lines.append(' '.join(current_line))
                        current_line = [word]
                    else:
                        title_lines.append(word)
        
        if current_line:
            title_lines.append(' '.join(current_line))
        
        # Calculate positions
        total_text_height = len(title_lines) * 60 + 100
        start_y = (height - total_text_height) // 2
        
        # Draw title lines
        for i, line in enumerate(title_lines):
            bbox = draw.textbbox((0, 0), line, font=font_title)
            text_width = bbox[2] - bbox[0]
            x = (width - text_width) // 2
            y = start_y + i * 60
            
            # Text shadow
            draw.text((x + 2, y + 2), line, fill='#000000', font=font_title)
            draw.text((x, y), line, fill='#ffffff', font=font_title)
        
        # Draw keyword
        keyword_text = f"📝 {keyword.title()}"
        bbox = draw.textbbox((0, 0), keyword_text, font=font_keyword)
        text_width = bbox[2] - bbox[0]
        x = (width - text_width) // 2
        y = start_y + len(title_lines) * 60 + 40
        
        padding = 20
        draw.rectangle([x - padding, y - 10, x + text_width + padding, y + 40], 
                     fill='#3b82f6', outline='#ffffff', width=2)
        draw.text((x, y), keyword_text, fill='#ffffff', font=font_keyword)
        
        # Convert to bytes
        img_byte_arr = io.BytesIO()
        img.save(img_byte_arr, format='WebP', quality=85, optimize=True)
        
        return img_byte_arr.getvalue()
        
    except Exception as e:
        # Return simple solid color image
        simple_img = Image.new('RGB', (1200, 630), color='#1e3a8a')
        img_byte_arr = io.BytesIO()
        simple_img.save(img_byte_arr, format='WebP', quality=85, optimize=True)
        return img_byte_arr.getvalue()


def add_text_overlay_to_image(image_data, title, keyword):
    """Add text overlay to image"""
    try:
        img = Image.open(io.BytesIO(image_data))
        
        # Resize to standard size
        target_width, target_height = 1200, 630
        
        img_ratio = img.width / img.height
        target_ratio = target_width / target_height
        
        if img_ratio > target_ratio:
            new_height = target_height
            new_width = int(new_height * img_ratio)
        else:
            new_width = target_width
            new_height = int(new_width / img_ratio)
        
        img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)
        
        # Crop to center
        left = (new_width - target_width) // 2
        top = (new_height - target_height) // 2
        img = img.crop((left, top, left + target_width, top + target_height))
        
        # Create overlay
        draw = ImageDraw.Draw(img)
        
        try:
            font_title = ImageFont.truetype("arial.ttf", 48)
            font_subtitle = ImageFont.truetype("arial.ttf", 28)
        except:
            font_title = font_subtitle = ImageFont.load_default()
        
        # Wrap text
        title_lines = wrap_text(title, font_title, draw, target_width - 100)
        
        # Calculate overlay position
        total_text_height = len(title_lines) * 60 + 40
        overlay_y = target_height - total_text_height - 40
        
        # Create semi-transparent overlay
        overlay = Image.new('RGBA', (target_width, target_height), (0, 0, 0, 0))
        overlay_draw = ImageDraw.Draw(overlay)
        overlay_draw.rectangle([0, overlay_y, target_width, target_height], fill=(0, 0, 0, 180))
        
        # Blend overlay
        img = img.convert('RGBA')
        img = Image.alpha_composite(img, overlay)
        img = img.convert('RGB')
        
        draw = ImageDraw.Draw(img)
        
        # Draw title
        y_position = overlay_y + 20
        for line in title_lines:
            bbox = draw.textbbox((0, 0), line, font=font_title)
            text_width = bbox[2] - bbox[0]
            x = (target_width - text_width) // 2
            
            draw.text((x + 2, y_position + 2), line, fill=(0, 0, 0, 255), font=font_title)
            draw.text((x, y_position), line, fill=(255, 255, 255, 255), font=font_title)
            y_position += 60
        
        # Add keyword
        keyword_text = f"📝 {keyword.title()}"
        bbox = draw.textbbox((0, 0), keyword_text, font=font_subtitle)
        text_width = bbox[2] - bbox[0]
        x = (target_width - text_width) // 2
        
        padding = 15
        draw.rectangle([x - padding, y_position - 5, x + text_width + padding, y_position + 35], 
                     fill=(59, 130, 246, 200))
        
        draw.text((x + 1, y_position + 1), keyword_text, fill=(0, 0, 0, 255), font=font_subtitle)
        draw.text((x, y_position), keyword_text, fill=(255, 255, 255, 255), font=font_subtitle)
        
        # Convert to bytes
        img_byte_arr = io.BytesIO()
        img.save(img_byte_arr, format='WebP', quality=85, optimize=True)
        
        return img_byte_arr.getvalue()
        
    except Exception as e:
        return image_data


def wrap_text(text, font, draw, max_width):
    """Wrap text to fit within max_width"""
    words = text.split()
    lines = []
    current_line = []
    
    for word in words:
        test_line = ' '.join(current_line + [word])
        bbox = draw.textbbox((0, 0), test_line, font=font)
        if bbox[2] - bbox[0] <= max_width:
            current_line.append(word)
        else:
            if current_line:
                lines.append(' '.join(current_line))
                current_line = [word]
            else:
                lines.append(word)
    
    if current_line:
        lines.append(' '.join(current_line))
    
    return lines


def search_bing_image(keyword, title, used_urls, config, log_message):
    """Search and download image from Bing using bing-image-urls library"""
    try:
        log_message(f"      🔍 Searching Bing for image: '{keyword}'")

        # Use bing-image-urls library to get image URLs
        image_urls = bing_image_urls(keyword, limit=20)

        if not image_urls:
            log_message(f"      ❌ No images found for '{keyword}'")
            return None, None

        log_message(f"      📊 Found {len(image_urls)} image URLs")

        # Try to download images
        for idx, url in enumerate(image_urls):
            if url in used_urls:
                continue

            try:
                img_headers = {
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                    'Accept': 'image/avif,image/webp,image/apng,image/*,*/*;q=0.8',
                    'Referer': 'https://www.bing.com/'
                }

                img_response = requests.get(url, timeout=30, headers=img_headers, allow_redirects=True)

                if img_response.status_code == 200:
                    content_img = img_response.content

                    # Check if it's actually an image and large enough
                    if len(content_img) > 10000:  # At least 10KB
                        try:
                            img = Image.open(io.BytesIO(content_img))

                            # Check image dimensions - MUST be landscape/wide (width > height)
                            width, height = img.size
                            is_landscape = width > height
                            if width >= 300 and height >= 200 and is_landscape:  # Minimum dimensions + landscape check
                                # Convert to RGB if necessary
                                if img.mode in ('RGBA', 'LA', 'P'):
                                    img = img.convert('RGB')

                                # Save as WebP
                                webp_buffer = io.BytesIO()
                                img.save(webp_buffer, format='WebP', quality=85, optimize=True)
                                webp_content = webp_buffer.getvalue()

                                log_message(f"      ✅ Found landscape image ({width}x{height}, {len(webp_content)} bytes)")
                                used_urls.add(url)

                                return webp_content, url
                            else:
                                if not is_landscape:
                                    log_message(f"      ⚠️ Skipping non-landscape image: {width}x{height}")
                                else:
                                    log_message(f"      ⚠️ Image too small: {width}x{height}")
                        except Exception as img_error:
                            continue
            except Exception as download_error:
                continue

        log_message(f"      ❌ No valid images found after checking {len(image_urls)} URLs")
        return None, None

    except Exception as e:
        log_message(f"      ❌ Bing search error: {str(e)[:100]}")
        return None, None


def search_better_bing_image(keyword, title, used_urls, config, log_message):
    """Search and download image from Bing using Better Bing Images library"""
    try:
        log_message(f"      🔍 Searching Better Bing for image using keyword: '{keyword}'")

        # Initialize Bing downloader with fake output dir (we won't use it to save but to get logic)
        output_dir = os.path.join(os.path.dirname(__file__), 'temp_better_bing')
        bing_dl = Bing(query=keyword, limit=10, output_dir=output_dir, adult="off", timeout=10, filter="photo", verbose=False)
        
        # Bing API page size is fixed at 35
        page_size = 35
        import urllib.parse
        import urllib.request
        filters = bing_dl.get_filter("photo") + bing_dl.get_filter("wide")
        request_url = (
            'https://www.bing.com/images/async?q='
            + urllib.parse.quote_plus(keyword)
            + '&first=0'
            + '&count=' + str(page_size)
            + '&adlt=off'
            + '&qft=' + filters
            + '&setmkt=en-US&setlang=en-US'
        )
        
        request = urllib.request.Request(request_url, None, headers=bing_dl.headers)
        with urllib.request.urlopen(request) as response:
            content = response.read()
            # Handle potential compression if headers were somehow preserved or forced
            if content.startswith(b'\x1f\x8b'): # Gzip magic number
                import gzip
                content = gzip.decompress(content)
            html = content.decode('utf8', errors='ignore')
        
        if not html:
            log_message("      ❌ No images found via Better Bing")
            return None, None
            
        # Robust extraction that handles &quot;, \", and "
        links = re.findall(r'murl&quot;:&quot;(.*?)&quot;', html)
        if not links:
            links = re.findall(r'"murl":"(.*?)"', html)
        
        log_message(f"      📊 Better Bing found {len(links)} image URLs")

        if not links:
            return None, None

        # Try to download images - prioritize first few results for better relevance
        for idx, url in enumerate(links[:15]):  # Try first 15 URLs
            if url in used_urls:
                continue

            try:
                img_headers = {
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                    'Accept': 'image/avif,image/webp,image/apng,image/*,*/*;q=0.8',
                    'Referer': 'https://www.bing.com/'
                }

                img_response = requests.get(url, timeout=30, headers=img_headers, allow_redirects=True)

                if img_response.status_code == 200:
                    content_img = img_response.content

                    # Check if it's actually an image and large enough
                    if len(content_img) > 10000:  # At least 10KB
                        try:
                            img = Image.open(io.BytesIO(content_img))

                            # Check image dimensions - MUST be landscape/wide (width > height)
                            width, height = img.size
                            is_landscape = width > height
                            
                            if width >= 300 and height >= 200 and is_landscape:  # Minimum dimensions + landscape check
                                # Convert to RGB if necessary for processing
                                if img.mode != 'RGB':
                                    img = img.convert('RGB')
                                
                                # Add vibrant gradient border with rounded corners
                                try:
                                    from image_utils import add_gradient_border
                                    img = add_gradient_border(img, border_width=12, corner_radius=25)
                                    log_message("      ✨ Added colorful gradient border with rounded corners")
                                except Exception as be:
                                    log_message(f"      ⚠️ Could not add border: {str(be)}")

                                # Save as WebP
                                webp_buffer = io.BytesIO()
                                img.save(webp_buffer, format='WebP', quality=85, optimize=True)
                                webp_content = webp_buffer.getvalue()

                                log_message(f"      ✅ Found landscape image ({width}x{height}, {len(webp_content)} bytes)")
                                used_urls.add(url)

                                return webp_content, url
                            else:
                                if not is_landscape:
                                    log_message(f"      ⚠️ Skipping non-landscape image: {width}x{height}")
                                else:
                                    log_message(f"      ⚠️ Image too small: {width}x{height}")
                                # Continue to next URL
                                continue
                        except Exception:
                            continue

            except Exception:
                continue

        log_message(f"      ❌ No valid images found after testing {len(links)} Better Bing URLs")
        return None, None

    except Exception as e:
        log_message(f"      ❌ Better Bing search error: {str(e)[:100]}")
        return None, None


def upload_image_to_wordpress(image_data, keyword, title, index, config, log_message, metadata_text=None):
    """Upload image to WordPress"""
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
        wp_password = wp_config.get('app_password', '').replace(' ', '')
        
        if not wp_url or not wp_user or not wp_password:
            return None
        
        wp_api_base = f"{wp_url}/wp-json/wp/v2"
        
        # Add EXIF metadata
        exif_text = metadata_text if metadata_text else keyword
        image_data = add_exif_metadata(image_data, exif_text)
        
        safe_filename = re.sub(r'[^a-zA-Z0-9\s-]', '', keyword.lower())
        safe_filename = re.sub(r'\s+', '-', safe_filename)
        filename = f"{safe_filename}-{index}.webp"
        
        credentials = f"{wp_user}:{wp_password}"
        token = base64.b64encode(credentials.encode('utf-8')).decode('utf-8')
        auth_header = f"Basic {token}"
        
        headers = {'Authorization': auth_header}
        files = {'file': (filename, image_data, 'image/webp')}
        
        data = {
            'alt_text': f"{title}",
            'caption': f"Image for {keyword}",
            'description': f"Visual content for {keyword}"
        }
        
        response = requests.post(f"{wp_api_base}/media", headers=headers, files=files, data=data, timeout=30)
        
        if response.status_code == 201:
            media_data = response.json()
            log_message(f"      ✅ Image uploaded (ID: {media_data['id']})")
            return media_data['id']
        else:
            log_message(f"      ⚠️ Image upload failed: {response.status_code}")
            return None
            
    except Exception as e:
        log_message(f"      ⚠️ Image upload error: {str(e)}")
        return None


def get_image_url(image_id, config):
    """Get image URL from WordPress"""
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
        wp_password = wp_config.get('app_password', '').replace(' ', '')
        
        wp_api_base = f"{wp_url}/wp-json/wp/v2"
        
        credentials = f"{wp_user}:{wp_password}"
        token = base64.b64encode(credentials.encode('utf-8')).decode('utf-8')
        auth_header = f"Basic {token}"
        
        headers = {'Authorization': auth_header}
        
        response = requests.get(f"{wp_api_base}/media/{image_id}", headers=headers, timeout=10)
        
        if response.status_code == 200:
            media_data = response.json()
            return media_data.get('source_url', '')
        else:
            return None
            
    except Exception as e:
        return None
