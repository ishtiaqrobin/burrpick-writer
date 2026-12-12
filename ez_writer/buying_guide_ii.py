"""
Buying Guide II Article Generator Module
Generates comprehensive buying guide articles WITHOUT Amazon affiliate products.
"""

import os
import re
import time
import random
import requests
import sys
import urllib.parse
import urllib.request
import io
import base64
from datetime import datetime, timedelta
from PIL import Image, ImageDraw, ImageFont
from bing_image_urls import bing_image_urls
from image_utils import add_exif_metadata, process_ai_image, add_text_overlay_to_image

# Add better_bing_images to path
sys.path.append(os.path.join(os.path.dirname(__file__), 'better_bing_images'))
from bing import Bing

def add_anchors_to_headings(content):
    """Add anchor IDs to headings for table of contents"""
    try:
        def replace_heading(match):
            tag = match.group(1)
            heading_text = match.group(2)
            anchor_id = re.sub(r'[^a-z0-9]+', '-', heading_text.lower()).strip('-')
            return f'<{tag} id="{anchor_id}">{heading_text}</{tag}>'
        
        content = re.sub(r'<(h[23])(?:\s[^>]*)?>(.*?)</h[23]>', replace_heading, content, flags=re.DOTALL | re.IGNORECASE)
        return content
        
    except Exception as e:
        return content


def generate_table_of_contents(content):
    """Generate table of contents from H2 headings"""
    try:
        h2_matches = re.findall(r'<h2[^>]*id="([^"]+)"[^>]*>(.*?)</h2>', content, re.DOTALL | re.IGNORECASE)
        
        if len(h2_matches) < 2:
            return ""
        
        toc_items = []
        for anchor_id, heading_content in h2_matches:
            # Clean HTML tags within heading for TOC text
            heading_text = re.sub(r'<[^>]+>', '', heading_content).strip()
            toc_items.append(f'<li><a href="#{anchor_id}" style="color: #3b82f6; text-decoration: none; hover: text-decoration: underline;">{heading_text}</a></li>')
        
        toc_html = f'''
<div style="background: #f0f9ff; padding: 25px; border-radius: 12px; margin: 25px 0; border-left: 4px solid #3b82f6; box-shadow: 0 2px 8px rgba(59,130,246,0.1);">
    <h2 style="color: #1e40af; margin-top: 0; margin-bottom: 15px; font-size: 1.5em; display: flex; align-items: center;">
        📑 Table of Contents
    </h2>
    <ul style="list-style: none; padding-left: 0; margin: 0;">
        {''.join(toc_items)}
    </ul>
</div>
'''
        return toc_html
        
    except Exception as e:
        return ""


def assemble_final_content(content, toc, quick_qa, faqs, youtube_video, quick_qa_enabled, embed_video_enabled, quick_summary, key_takeaways, show_featured_image=True):
    """Assemble all content parts into final HTML"""
    try:
        # Extract image from content start
        image_part = ""
        content_without_image = content
        
        if content.startswith('<div style="text-align: center'):
            div_end = content.find('</div>') + 6
            image_part = content[:div_end]
            content_without_image = content[div_end:].strip()
        
        # Find intro and main content
        if '<h2' in content_without_image:
            intro_part = content_without_image[:content_without_image.find('<h2')].strip()
            main_content = content_without_image[content_without_image.find('<h2'):].strip()
        else:
            intro_part = content_without_image
            main_content = ""
        
        # Build final content: Featured Image -> Quick Summary -> Intro -> Key Takeaways -> TOC -> Main Content -> FAQs
        parts = []
        
        # 1. Featured Image
        if show_featured_image and image_part:
            parts.append(image_part)
        
        # 2. Quick Summary
        if quick_summary:
            parts.append(quick_summary)
        
        # 3. Intro
        if intro_part:
            parts.append(intro_part)
        
        # 4. Key Takeaways
        if key_takeaways:
            parts.append(key_takeaways)
        
        # 5. Table of Contents
        if toc:
            parts.append(toc)
        
        # 6. Main Content
        if main_content:
            parts.append(main_content)
        
        # 7. FAQs
        if faqs:
            parts.append("<h2>Frequently Asked Questions</h2>")
            parts.append(faqs)
        
        return "\n\n".join(parts)
        
    except Exception as e:
        return content


def extract_keyword_tags(keyword_phrase):
    """Extract short, meaningful tags from a keyword phrase"""
    try:
        if not keyword_phrase or not keyword_phrase.strip():
            return []
        
        # Convert to lowercase and clean
        phrase = keyword_phrase.lower().strip()
        
        # Remove question words and common prefixes
        question_words = ['how', 'what', 'when', 'where', 'why', 'which', 'who', 'can', 'i', 'do', 'does', 'is', 'are', 'will', 'should', 'would', 'could', 'to', 'the', 'a', 'an']
        words = [word for word in phrase.split() if word not in question_words and len(word) > 2]
        
        if not words:
            return [keyword_phrase.strip()[:20]]  # Fallback to truncated original
        
        tags = []
        
        # Create 2-3 word combinations
        if len(words) >= 2:
            # Last two words (usually the main subject)
            tags.append(' '.join(words[-2:]))
        
        if len(words) >= 3:
            # Last three words
            tags.append(' '.join(words[-3:]))
        
        # Single important words (nouns typically at the end)
        for word in reversed(words):
            if len(word) > 3 and word not in tags:
                tags.append(word)
                if len(tags) >= 3:
                    break
        
        # Clean and capitalize tags
        cleaned_tags = []
        for tag in tags:
            # Remove extra spaces and capitalize
            clean_tag = ' '.join(tag.split())
            if len(clean_tag) >= 3 and len(clean_tag) <= 25:  # Reasonable tag length
                cleaned_tags.append(clean_tag.title())
        
        return cleaned_tags[:3]  # Return up to 3 tags
        
    except Exception as e:
        return [keyword_phrase.strip()[:20]]


