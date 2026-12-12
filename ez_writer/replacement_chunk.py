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



