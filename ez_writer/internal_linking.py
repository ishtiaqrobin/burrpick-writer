"""
Internal Linking Module for Ez Writer
Handles sitemap parsing and relevance-based link selection.
"""

import requests
from bs4 import BeautifulSoup
import re
import logging
import time
from urllib.parse import urlparse

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Cache for sitemap data
# format: { sitemap_url: { 'timestamp': ..., 'links': [...] } }
SITEMAP_CACHE = {}
CACHE_DURATION = 3600  # 1 hour

def fetch_sitemap_urls(sitemap_url):
    """
    Fetch all URLs from a sitemap or sitemap index with caching.
    Returns a list of dicts: [{'url': '...', 'title': '...'}]
    """
    if not sitemap_url:
        return []

    # Check cache first
    now = time.time()
    if sitemap_url in SITEMAP_CACHE:
        cache_entry = SITEMAP_CACHE[sitemap_url]
        if now - cache_entry['timestamp'] < CACHE_DURATION:
            # logger.info(f"Using cached sitemap for {sitemap_url}")
            return cache_entry['links']

    try:
        logger.info(f"Fetching fresh sitemap from {sitemap_url}")
        headers = {
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36',
            'Accept': 'application/xml,text/xml,application/xhtml+xml,text/html;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Upgrade-Insecure-Requests': '1',
            'Referer': f'https://{urlparse(sitemap_url).netloc}/',
            'Cache-Control': 'max-age=0'
        }
        response = requests.get(sitemap_url, headers=headers, timeout=30)
        response.raise_for_status()
        
        # requests handles decompression (gzip, br) automatically if libraries are installed
        soup = BeautifulSoup(response.text, 'xml')
        
        # Check if it's a sitemap index
        sitemaps = soup.find_all(re.compile(r'^sitemap$', re.IGNORECASE))
        if sitemaps:
            all_urls = []
            for sm in sitemaps:
                loc = sm.find(re.compile(r'^loc$', re.IGNORECASE))
                if loc:
                    all_urls.extend(fetch_sitemap_urls(loc.text))
            
            # Cache the aggregated results for the index URL too
            SITEMAP_CACHE[sitemap_url] = {
                'timestamp': now,
                'links': all_urls
            }
            return all_urls
        
        # It's a regular sitemap
        urls = soup.find_all(re.compile(r'^url$', re.IGNORECASE))
        # Exclude non-article static/legal/category pages from internal linking candidates
        excluded_prefixes = (
            '/about', '/contact', '/how-we-test', '/affiliate-disclosure',
            '/privacy-policy', '/terms', '/search', '/category/', '/admin'
        )
        results = []
        for u in urls:
            loc = u.find(re.compile(r'^loc$', re.IGNORECASE))
            if loc:
                url = loc.text.strip()
                path = urlparse(url).path.rstrip('/')
                if not path or any(path == p.rstrip('/') or path.startswith(p) for p in excluded_prefixes):
                    continue
                # Extract a pseudo-title from the slug
                title = extract_title_from_url(url)
                if title:
                    results.append({'url': url, 'title': title})
        
        # Cache the results
        SITEMAP_CACHE[sitemap_url] = {
            'timestamp': now,
            'links': results
        }
        return results

    except Exception as e:
        logger.error(f"Error fetching sitemap {sitemap_url}: {e}")
        return []

def extract_title_from_url(url):
    """Extract a readable title from a URL slug."""
    try:
        path = urlparse(url).path
        if not path or path == '/':
            return ""
        
        # Remove trailing slash
        if path.endswith('/'):
            path = path[:-1]
        
        # Get last segment
        slug = path.split('/')[-1]
        
        # Replace hyphens/underscores with spaces and capitalize
        title = slug.replace('-', ' ').replace('_', ' ').strip().title()
        return title
    except:
        return ""

def filter_relevant_links(topic, all_links, max_links=50):
    """
    Filter sitemap links by keyword relevance to the current topic.
    Very basic keyword matching for now.
    """
    if not topic or not all_links:
        return []
        
    topic_keywords = set(re.findall(r'\w+', topic.lower()))
    
    scored_links = []
    for link in all_links:
        score = 0
        title_words = set(re.findall(r'\w+', link['title'].lower()))
        
        # Match count
        matches = topic_keywords.intersection(title_words)
        score = len(matches)
        
        if score > 0:
            scored_links.append((score, link))
            
    # Sort by score descending
    scored_links.sort(key=lambda x: x[0], reverse=True)
    
    # Return top max_links
    return [link for score, link in scored_links[:max_links]]

def get_internal_linking_prompt(target_topic, sitemap_url):
    """
    Get a prompt snippet for the AI to handle internal linking.
    """
    if not sitemap_url:
        return ""
        
    all_links = fetch_sitemap_urls(sitemap_url)
    relevant_links = filter_relevant_links(target_topic, all_links)
    
    if not relevant_links:
        return ""
        
    link_list_str = ""
    for link in relevant_links:
        link_list_str += f"- URL: {link['url']} | Topic: {link['title']}\n"
        
    prompt = f"\n\n--- INTERNAL LINKING INSTRUCTIONS ---\n"
    prompt += f"Below is a list of existing articles on our website that are relevant to this topic. "
    prompt += f"CRITICAL: You MUST naturally integrate exactly 3 to 5 of these links (3 is ideal) as internal links. "
    prompt += f"IMPORTANT: DO NOT exceed 5 internal links under any circumstances. "
    prompt += f"FORMAT: Use standard HTML anchor tags (e.g., <a href=\"URL\">Anchor Text</a>). "
    prompt += f"Only link if the sentence is 100% relevant to the link's topic. Use descriptive and natural anchor text.\n\n"
    prompt += f"Relevant Articles:\n{link_list_str}\n"
    prompt += f"--- END INTERNAL LINKING INSTRUCTIONS ---\n"
    
    return prompt