def get_or_create_category(category_name, config, log_message):
    """Get existing category ID or create new category"""
    try:
        import base64
        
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
        
        headers = {
            'Authorization': auth_header,
            'Content-Type': 'application/json'
        }
        
        # Check if category exists
        response = requests.get(f"{wp_api_base}/categories", headers=headers, params={'search': category_name}, timeout=10)
        
        if response.status_code == 200:
            categories = response.json()
            for cat in categories:
                if cat['name'].lower() == category_name.lower():
                    log_message(f"      📁 Using existing category: {category_name} (ID: {cat['id']})")
                    return cat['id']
        
        # Create new category
        data = {
            'name': category_name,
            'slug': re.sub(r'[^a-z0-9]+', '-', category_name.lower()).strip('-')
        }
        
        response = requests.post(f"{wp_api_base}/categories", headers=headers, json=data, timeout=10)
        
        if response.status_code == 201:
            category_data = response.json()
            log_message(f"      ✨ Created new category: {category_name} (ID: {category_data['id']})")
            return category_data['id']
        else:
            log_message(f"      ⚠️ Failed to create category '{category_name}': {response.status_code}")
            try:
                error_data = response.json()
                log_message(f"      📋 Error: {error_data.get('message', 'Unknown error')}")
            except:
                log_message(f"      📋 Response: {response.text[:100]}")
            return None
            
    except Exception as e:
        log_message(f"      ⚠️ Category lookup error for '{category_name}': {str(e)}")
        return None


def post_to_wordpress(article_data, keyword, categories, config, post_status, scheduled_time, log_message, generate_ai_content, delay_min=1.5, delay_max=3.0):
    """Post article to WordPress"""
    try:
        import base64
        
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
            log_message("   ⚠️ WordPress credentials not configured")
            return None
        
        wp_api_base = f"{wp_url}/wp-json/wp/v2"
        
        credentials = f"{wp_user}:{wp_password}"
        token = base64.b64encode(credentials.encode('utf-8')).decode('utf-8')
        auth_header = f"Basic {token}"
        
        # Get or create categories
        category_ids = []
        for category_name in categories:
            category_id = get_or_create_category(category_name, config, log_message)
            if category_id:
                category_ids.append(category_id)
        
        log_message(f"      📂 Categories to assign: {[cat for cat in categories]} -> IDs: {category_ids}")
        
        # Prepare post data
        post_data = {
            'title': article_data['title'],
            'content': article_data['content'],
            'excerpt': article_data['meta_description'],
            'slug': re.sub(r'[^a-z0-9]+', '-', keyword.lower()).strip('-'),
            'status': 'draft' # Default
        }
        
        # Only include categories if we have valid category IDs
        if category_ids:
            post_data['categories'] = category_ids
        
        if article_data.get('featured_image_id'):
            post_data['featured_media'] = article_data['featured_image_id']
        
        # Set status and date
        if post_status in ('schedule', 'future'):
            if scheduled_time:
                # Ensure scheduled time is in the future
                if scheduled_time <= datetime.now():
                    scheduled_time = datetime.now() + timedelta(minutes=5)
                post_data['status'] = 'future'
                post_data['date'] = scheduled_time.strftime('%Y-%m-%dT%H:%M:%S')
            else:
                post_data['status'] = 'publish'  # Publish immediately when scheduling fails
        else:
            post_data['status'] = 'publish' if post_status == 'publish' else 'draft'
        
        # Create post
        headers = {
            'Authorization': auth_header,
            'Content-Type': 'application/json'
        }
        
        # Add delay before WordPress API calls
        delay_time = random.uniform(delay_min, delay_max)
        log_message(f"   ⏳ WordPress API delay: {delay_time:.1f}s")
        time.sleep(delay_time)
        response = requests.post(f"{wp_api_base}/posts", headers=headers, json=post_data, timeout=60)
        
        if response.status_code == 201:
            post_response = response.json()
            return post_response.get('id'), post_response.get('link', '')
        else:
            log_message(f"   ❌ Post creation failed: {response.status_code}")
            try:
                error_data = response.json()
                log_message(f"   📋 Error: {error_data.get('message', 'Unknown error')}")
                log_message(f"   📋 Code: {error_data.get('code', 'Unknown code')}")
            except:
                log_message(f"   📋 Response: {response.text[:150]}")
            return None
            
    except Exception as e:
        log_message(f"   ❌ Post creation error: {str(e)}")
        return None

def generate_articles(keywords, post_status, schedule_date, schedule_time, posts_per_day, word_count, year,
                     socketio, generation_state, load_config, save_history, load_history, log_message, generate_ai_content, generate_openrouter_image=None, generate_google_image=None, search_duckduckgo_image=None, include_year_in_title=False, keyword_as_post_slug=False, delay_min=1.5, delay_max=3.0, default_category=None, show_featured_image=True, images_per_post=3):
    try:
        generation_state['is_generating'] = True
        generation_state['logs'] = []
        generation_state['progress'] = 0
        generation_state['current_article'] = 0
        generation_state['total_articles'] = len(keywords)
        
        app_config = load_config()
        
        log_message("="*60)
        log_message("🔄 Starting Buying Guide II (Clean) Article Generation")
        log_message(f"📊 Total guides to generate: {len(keywords)}")
        log_message(f"📝 Target word count: {word_count} words")
        log_message(f"🖼️ Images per post: {images_per_post}")
        log_message(f"📮 Post status: {post_status}")
        log_message("🚫 Mode: Clean Buying Guide (NO AFFILIATE PRODUCTS)")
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
            combined = f"{schedule_date} {schedule_time}".strip()
            for fmt in ["%Y-%m-%d %H:%M", "%Y-%m-%d %I:%M %p", "%Y-%m-%d %I:%M%p", "%m/%d/%Y %H:%M", "%m/%d/%Y %I:%M %p", "%m/%d/%Y %I:%M%p", "%d/%m/%Y %H:%M", "%d/%m/%Y %I:%M %p", "%d/%m/%Y %I:%M%p"]:
                start_dt = try_parse(combined, fmt)
                if start_dt: break

            if not start_dt:
                log_message(f"   ❌ Invalid schedule format or empty date/time: '{schedule_date}' '{schedule_time}'")
                # Fallback: schedule for ~5 minutes from now
                start_dt = datetime.now() + timedelta(minutes=5)
                log_message(f"   ℹ️ Scheduling fallback used: {start_dt.strftime('%Y-%m-%d %H:%M')} (parsing failed)")

            total_posts = len(keywords)
            days_needed = (total_posts + posts_per_day - 1) // posts_per_day
            start_hour = start_dt.hour + start_dt.minute / 60.0
            hours_available_per_day = 24.0 - start_hour
            hours_between_posts_per_day = hours_available_per_day / posts_per_day if posts_per_day > 1 else 0
            
            log_message(f"📅 Scheduling {total_posts} guides: {posts_per_day} per day over {days_needed} days")
            log_message(f"   ⏰ Daily schedule: {posts_per_day} posts with {hours_between_posts_per_day:.1f}h intervals")
            
            post_index = 0
            for day in range(days_needed):
                day_start = start_dt + timedelta(days=day)
                for post_in_day in range(posts_per_day):
                    if post_index >= total_posts: break
                    post_time = day_start + timedelta(hours=post_in_day * hours_between_posts_per_day)
                    scheduled_times.append(post_time)
                    post_index += 1
        
        used_image_urls = set()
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
                'progress': calc_pct,
                'status': status_text
            })

        for idx, keyword_data in enumerate(keywords, 1):
            if not generation_state.get('is_generating', False):
                log_message("⏹ Generation stopped by user")
                break
            
            generation_state['current_article'] = idx
            
            if isinstance(keyword_data, dict):
                keyword = keyword_data.get('keyword', '').strip()
                user_categories = [x.strip() for x in keyword_data.get('category', '').split(',') if x.strip()]
            else:
                parts = [x.strip() for x in str(keyword_data).split(',')]
                keyword = parts[0] if parts else ''
                user_categories = parts[1:] if len(parts) > 1 else []
            
            default_categories = [default_category if default_category else app_config.get('default_category_buying_guide_ii', 'Buying Guide')]
            categories = list(dict.fromkeys(default_categories + user_categories))
            
            emit_step_progress(0.05, f"Guide {idx}/{len(keywords)}: Initializing {keyword}...")
            log_message(f"\n{'='*60}")
            log_message(f"📝 Guide {idx}/{len(keywords)}: {keyword}")
            log_message(f"{'='*60}")
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Generation stopped by user")
                break
            
            emit_step_progress(0.40, f"Guide {idx}/{len(keywords)}: Generating buying guide with AI...")
            log_message(f"   🤖 Generating clean buying guide with AI...")
            article_data = generate_buying_guide_article(
                keyword, categories[0], app_config, word_count, year, 
                images_per_post, used_image_urls, log_message, generate_ai_content,
                generate_openrouter_image, generate_google_image, search_duckduckgo_image, show_featured_image
            )
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Generation stopped by user")
                break

            if not article_data:
                log_message(f"   ❌ Failed to generate article")
                continue
            
            guide_title = article_data['title']
            
            # Post to WordPress
            if not generation_state.get('is_generating', False):
                log_message("⏹ Generation stopped by user")
                break

            emit_step_progress(0.85, f"Guide {idx}/{len(keywords)}: Publishing to WordPress...")
            scheduled_time = scheduled_times[idx-1] if scheduled_times else None
            log_message(f"   📤 Posting to WordPress...")
            
            wp_result = post_to_wordpress(
                article_data, keyword, categories, app_config, post_status, 
                scheduled_time, log_message, generate_ai_content, delay_min, delay_max
            )
            
            if wp_result:
                post_id, post_url = wp_result
                
                # Enhanced success message with status and URL
                status_label = "Published"
                if post_status in ('schedule', 'future'):
                    status_label = "Scheduled"
                elif post_status == 'draft':
                    status_label = "Draft"
                    
                log_message(f"   ✅ Successfully posted! [{status_label}] URL: {post_url}")
                
                history = load_history()
                history.insert(0, {
                    'id': post_id,
                    'title': guide_title,
                    'keyword': keyword,
                    'type': 'Buying Guide II',
                    'category': ', '.join(categories),
                    'status': 'schedule' if post_status in ('schedule', 'future') else post_status,
                    'url': post_url,
                    'date': scheduled_time.strftime('%Y-%m-%d %H:%M') if scheduled_time else datetime.now().strftime('%Y-%m-%d %H:%M'),
                    'word_count': len(re.sub(r'<[^>]+>', '', article_data['content']).split()),
                    'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                })
                save_history(history)
            
            emit_step_progress(1.0, f"Guide {idx}/{len(keywords)}: Completed")

            if idx < len(keywords):
                delay = random.uniform(3, 6)
                log_message(f"   ⏳ Waiting {delay:.1f}s...")
                time.sleep(delay)
        
        if generation_state.get('is_generating', False):
            generation_state['progress'] = 100
            socketio.emit('progress', {'progress': 100, 'percent': 100, 'current': len(keywords), 'total': len(keywords), 'status': 'Completed'})
            log_message("\n✅ Buying Guide II generation completed!")
        
    except Exception as e:
        log_message(f"❌ Error in generator loop: {str(e)}")
    finally:
        was_stopped = not generation_state.get('is_generating', True)
        generation_state['is_generating'] = False
        socketio.emit('generation_complete', {'success': not was_stopped, 'stopped': was_stopped})
        socketio.emit('complete')

def generate_buying_guide_article(title_keyword, category, config, word_count, year, 
                                images_per_post, used_image_urls, log_message, generate_ai_content, 
                                generate_openrouter_image=None, generate_google_image=None, 
                                search_duckduckgo_image=None, show_featured_image=True):
    """Generate complete buying guide article with images and content"""
    try:
        # Wrap generate_ai_content to ensure the module prompt key is used for all generation steps
        def scoped_generate_ai_content(prompt, cfg, topic=title_keyword):
            return generate_ai_content(prompt, cfg, topic=topic, module_prompt_key='prompt_buying_guide_ii')

        # Generate title
        title = generate_post_title(title_keyword, config, log_message, scoped_generate_ai_content)
        log_message(f"   📰 Title: {title}")
        
        # Optimize image keyword
        image_search_keyword = generate_image_keyword(title_keyword, title, config, log_message, scoped_generate_ai_content)
        
        # Generate content
        log_message("   📝 Generating buying guide content...")
        all_content = generate_all_content_single_call(title_keyword, title, category, word_count, config, log_message, scoped_generate_ai_content)
        
        if not all_content:
            return None
            
        meta_description = all_content['meta_description']
        quick_summary = all_content['quick_summary']
        key_takeaways = all_content['key_takeaways']
        content = all_content['main_content']
        faqs = all_content['faqs']
        
        # Search YouTube (Removed from final assembly but can stay here or be removed)
        youtube_video = ""
        # Search YouTube is requested to be removed from final output, so we could skip searching too
        # but the prompt specifically says "remove from assemble_final_content"
        # Since I'm not using it, I'll keep it for now but it won't be in the final HTML.
            
        # Add images
        log_message(f"   🖼️ Generating {images_per_post} images...")
        content_with_images, featured_image_id = add_images_to_content(
            content, image_search_keyword, title, category, images_per_post, 
            used_image_urls, config, log_message, scoped_generate_ai_content, 
            generate_openrouter_image, generate_google_image, search_duckduckgo_image, show_featured_image
        )
        
        # Add anchors and TOC
        content_with_images = add_anchors_to_headings(content_with_images)
        toc = generate_table_of_contents(content_with_images)
        
        # Assemble
        final_content = assemble_final_content(
            content_with_images,
            toc,
            "",  # quick_qa (Removed)
            faqs,
            "",  # youtube_video (Removed)
            False,  # quick_qa_enabled
            False, # embed_video_enabled
            quick_summary,
            key_takeaways,
            show_featured_image
        )

        return {
            'title': title,
            'content': final_content,
            'meta_description': meta_description,
            'featured_image_id': featured_image_id,
            'categories': [category]
        }
        
    except Exception as e:
        log_message(f"   ❌ Error generating guide: {str(e)}")
        return None

def generate_post_title(keyword, config, log_message, generate_ai_content):
    """Generate SEO-optimized title"""
    try:
        if config.get('title_as_post_title', False):
            minor_words = {'a', 'an', 'the', 'and', 'but', 'or', 'for', 'nor', 'on', 'at', 'to', 'from', 'by', 'in', 'of', 'with', 'as', 'into', 'onto', 'per', 'via'}
            words = keyword.strip().split()
            title_words = []
            for i, word in enumerate(words):
                if i == 0 or i == len(words) - 1:
                    title_words.append(word.capitalize())
                elif word.lower() in minor_words:
                    title_words.append(word.lower())
                else:
                    title_words.append(word.capitalize())
            return ' '.join(title_words)
        
        year = config.get('year', '2025')
        include_year = config.get('include_year_in_title', False)
        
        prompt = f"""Generate an SEO-optimized buying guide title for: "{keyword}"
Requirements:
- 50-60 characters
{f"- Include year {year} in the title" if include_year else ""}
- Include terms like "Buying Guide", "How to Choose", or "Best"
- Engaging and professional
- Do NOT use any markdown formatting like **bold** or italics in the title.
- Return only the title."""
        
        content, _ = generate_ai_content(prompt, config)
        if content:
            # Strip common markdown bolting and quotes
            title = content.strip().strip('"\'').replace('**', '').replace('__', '')
            return title
        return f"{keyword} Buying Guide"
    except Exception:
        return f"{keyword} Buying Guide"

def generate_image_keyword(keyword, title, config, log_message, generate_ai_content):
    """Generate optimal image search keyword"""
    try:
        log_message(f"   🤖 Generating optimized image keyword for: {keyword}")
        prompt = f"""Given the article title: "{title}" and keyword: "{keyword}", generate a 2-4 word search query for a professional stock photo that would serve as a great featured image. 
        
Requirements:
- Focus on the main product mentioned (e.g., if it's about vacuum cleaners, search for 'professional vacuum cleaner').
- If a specific type/style is mentioned (e.g., 'mountain bike'), ensure that is the focus.
- Avoid abstract terms; prefer concrete product photography.
- Return ONLY the search query."""
        
        res = generate_ai_content(prompt, config, topic=keyword)
        optimized = res[0] if isinstance(res, tuple) else res
            
        if optimized and len(optimized.strip()) > 2:
            log_message(f"   ✨ Optimized keyword: {optimized.strip()}")
            return optimized.strip().strip('"\'')
        return keyword
    except Exception:
        return keyword

def generate_all_content_single_call(keyword, title, category, word_count, config, log_message, generate_ai_content):
    """Generate all content in one call"""
    try:
        year = config.get('year', '2025')
        include_year = config.get('include_year_in_title', False)
        
        prompt = f"""Generate a comprehensive CLEAN buying guide about "{keyword}" with title "{title}".
WORD COUNT: {word_count} words.
NO specific product mentions or affiliate links. Focus on education.

=== META DESCRIPTION ===
150-160 chars SEO description.

=== QUICK SUMMARY ===
Concise, bolded summary (2-3 sentences). Use <strong>.

=== KEY TAKEAWAYS ===
<h2>Key Takeaways</h2>
<ul>
<li><strong>Point 1:</strong> explanation</li>
...
</ul>

=== MAIN CONTENT ===
Write the full guide with:
- Intro (2-3 paragraphs). NO title in content.
- 5-6 H2 main sections (Criteria, Factors, How to Choose, Technology, Tiers etc).
- Use H3 subheadings.
- General comparison table of specs or tiers.
- Buying checklist.
- Conclusion.
- Use HTML (h2, h3, p, ul, li, strong, em, table, tr, td, th). 
- PROHIBITED: Do NOT use markdown symbols like * or # or ** for bold. Use HTML tags instead.
- Start with [FEATURED_IMAGE_PLACEHOLDER]

=== FAQS ===
6 educational FAQs in <h3>Question?</h3><p>Answer...</p> format.

Return all sections with === markers."""

        content, _ = generate_ai_content(prompt, config, topic=keyword)
        if not content: return None
        
        def clean_markdown(text):
            if not text: return ""
            # Replace bold markdown
            text = re.sub(r'\*\*([^\*]+)\*\*', r'<strong>\1</strong>', text)
            # Replace italic markdown
            text = re.sub(r'\*([^\*]+)\*', r'<em>\1</em>', text)
            # Replace list items if any slipped through
            text = re.sub(r'^\s*[\-\*]\s+(.+)$', r'<li>\1</li>', text, flags=re.MULTILINE)
            # Remove any remaining # headings just in case
            text = re.sub(r'^#+\s+(.+)$', r'<h2>\1</h2>', text, flags=re.MULTILINE)
            return text

        result = {}
        # Meta
        m = re.search(r'===\s*META DESCRIPTION\s*===\s*(.+?)(?===|$)', content, re.DOTALL | re.IGNORECASE)
        result['meta_description'] = m.group(1).strip().strip('"\'') if m else f"Expert guide on how to choose {keyword}."
        
        # Summary
        s = re.search(r'===\s*QUICK SUMMARY\s*===\s*(.+?)(?===|$)', content, re.DOTALL | re.IGNORECASE)
        result['quick_summary'] = clean_markdown(s.group(1).strip()) if s else ""
        
        # Takeaways
        t = re.search(r'===\s*KEY TAKEAWAYS\s*===\s*(.+?)(?===|$)', content, re.DOTALL | re.IGNORECASE)
        result['key_takeaways'] = clean_markdown(t.group(1).strip()) if t else ""
        
        # Main
        mc = re.search(r'===\s*MAIN CONTENT\s*===\s*(.+?)(?===|$)', content, re.DOTALL | re.IGNORECASE)
        if mc:
            main = clean_markdown(mc.group(1).strip())
            if '[FEATURED_IMAGE_PLACEHOLDER]' not in main:
                main = "[FEATURED_IMAGE_PLACEHOLDER]\n\n" + main
            result['main_content'] = main
        else:
            result['main_content'] = "[FEATURED_IMAGE_PLACEHOLDER]\n\n<p>Educational guide about " + keyword + ".</p>"
            
        # FAQs
        f = re.search(r'===\s*FAQS\s*===\s*(.+?)$', content, re.DOTALL | re.IGNORECASE)
        if f:
            result['faqs'] = clean_markdown(f.group(1).strip())
        else:
            result['faqs'] = ""
            
        return result
    except Exception:
        return None

def search_bing_image(keyword, title, used_urls, config, log_message):
    try:
        log_message(f"      🔍 Searching Bing for: '{keyword}'")
        image_urls = bing_image_urls(keyword, limit=20)
        if not image_urls: return None, None

        for url in image_urls[:15]:
            if url in used_urls: continue
            try:
                headers = {'User-Agent': 'Mozilla/5.0'}
                resp = requests.get(url, timeout=30, headers=headers, allow_redirects=True)
                if resp.status_code == 200 and len(resp.content) > 10000:
                    img = Image.open(io.BytesIO(resp.content))
                    width, height = img.size
                    if width >= 300 and height >= 200 and width > height:
                        if img.mode in ('RGBA', 'LA', 'P'): img = img.convert('RGB')
                        buf = io.BytesIO()
                        img.save(buf, format='WebP', quality=85)
                        used_urls.add(url)
                        return buf.getvalue(), url
            except: continue
        return None, None
    except: return None, None

def search_better_bing_image(keyword, title, used_urls, config, log_message):
    try:
        log_message(f"      🔍 Searching Better Bing for: '{keyword}'")
        output_dir = os.path.join(os.path.dirname(__file__), 'temp_better_bing')
        bing_dl = Bing(query=keyword, limit=10, output_dir=output_dir, adult="off", timeout=10, filter="photo", verbose=False)
        
        filters = bing_dl.get_filter('photo') + bing_dl.get_filter('wide')
        request_url = f"https://www.bing.com/images/async?q={urllib.parse.quote_plus(keyword)}&first=0&count=35&adlt=off&qft={filters}&setmkt=en-US&setlang=en-US"
        request = urllib.request.Request(request_url, None, headers=bing_dl.headers)
        with urllib.request.urlopen(request) as resp:
            content = resp.read()
            if content.startswith(b'\x1f\x8b'):
                import gzip
                content = gzip.decompress(content)
            html = content.decode('utf8', errors='ignore')
        
        # Robust extraction that handles &quot;, \", and "
        links = re.findall(r'murl&quot;:&quot;(.*?)&quot;', html)
        if not links:
            links = re.findall(r'"murl":"(.*?)"', html)
            
        if not links: return None, None

        for url in links[:15]:
            if url in used_urls: continue
            try:
                headers = {'User-Agent': 'Mozilla/5.0'}
                resp = requests.get(url, timeout=30, headers=headers)
                if resp.status_code == 200 and len(resp.content) > 10000:
                    img = Image.open(io.BytesIO(resp.content))
                    width, height = img.size
                    if width >= 300 and height >= 200 and width > height:
                        if img.mode in ('RGBA', 'LA', 'P'): img = img.convert('RGB')
                        buf = io.BytesIO()
                        img.save(buf, format='WebP', quality=85)
                        used_urls.add(url)
                        return buf.getvalue(), url
            except: continue
        return None, None
    except: return None, None

def create_placeholder_image(keyword, title):
    try:
        img = Image.new('RGB', (1200, 630), color='#1e3a8a')
        buf = io.BytesIO()
        img.save(buf, format='WebP', quality=85)
        return buf.getvalue()
    except:
        return None

def search_bing_images_batch(keyword, title, count, used_urls, config, log_message):
    """Search Bing once and return multiple valid images from a single search"""
    try:
        log_message(f"      🔍 Batch Bing search for {count} images: '{keyword}'")
        image_urls = bing_image_urls(keyword, limit=30)
        if not image_urls:
            return []
        
        log_message(f"      📊 Found {len(image_urls)} URLs, downloading up to {count}...")
        results = []
        img_headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'image/avif,image/webp,image/apng,image/*,*/*;q=0.8',
            'Referer': 'https://www.bing.com/'
        }
        
        for url in image_urls:
            if len(results) >= count:
                break
            if url in used_urls:
                continue
            try:
                img_response = requests.get(url, timeout=30, headers=img_headers, allow_redirects=True)
                if img_response.status_code == 200 and len(img_response.content) > 10000:
                    img = Image.open(io.BytesIO(img_response.content))
                    width, height = img.size
                    if width > height and width >= 300 and height >= 200:
                        if img.mode in ('RGBA', 'LA', 'P'):
                            img = img.convert('RGB')
                        webp_buffer = io.BytesIO()
                        img.save(webp_buffer, format='WebP', quality=85, optimize=True)
                        results.append((webp_buffer.getvalue(), url))
                        used_urls.add(url)
                        log_message(f"      ✅ Batch image {len(results)}/{count} ({width}x{height})")
            except Exception:
                continue
        
        log_message(f"      📦 Batch complete: {len(results)} images")
        return results
    except Exception as e:
        log_message(f"      ❌ Batch Bing error: {str(e)[:100]}")
        return []


def search_better_bing_images_batch(keyword, title, count, used_urls, config, log_message):
    """Search Better Bing once and return multiple valid images from a single search"""
    try:
        log_message(f"      🔍 Batch Better Bing search for {count} images: '{keyword}'")
        output_dir = os.path.join(os.path.dirname(__file__), 'temp_better_bing')
        bing_dl = Bing(query=keyword, limit=10, output_dir=output_dir, adult="off", timeout=10, filter="photo", verbose=False)
        
        page_size = 35
        filters = bing_dl.get_filter("photo") + bing_dl.get_filter("wide")
        request_url = (
            'https://www.bing.com/images/async?q='
            + urllib.parse.quote_plus(keyword)
            + '&first=0&count=' + str(page_size) + '&adlt=off&qft=' + filters
            + '&setmkt=en-US&setlang=en-US'
        )
        
        request = urllib.request.Request(request_url, None, headers=bing_dl.headers)
        with urllib.request.urlopen(request) as response:
            content = response.read()
            if content.startswith(b'\x1f\x8b'):
                import gzip
                content = gzip.decompress(content)
            html = content.decode('utf8', errors='ignore')
        
        if not html:
            return []
        
        links = re.findall(r'murl&quot;:&quot;(.*?)&quot;', html)
        if not links:
            links = re.findall(r'"murl":"(.*?)"', html)
        
        if not links:
            return []
        
        log_message(f"      📊 Found {len(links)} URLs, downloading up to {count}...")
        results = []
        img_headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'image/avif,image/webp,image/apng,image/*,*/*;q=0.8',
            'Referer': 'https://www.bing.com/'
        }
        
        for url in links:
            if len(results) >= count:
                break
            if url in used_urls:
                continue
            try:
                img_response = requests.get(url, timeout=30, headers=img_headers, allow_redirects=True)
                if img_response.status_code == 200 and len(img_response.content) > 10000:
                    img = Image.open(io.BytesIO(img_response.content))
                    width, height = img.size
                    if width > height and width >= 300 and height >= 200:
                        if img.mode in ('RGBA', 'LA', 'P'):
                            img = img.convert('RGB')
                        webp_buffer = io.BytesIO()
                        img.save(webp_buffer, format='WebP', quality=85, optimize=True)
                        results.append((webp_buffer.getvalue(), url))
                        used_urls.add(url)
                        log_message(f"      ✅ Batch image {len(results)}/{count} ({width}x{height})")
            except Exception:
                continue
        
        log_message(f"      📦 Batch complete: {len(results)} images")
        return results
    except Exception as e:
        log_message(f"      ❌ Batch Better Bing error: {str(e)[:100]}")
        return []


def add_images_to_content(content, keyword, title, category, images_per_post, used_image_urls, config, log_message, generate_ai_content=None, gen_or=None, gen_go=None, ddg=None, show_featured_image=True):
    try:
        search_term = keyword if keyword and keyword.strip() else title
        featured_image_id = None
        num_images = min(images_per_post, 4)
        image_source = config.get('image_generation_source', 'bing')
        
        # Single search for Bing/BetterBing - collect multiple images at once
        batch_images = []
        if image_source in ('bing', 'better_bing'):
            log_message(f"   🔍 Performing single {image_source} search for {num_images} images...")
            if image_source == 'better_bing':
                batch_images = search_better_bing_images_batch(search_term, title, num_images, used_image_urls, config, log_message)
            else:
                batch_images = search_bing_images_batch(search_term, title, num_images, used_image_urls, config, log_message)
            if not batch_images:
                if image_source == 'better_bing':
                    batch_images = search_bing_images_batch(search_term, title, num_images, used_image_urls, config, log_message)
                else:
                    batch_images = search_better_bing_images_batch(search_term, title, num_images, used_image_urls, config, log_message)
        
        for i in range(num_images):
            image_data = None
            source_url = None
            
            if image_source in ('bing', 'better_bing'):
                # Use batch results from single search
                if batch_images and i < len(batch_images):
                    image_data, source_url = batch_images[i]
                elif i == 0:
                    log_message(f"      🔄 No batch images available. Trying single search fallback...")
                    image_data, source_url = search_bing_image(search_term, title, used_image_urls, config, log_message)
            elif image_source == 'openrouter' and gen_or:
                image_data, source_url = gen_or(f"Professional photo of {search_term}", config, log_message)
            elif image_source == 'google' and gen_go:
                image_data, source_url = gen_go(f"Professional photo of {search_term}", config, log_message)
            elif image_source == 'duckduckgo' and ddg:
                image_data, source_url = ddg(search_term, title, used_image_urls, config, log_message)
            else:
                image_data, source_url = search_bing_image(search_term, title, used_image_urls, config, log_message)
            
            if not image_data and image_source not in ('better_bing', 'bing'):
                image_data, source_url = search_better_bing_image(search_term, title, used_image_urls, config, log_message)
            
            if image_data:
                processed = image_data
                if image_source in ['google', 'openrouter']:
                    processed = process_ai_image(image_data, search_term)
                else:
                    if config.get('enable_image_overlay', False):
                        processed = add_text_overlay_to_image(image_data, title, category)
                    processed = add_exif_metadata(processed, search_term)
                
                img_id = upload_image_to_wordpress(processed, search_term, title, i, config, log_message)
                if img_id:
                    if i == 0: featured_image_id = img_id
                    url = get_image_url(img_id, config)
                    if url:
                        # Create image HTML with gradient border and credit
                        image_credit = ""
                        is_ai_image = image_source in ['google', 'openrouter']

                        if source_url and not is_ai_image:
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
                            # Featured image
                            if is_ai_image:
                                image_html = f'''<div style="text-align: center; margin: 15px 0 20px 0;">
    <img src="{url}" alt="{title}" style="max-width: 100%; height: auto; border-radius: 8px;" loading="lazy" decoding="async" />
</div>'''
                            else:
                                image_html = f'''<div style="text-align: center; margin: 15px 0 20px 0;">
    <img src="{url}" alt="{title}" style="max-width: 100%; height: auto; border-radius: 8px;" loading="lazy" decoding="async" />
    <p style="font-style: italic; color: #666; margin-top: 10px; font-size: 0.9em; font-weight: 500;">Featured image for {search_term}</p>
    {image_credit}
</div>'''
                        else:
                            # Content image
                            if is_ai_image:
                                image_html = f'''
<div style="text-align: center; margin: 30px 0;">
    <img src="{url}" alt="{title}" style="max-width: 100%; height: auto; border-radius: 8px;" loading="lazy" decoding="async" />
</div>'''
                            else:
                                image_html = f'''
<div style="text-align: center; margin: 30px 0;">
    <img src="{url}" alt="{title}" style="max-width: 100%; height: auto; border-radius: 8px;" loading="lazy" decoding="async" />
    <p style="font-style: italic; color: #666; margin-top: 12px; font-size: 0.9em; font-weight: 500;">Visual guide about {search_term}</p>
    {image_credit}
</div>'''

                        # Insert image into content
                        if i == 0:
                            if show_featured_image:
                                content = image_html + "\n\n" + content
                        else:
                            content = insert_content_image(content, image_html, i - 1)
            elif i == 0 and show_featured_image:
                placeholder = create_placeholder_image(search_term, title)
                if placeholder:
                    img_id = upload_image_to_wordpress(placeholder, search_term, title, 0, config, log_message)
                    if img_id:
                        featured_image_id = img_id
                        url = get_image_url(img_id, config)
                        if url: 
                            image_html = f'''<div style="text-align: center; margin: 15px 0 20px 0;">
    <img src="{url}" alt="{title}" style="max-width: 100%; height: auto; border-radius: 8px;" loading="lazy" decoding="async" />
</div>'''
                            content = image_html + "\n\n" + content
                        
        content = re.sub(r'\[\s*FEATURED_IMAGE_PLACEH?O?LDER\s*\]', '', content, flags=re.IGNORECASE)
        return content, featured_image_id
    except Exception as e:
        log_message(f"   ⚠️ Image error: {e}")
        return re.sub(r'\[\s*FEATURED_IMAGE_PLACEH?O?LDER\s*\]', '', content, flags=re.IGNORECASE), None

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

def upload_image_to_wordpress(image_data, keyword, title, index, config, log_message):
    try:
        wp_sites = config.get('wp_sites', [])
        wp = wp_sites[config.get('selected_wp_site', 0)] if wp_sites else {}
        wp_url = wp.get('url', '').rstrip('/')
        if not wp_url: return None
        
        auth = base64.b64encode(f"{wp.get('user', '')}:{wp.get('app_password', '').replace(' ', '')}".encode()).decode()
        headers = {'Authorization': f"Basic {auth}"}
        filename = f"{re.sub(r'[^a-z0-9]', '-', keyword.lower())}-{index}.webp"
        files = {'file': (filename, image_data, 'image/webp')}
        data = {'alt_text': title, 'caption': f"Guide for {keyword}"}
        
        resp = requests.post(f"{wp_url}/wp-json/wp/v2/media", headers=headers, files=files, data=data, timeout=30)
        if resp.status_code == 201:
            log_message(f"      ✅ Image uploaded: {resp.json()['id']}")
            return resp.json()['id']
        return None
    except: return None

def get_image_url(image_id, config):
    try:
        wp_sites = config.get('wp_sites', [])
        wp = wp_sites[config.get('selected_wp_site', 0)] if wp_sites else {}
        resp = requests.get(f"{wp.get('url', '').rstrip('/')}/wp-json/wp/v2/media/{image_id}", timeout=10)
        return resp.json().get('source_url') if resp.status_code == 200 else None
    except: return None

def search_youtube_video(keyword, title, config, log_message):
    key = config.get('youtube_api_key', '')
    if not key: return ""
    try:
        from googleapiclient.discovery import build
        youtube = build('youtube', 'v3', developerKey=key)
        res = youtube.search().list(q=f"{title} {keyword}", part='snippet', type='video', maxResults=1).execute()
        if res.get('items'):
            vid = res['items'][0]
            return f'<div style="text-align: center; margin: 30px 0;"><h3>Video Guide: {vid["snippet"]["title"]}</h3><iframe width="560" height="315" src="https://www.youtube.com/embed/{vid["id"]["videoId"]}" frameborder="0" allowfullscreen></iframe></div>'
        return ""
    except: return ""

def add_anchors_to_headings(content):
    try:
        def rep(m):
            tag, txt = m.group(1), m.group(2)
            aid = re.sub(r'[^a-z0-9]+', '-', txt.lower()).strip('-')
            return f'<{tag} id="{aid}">{txt}</{tag}>'
        return re.sub(r'<(h[23])(?:\s[^>]*)?>(.*?)</h[23]>', rep, content, flags=re.S | re.I)
    except: return content

def generate_table_of_contents(content):
    try:
        matches = re.findall(r'<h2[^>]*id="([^"]+)"[^>]*>(.*?)</h2>', content, re.S | re.I)
        if len(matches) < 2: return ""
        items = "".join([f'<li><a href="#{m[0]}">{re.sub(r"<[^>]+>", "", m[1]).strip()}</a></li>' for m in matches])
        return f'<div style="background: #f0f9ff; padding: 20px; border-radius: 8px; margin: 20px 0;"><h3>📑 Contents</h3><ul>{items}</ul></div>'
    except: return ""


