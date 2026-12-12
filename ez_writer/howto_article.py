"""
How To Article Module - How To Article Generator
===============================================

This module handles all how to article generation functions.
Based on the info-post-script module with Bing images and YouTube integration.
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
import base64
from bs4 import BeautifulSoup
import readability
from datetime import datetime, timedelta
from requests.auth import HTTPBasicAuth
from PIL import Image, ImageDraw, ImageFont
from typing import List, Dict, Optional, Tuple
from bing_image_urls import bing_image_urls
from image_utils import add_exif_metadata, process_ai_image, add_text_overlay_to_image


def generate_articles(keywords, post_status, schedule_date, schedule_time, posts_per_day, word_count,
                     quick_tips_enabled, key_takeaways_enabled, embed_video_enabled, images_per_post,
                     socketio, generation_state, load_config, save_history, load_history, log_message, generate_ai_content, generate_openrouter_image=None, generate_google_image=None, search_duckduckgo_image=None, delay_min=1.5, delay_max=3.0, default_category=None, show_featured_image=True):
    """Generate how to articles in background"""
    try:
        generation_state['is_generating'] = True
        generation_state['progress'] = 0
        generation_state['current_article'] = 0
        generation_state['total_articles'] = len(keywords)
        generation_state['logs'] = []
        
        # Load config
        app_config = load_config()
        
        log_message(f"🚀 Starting generation of {len(keywords)} how to articles")
        log_message(f"📝 Target word count: {word_count} words")
        log_message(f"🖼️ Images per post: {images_per_post}")
        log_message(f"❓ Quick Tips: {'Enabled' if quick_tips_enabled else 'Disabled'}")
        log_message(f"🎯 Key Takeaways: {'Enabled' if key_takeaways_enabled else 'Disabled'}")
        log_message(f"🎥 YouTube Embed: {'Enabled' if embed_video_enabled else 'Disabled'}")
        
        # Calculate schedule intervals (more robust parsing + debug logs)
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
        
        # Track used image URLs to avoid duplicates
        used_image_urls = set()
        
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
            
            # Parse: Title, Keyword, Category1, Category2, Category3...
            parts = [x.strip() for x in keyword_entry.split(',')]
            
            if len(parts) >= 3:
                title_keyword = parts[0]
                image_search_keyword = parts[1] if parts[1].strip() else ""  # Empty if not provided
                user_categories = parts[2:]  # All remaining parts are categories
            elif len(parts) == 2:
                title_keyword = parts[0]
                image_search_keyword = parts[1] if parts[1].strip() else ""  # Empty if not provided
                user_categories = []
            else:
                title_keyword = parts[0]
                image_search_keyword = ""  # No keyword provided
                user_categories = []
            
            # Add default category and combine with user categories
            default_category_value = default_category if default_category else app_config.get('default_category_howto_article', 'How To')
            categories = [default_category_value]
            categories.extend(user_categories)
            # Remove duplicates while preserving order
            categories = list(dict.fromkeys(categories))
            
            generation_state['current_article'] = idx + 1
            emit_step_progress(0.05, f"Article {idx + 1}/{len(keywords)}: Initializing...")
            
            log_message(f"\n📝 Article {idx + 1}/{len(keywords)}")
            log_message(f"   Title Keyword: {title_keyword}")
            log_message(f"   Image Search: {image_search_keyword}")
            log_message(f"   Categories: {', '.join(categories)}")
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Process stopped by user")
                break
            
            # Generate article
            emit_step_progress(0.35, f"Article {idx + 1}/{len(keywords)}: Generating article with AI...")
            log_message("   ⏳ Generating article with AI...")
            article_data = generate_howto_article(
                title_keyword, image_search_keyword, categories, app_config, word_count,
                quick_tips_enabled, key_takeaways_enabled, embed_video_enabled, images_per_post,
                used_image_urls, log_message, generate_ai_content, generate_openrouter_image, show_featured_image, generate_google_image, search_duckduckgo_image
            )
            
            if not generation_state.get('is_generating', False):
                log_message("⏹ Process stopped by user")
                break

            if not article_data:
                log_message("   ❌ Article generation failed")
                continue
            
            # Post to WordPress
            if app_config.get('wp_sites') and len(app_config.get('wp_sites', [])) > 0:
                if not generation_state.get('is_generating', False):
                    log_message("⏹ Process stopped by user")
                    break
                emit_step_progress(0.85, f"Article {idx + 1}/{len(keywords)}: Publishing to WordPress...")
                scheduled_time = schedule_intervals[idx] if schedule_intervals else None
                # Debug: log what we're about to send to post_to_wordpress
                log_message(f"   🔍 Posting article #{idx+1}: post_status='{post_status}', scheduled_time='{scheduled_time}'")
                post_url = post_to_wordpress(article_data, title_keyword, categories, app_config, post_status, scheduled_time, log_message, generate_ai_content, delay_min, delay_max)
                if post_url:
                    log_message(f"   ✅ Posted: {post_url}")
                    
                    # Save to history
                    history = load_history()
                    history.insert(0, {
                        'keyword': title_keyword,
                        'category': ', '.join(categories),
                        'url': post_url,
                        'date': scheduled_time.strftime("%Y-%m-%d %H:%M:%S") if scheduled_time else datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        'type': 'How To Article',
                        'status': 'publish' if post_status == 'publish' else ('schedule' if post_status in ('schedule', 'future') else 'draft')
                    })
                    save_history(history)
            
            emit_step_progress(1.0, f"Article {idx + 1}/{len(keywords)}: Completed")
            
            # Small delay between articles
            if idx < len(keywords) - 1:
                time.sleep(random.uniform(2, 4))
        
        if generation_state.get('is_generating', False):
            generation_state['progress'] = 100
            socketio.emit('progress', {
                'current': len(keywords),
                'total': len(keywords),
                'percent': 100,
                'status': 'Completed'
            })
            log_message(f"\n✅ Generation complete! Processed {generation_state['current_article']}/{len(keywords)} articles")
        
    except Exception as e:
        log_message(f"❌ Generation error: {str(e)}")
    finally:
        was_stopped = not generation_state.get('is_generating', True)
        generation_state['is_generating'] = False
        socketio.emit('generation_complete', {'success': not was_stopped, 'stopped': was_stopped})


def generate_howto_article(title_keyword, image_search_keyword, categories, config, word_count, quick_tips_enabled, key_takeaways_enabled, 
                         embed_video_enabled, images_per_post, used_image_urls, log_message, generate_ai_content, generate_openrouter_image=None, show_featured_image=True, generate_google_image=None, search_duckduckgo_image=None):
    """Generate complete how to article with images and content"""
    try:
        # Wrap generate_ai_content to ensure the module prompt key is used for all generation steps
        def scoped_generate_ai_content(prompt, cfg, topic=None, module_prompt_key=None):
            return generate_ai_content(prompt, cfg, topic=topic, 
                                     module_prompt_key=module_prompt_key or 'prompt_howto_article')

        # Generate title first (separate call)
        title = generate_post_title(title_keyword, config, log_message, scoped_generate_ai_content)
        log_message(f"   📰 Title: {title}")
        
        # Optimize image search keyword using AI if not provided by user
        if not image_search_keyword or not image_search_keyword.strip():
            image_search_keyword = generate_image_keyword(title_keyword, title, config, log_message, scoped_generate_ai_content)
        
        # Generate all content in a single API call
        log_message("   📝 Generating all content in one API call...")
        all_content = generate_all_content_single_call(title_keyword, title, categories[0] if categories else 'How To', 
                                                       word_count, quick_tips_enabled, key_takeaways_enabled, config, log_message, scoped_generate_ai_content)
        
        if all_content:
            meta_description = all_content['meta_description']
            quick_summary = all_content['quick_summary']
            key_takeaways = all_content['key_takeaways']
            content = all_content['main_content']
            quick_qa = all_content['quick_qa'] if quick_tips_enabled else ""
            faqs = all_content['faqs']
        else:
            # Fallback to individual calls if single call fails
            log_message("   ⚠️ Single API call failed, falling back to individual calls...")
            meta_description = generate_meta_description(title_keyword, title, config, log_message, scoped_generate_ai_content)
            quick_summary = generate_quick_summary(title_keyword, title, config, log_message, scoped_generate_ai_content)
            key_takeaways = generate_key_takeaways(title_keyword, title, config, log_message, scoped_generate_ai_content)
            content = generate_post_content(title_keyword, title, categories[0], word_count, config, log_message, scoped_generate_ai_content)
            quick_qa = ""
            if quick_tips_enabled:
                quick_qa = generate_quick_qa(title_keyword, title, config, log_message, scoped_generate_ai_content)
            faqs = generate_faqs(title_keyword, title, config, log_message, scoped_generate_ai_content)
        
        # Search YouTube video if enabled
        youtube_video = ""
        if embed_video_enabled:
            log_message("   🎥 Searching for YouTube video...")
            youtube_video = search_youtube_video(title_keyword, title, config, log_message)
        
        # Generate and add images using Bing (use image_search_keyword for searching)
        log_message(f"   🖼️ Generating {images_per_post} images...")
        content_with_images, featured_image_id = add_images_to_content(
            content, image_search_keyword, title, categories[0], images_per_post, 
            used_image_urls, config, log_message, scoped_generate_ai_content, generate_openrouter_image, generate_google_image, search_duckduckgo_image, show_featured_image
        )
        
        # Add anchors to headings
        content_with_images = add_anchors_to_headings(content_with_images)
        
        # Generate table of contents
        toc = generate_table_of_contents(content_with_images)
        
        # Assemble final content
        final_content = assemble_final_content(
            content_with_images, toc, quick_qa, youtube_video,
            quick_tips_enabled, embed_video_enabled, quick_summary, 
            key_takeaways, key_takeaways_enabled, title, show_featured_image
        )

        return {
            'title': title,
            'content': final_content,
            'meta_description': meta_description,
            'featured_image_id': featured_image_id,
            'category': categories[0]  # Keep backward compatibility for some functions
        }
        
    except Exception as e:
        log_message(f"   ❌ Error generating article: {str(e)}")
        return None


def generate_post_title(keyword, config, log_message, generate_ai_content):
    """Generate SEO-optimized title"""
    try:
        # Check if "Title as Post Title" option is enabled
        title_as_post_title = config.get('title_as_post_title', False)
        
        if title_as_post_title:
            # Convert to proper title case
            # Words that should remain lowercase (unless first/last word)
            minor_words = {'a', 'an', 'the', 'and', 'but', 'or', 'for', 'nor', 'on', 'at', 'to', 'from', 'by', 'in', 'of', 'with', 'as', 'into', 'onto', 'per', 'via'}
            
            words = keyword.strip().split()
            title_words = []
            
            for i, word in enumerate(words):
                # First word and last word always capitalized
                if i == 0 or i == len(words) - 1:
                    title_words.append(word.capitalize())
                # Minor words stay lowercase
                elif word.lower() in minor_words:
                    title_words.append(word.lower())
                # All other words capitalized
                else:
                    title_words.append(word.capitalize())
            
            title = ' '.join(title_words)
            log_message(f"   ✓ Using input title as post title (title case applied)")
            return title
        
        # Check if keyword has '-' or ':' to preserve them
        has_dash = '-' in keyword
        has_colon = ':' in keyword
        
        # Get year settings
        year = config.get('year', '2025')
        include_year = config.get('include_year_in_title', False)
        
        prompt = f"""Generate an SEO-optimized blog post title for the keyword: "{keyword}"

Requirements:
- 50-60 characters
{f"- Include year {year} in the title" if include_year else ""}
- Include the keyword naturally
- Engaging and click-worthy
- No quotes or special formatting
{"- You can use '-' (dash) if needed" if has_dash else "- Do NOT use '-' (dash)"}
{"- You can use ':' (colon) if needed" if has_colon else "- Do NOT use ':' (colon)"}

Return only the title, nothing else."""
        
        # Readability snippet is injected by app.generate_ai_content centrally to avoid duplicates

        content, api_used = generate_ai_content(prompt, config)
        if content:
            title = content.strip().strip('"\'')
            
            # Clean title: remove unwanted special chars except allowed ones
            allowed_chars = set()
            if has_dash:
                allowed_chars.add('-')
            if has_colon:
                allowed_chars.add(':')
            
            # Remove all special chars except alphanumeric, spaces, and allowed ones
            cleaned_title = ''
            for char in title:
                if char.isalnum() or char.isspace():
                    cleaned_title += char
                elif char in allowed_chars:
                    cleaned_title += char
            
            # Clean up extra spaces
            title = ' '.join(cleaned_title.split())
            
            if len(title) > 90:
                title = title[:90] # Removed dots per user request
            return title
        else:
            return keyword.title()
            
    except Exception as e:
        log_message(f"   ⚠️ Title generation error: {str(e)}")
        return keyword.title()


def generate_meta_description(keyword, title, config, log_message, generate_ai_content):
    """Generate SEO meta description"""
    try:
        prompt = f"""Generate an SEO-optimized meta description for:
Title: {title}
Keyword: {keyword}

Requirements:
- Exactly 150-160 characters
- Include keyword naturally
- Engaging and descriptive
- No quotes

Return only the description."""
        
        # Readability snippet is injected by app.generate_ai_content centrally to avoid duplicates
        content, api_used = generate_ai_content(prompt, config)
        if content:
            desc = content.strip().strip('"\'')
            if len(desc) > 160:
                desc = desc[:157] + "..."
            return desc
        else:
            return f"Comprehensive guide about {keyword}. Learn everything you need to know."
            
    except Exception as e:
        return f"Comprehensive guide about {keyword}. Learn everything you need to know."


def generate_all_content_single_call(keyword, title, category, word_count, quick_tips_enabled, key_takeaways_enabled, config, log_message, generate_ai_content):
    """Generate all article content in a single API call"""
    try:
        year = config.get('year', '2025')
        include_year = config.get('include_year_in_title', False)
        
        prompt = f"""Generate a complete how-to guide about "{keyword}" with the title "{title}".

Category: {category}
Target word count: {word_count} words
{"Year context: " + year if include_year else ""}

Please provide the following sections:

=== META DESCRIPTION ===
Write an SEO-optimized meta description (150-160 characters) for this how-to guide.

=== QUICK SUMMARY ===
Write a concise summary paragraph (2-3 sentences, under 150 words). Use <strong> tags for emphasis.

=== KEY TAKEAWAYS ===
Create 5-7 key takeaways:
<h2>Key Takeaways</h2>
<ul>
<li><strong>Point 1:</strong> explanation</li>
...
</ul>

=== MAIN CONTENT ===
Write a comprehensive how-to guide ({word_count} words) with:
- Clear introduction explaining what readers will learn. DO NOT include the post title in the content.
- Step-by-step instructions with H2 headings
- Use H3 for sub-steps
- Practical tips and examples
- Troubleshooting section if relevant
- Strong conclusion
- HTML formatting (h2, h3, p, ul, li, strong, em)
- NO markdown
- Start with [FEATURED_IMAGE_PLACEHOLDER]

Writing Guidelines:
- Conversational, friendly tone
- Short sentences, simple language
- High readability (Flesch-Kincaid 95+)
- Include keyword naturally (1.5% density)

{f'''=== QUICK TIPS ===
Generate 5 quick tips/questions in this format:
<h3>Tip/Question?</h3>
<p>Answer...</p>
''' if quick_tips_enabled else ''}

=== FAQS ===
Generate 6 FAQs:
<h3>Question?</h3>
<p>Answer (2-3 sentences)...</p>

Return all sections with the === markers."""

        content, api_used = generate_ai_content(prompt, config, topic=keyword)
        
        if content:
            result = {}
            
            # Extract meta description
            meta_match = re.search(r'===\s*META DESCRIPTION\s*===\s*(.+?)(?===|$)', content, re.DOTALL | re.IGNORECASE)
            if meta_match:
                desc = meta_match.group(1).strip().strip('"\'')
                if len(desc) > 160:
                    desc = desc[:157] + "..."
                result['meta_description'] = desc
            else:
                result['meta_description'] = f"Learn how to {keyword}. Step-by-step guide with practical tips."
            
            # Extract quick summary
            summary_match = re.search(r'===\s*QUICK SUMMARY\s*===\s*(.+?)(?===|$)', content, re.DOTALL | re.IGNORECASE)
            if summary_match:
                summary = summary_match.group(1).strip()
                summary = re.sub(r'\*\*([^\*]+)\*\*', r'<strong>\1</strong>', summary)
                result['quick_summary'] = summary
            else:
                result['quick_summary'] = f"<p>This guide shows you <strong>how to {keyword}</strong> with practical steps.</p>"
            
            # Extract key takeaways
            takeaways_match = re.search(r'===\s*KEY TAKEAWAYS\s*===\s*(.+?)(?===|$)', content, re.DOTALL | re.IGNORECASE)
            if takeaways_match:
                takeaways = takeaways_match.group(1).strip()
                takeaways = re.sub(r'\*\*([^\*]+)\*\*', r'<strong>\1</strong>', takeaways)
                result['key_takeaways'] = takeaways
            else:
                result['key_takeaways'] = f"<h2>Key Takeaways</h2><ul><li><strong>Step-by-step:</strong> Easy to follow instructions</li></ul>"
            
            # Extract main content
            main_match = re.search(r'===\s*MAIN CONTENT\s*===\s*(.+?)(?===|$)', content, re.DOTALL | re.IGNORECASE)
            if main_match:
                main_content = main_match.group(1).strip()
                if '[FEATURED_IMAGE_PLACEHOLDER]' not in main_content:
                    main_content = "[FEATURED_IMAGE_PLACEHOLDER]\n\n" + main_content
                result['main_content'] = main_content
            else:
                result['main_content'] = f"[FEATURED_IMAGE_PLACEHOLDER]\n\n<p>Learn <strong>how to {keyword}</strong>.</p>"
            
            # Extract quick tips
            if quick_tips_enabled:
                tips_match = re.search(r'===\s*QUICK TIPS\s*===\s*(.+?)(?===|$)', content, re.DOTALL | re.IGNORECASE)
                if tips_match:
                    result['quick_qa'] = tips_match.group(1).strip()
                else:
                    result['quick_qa'] = f"<h3>What is the first step?</h3><p>Start by understanding the basics of {keyword}.</p>"
            else:
                result['quick_qa'] = ""
            
            # Extract FAQs
            faqs_match = re.search(r'===\s*FAQS\s*===\s*(.+?)$', content, re.DOTALL | re.IGNORECASE)
            if faqs_match:
                result['faqs'] = faqs_match.group(1).strip()
            else:
                result['faqs'] = f"<h3>How do I {keyword}?</h3><p>Follow the step-by-step instructions above.</p>"
            
            # Apply local simplify if enabled
            try:
                if config.get('readability_local_simplify', False):
                    for key in ['quick_summary', 'key_takeaways', 'main_content', 'quick_qa', 'faqs']:
                        if result.get(key):
                            result[key] = readability.local_simplify_html(result[key], config, log_message)
            except Exception as e:
                log_message(f"   ⚠️ Local simplify failed: {e}")
            
            log_message(f"   ✅ All content generated successfully in single API call")
            return result
        else:
            return None
            
    except Exception as e:
        log_message(f"   ⚠️ Single API call error: {str(e)}")
        return None


def generate_quick_summary(keyword, title, config, log_message, generate_ai_content):
    """Generate a bolded quick summary"""
    try:
        prompt = f"""Write a concise, bolded summary paragraph for the article titled "{title}" about "{keyword}".

Requirements:
- 2-3 sentences maximum
- Start with the most important point
- Use <strong> tags for emphasis (not **bold**)
- Keep it under 150 words
- Make it engaging and informative

Return only the HTML paragraph with <strong> tags for emphasis."""
        
        content, api_used = generate_ai_content(prompt, config)
        if content:
            # Clean up any markdown formatting
            content = re.sub(r'\*\*([^\*]+)\*\*', r'<strong>\1</strong>', content)
            content = content.strip()
            try:
                if config.get('readability_local_simplify', False):
                    content = readability.local_simplify_html(content, config, log_message)
            except Exception as e:
                log_message(f"   ⚠️ Local simplify failed: {e}")
            return content
        else:
            return f"<p><strong>{keyword}</strong> is an essential topic that provides valuable insights and practical knowledge for anyone interested in learning more about this subject.</p>"
            
    except Exception as e:
        return f"<p><strong>{keyword}</strong> is an essential topic that provides valuable insights and practical knowledge.</p>"


def generate_key_takeaways(keyword, title, config, log_message, generate_ai_content):
    """Generate key takeaways section"""
    try:
        prompt = f"""Create a "Key Takeaways" section for the article "{title}" about "{keyword}".

Requirements:
- 5-7 bullet points
- Each point should be actionable or insightful
- Start with strong, clear statements
- Use <strong> tags for emphasis (not **bold**)
- Keep each point under 20 words
- Focus on the most important information

Format as HTML:
<h2>Key Takeaways</h2>
<ul>
<li><strong>Point 1:</strong> explanation</li>
<li><strong>Point 2:</strong> explanation</li>
...
</ul>

Return only the HTML."""
        
        content, api_used = generate_ai_content(prompt, config)
        if content:
            # Clean up any markdown formatting
            content = re.sub(r'\*\*([^\*]+)\*\*', r'<strong>\1</strong>', content)
            content = content.strip()
            try:
                if config.get('readability_local_simplify', False):
                    content = readability.local_simplify_html(content, config, log_message)
            except Exception as e:
                log_message(f"   ⚠️ Local simplify failed: {e}")
            return content
        else:
            return f"""<h2>Key Takeaways</h2>
<ul>
<li><strong>Understanding {keyword}:</strong> Provides essential knowledge for making informed decisions</li>
<li><strong>Practical applications:</strong> Can be applied in various real-world scenarios</li>
<li><strong>Key benefits:</strong> Offers significant advantages when properly implemented</li>
<li><strong>Important considerations:</strong> Requires attention to specific details and best practices</li>
<li><strong>Future implications:</strong> Continues to evolve and impact related fields</li>
</ul>"""
            
    except Exception as e:
        return f"""<h2>Key Takeaways</h2>
<ul>
<li><strong>Understanding {keyword}:</strong> Provides essential knowledge for making informed decisions</li>
<li><strong>Practical applications:</strong> Can be applied in various real-world scenarios</li>
</ul>"""


def generate_post_content(keyword, title, category, word_count, config, log_message, generate_ai_content):
    """Generate main article content"""
    try:
        prompt = f"""Generate a detailed, SEO-optimized "How to [TASK]" article with exceptional readability and conversational tone.

#Writing Guidelines
Tone: Write conversationally, like sharing your experience with a friend. Use empathy, relatable anecdotes, and a natural flow to engage readers.
Readability: Keep sentences short and avoid jargon. Use simple language and concise paragraphs for a high Flesch-Kincaid Reading Ease score of 95+. Flesch-Kincaid Reading Ease = 206.835 - 1.015 x (words/sentences) - 84.6 x (syllables/words).
Authenticity: Avoid promotional language. Offer truthful insights by balancing strengths and areas for improvement.
SEO Best Practices:
Incorporate the focus keyword naturally throughout the review, especially in headings and body text.
Address related search intents by including relevant keywords naturally.
Structure content with headings, subheadings, and bullet points for easy scanning.

Requirements:
1. Write like you are talking to an audience and sharing personal experiences.
2. Show high level of expertise with natural, friendly tone.
3. Provide step-by-step instructions with clear, simple explanations.
4. Include:
   - SEO-friendly introduction that explains the problem conversationally. DO NOT repeat the post title at the start of the introduction as it is already displayed at the top.
   - A quick overview of what tools/materials are needed.
   - A step-by-step guide with numbered steps.
   - Pro tips, warnings, or common mistakes shared as personal insights.
   - FAQs (5–7) with helpful, conversational answers.
   - A short conclusion with actionable advice.

SEO Requirements:
- Use the keyword **"[TARGET KEYWORD]"** naturally 1–2 times per section.
- Include related keywords and semantic phrases organically.
- Make content unique and avoid repetitive sentences.
- Optimize headings (H2, H3) using keyword variations.

Content Quality Rules:
- No fluff, no generic AI-sounding lines.
- Use examples, real-life scenarios, and practical insights.
- Keep paragraphs short (1–3 sentences).
- Make every step simple and doable.
- Write as if you're explaining this to a friend over coffee.

Return the complete article in HTML format only, using proper HTML tags:
- Use <h2> for main section headings
- Use <h3> for step subheadings
- Use <p> for paragraphs
- Use <ul> and <li> for bullet points
- Use <strong> for emphasis (not **bold**)
- Use blockquote for tips and warnings
- Use <em> for italics

IMPORTANT: Do NOT wrap the HTML in markdown code blocks or backticks. Return only the raw HTML content without any markdown formatting.

Article Structure:
H2: Why This Matters / Understanding the Problem
H2: What You Need
H2: Step-by-Step Guide to {title}
H3: Step 1: …
H3: Step 2: …
H3: Step 3: … (continue as needed)
H2: Pro Tips & Common Mistakes to Avoid
H2: FAQs About {title}
H2: Final Thoughts

Target Keyword: "{title}"
Length: {word_count} words"""
        
        # Readability snippet is injected by app.generate_ai_content centrally to avoid duplicates
        content, api_used = generate_ai_content(prompt, config, topic=keyword)
        if content:
            # Add image placeholder at the very beginning
            image_placeholder = "[FEATURED_IMAGE_PLACEHOLDER]"
            # Optionally run a local simplify pass to further improve readability without API calls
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
            return f"{image_placeholder}\n\n{content.strip()}"
        else:
            return f"[FEATURED_IMAGE_PLACEHOLDER]\n\n<p>This is a comprehensive guide about <strong>{keyword}</strong>.</p>"
            
    except Exception as e:
        log_message(f"   ⚠️ Content generation error: {str(e)}")
        return f"[FEATURED_IMAGE_PLACEHOLDER]\n\n<p>This is a comprehensive guide about <strong>{keyword}</strong>.</p>"


def generate_quick_qa(keyword, title, config, log_message, generate_ai_content):
    """Generate 5 quick questions and answers"""
    try:
        prompt = f"""Generate exactly 5 quick questions and answers about "{keyword}" for the blog post titled "{title}".

Requirements:
- Quick, common questions people have
- Answers should be 1-2 sentences, direct and helpful
- Conversational, engaging tone
- Include keyword naturally
- HTML format: <h3>Question?</h3><p>Answer...</p>

Return HTML only, no additional text."""
        
        content, api_used = generate_ai_content(prompt, config)
        if content:
            try:
                if config.get('readability_local_simplify', False):
                    content = readability.local_simplify_html(content, config, log_message)
            except Exception as e:
                log_message(f"   ⚠️ Local simplify failed: {e}")
            return content.strip()
        else:
            return f"""<h3>What is {keyword}?</h3>
<p><strong>{keyword}</strong> refers to essential knowledge and techniques that can significantly improve your understanding and results.</p>

<h3>Why is {keyword} important?</h3>
<p>Mastering <strong>{keyword}</strong> provides practical benefits and helps you achieve better outcomes.</p>

<h3>How does {keyword} work?</h3>
<p><strong>{keyword}</strong> involves specific methods and approaches that deliver effective results.</p>

<h3>When should I use {keyword}?</h3>
<p>You can apply <strong>{keyword}</strong> techniques whenever you need better results.</p>

<h3>What are the benefits of {keyword}?</h3>
<p>Learning <strong>{keyword}</strong> offers numerous advantages including improved efficiency and practical applications.</p>"""
            
    except Exception as e:
        return f"""<h3>What is {keyword}?</h3>
<p><strong>{keyword}</strong> refers to essential knowledge and techniques.</p>"""


def generate_faqs(keyword, title, config, log_message, generate_ai_content):
    """Generate SEO-optimized FAQs"""
    try:
        prompt = f"""Generate 6 FAQs for "{keyword}" (title: "{title}").

Requirements:
- Natural questions people ask
- Include keyword in some questions
- 2-3 sentence answers
- HTML format: <h3>Question?</h3><p>Answer...</p>

Return HTML only."""
        
        content, api_used = generate_ai_content(prompt, config)
        if content:
            try:
                if config.get('readability_local_simplify', False):
                    content = readability.local_simplify_html(content, config, log_message)
            except Exception as e:
                log_message(f"   ⚠️ Local simplify failed: {e}")
            return content.strip()
        else:
            return f"""<h3>What is {keyword}?</h3>
<p><strong>{keyword}</strong> is an important topic with many practical applications and benefits.</p>

<h3>How can {keyword} help me?</h3>
<p>Understanding <strong>{keyword}</strong> can improve your knowledge and provide practical solutions.</p>"""
            
    except Exception as e:
        return f"""<h3>What is {keyword}?</h3>
<p><strong>{keyword}</strong> is an important topic with many practical applications.</p>"""


def search_youtube_video(keyword, title, config, log_message):
    """Search YouTube for related videos"""
    try:
        youtube_api_key = config.get('youtube_api_key', '')
        if not youtube_api_key:
            log_message("   ⚠️ YouTube API key not configured")
            return ""
        
        from googleapiclient.discovery import build
        
        search_query = f"{title} {keyword}"
        youtube = build('youtube', 'v3', developerKey=youtube_api_key)
        
        search_response = youtube.search().list(
            q=search_query,
            part='snippet',
            type='video',
            maxResults=5,
            order='relevance',
            safeSearch='strict'
        ).execute()
        
        items = search_response.get('items', [])
        
        if items:
            video = items[0]
            video_id = video['id']['videoId']
            video_title = video['snippet']['title']
            channel_title = video['snippet']['channelTitle']
            description = video['snippet']['description'][:150] + '...' if len(video['snippet']['description']) > 150 else video['snippet']['description']
            
            log_message(f"   📺 Found video: {video_title}")
            
            embed_html = f'''
<div class="youtube-video-container" style="text-align: center; margin: 30px 0; padding: 20px; background: linear-gradient(135deg, #f5f7fa 0%, #c3cfe2 100%); border-radius: 12px; box-shadow: 0 4px 15px rgba(0,0,0,0.1);">
    <h3 style="color: #2c3e50; margin-bottom: 15px; font-size: 1.4em;">🎥 Related Video: {video_title}</h3>
    <div style="position: relative; padding-bottom: 56.25%; height: 0; overflow: hidden; border-radius: 8px; box-shadow: 0 8px 25px rgba(0,0,0,0.15);">
        <iframe width="560" height="315" 
                src="https://www.youtube.com/embed/{video_id}?rel=0" 
                srcdoc="<style>*{{padding:0;margin:0;overflow:hidden}}html,body{{height:100%}}img,span{{position:absolute;width:100%;top:0;bottom:0;margin:auto}}span{{height:1.5em;text-align:center;font:48px/1.5 sans-serif;color:white;text-shadow:0 0 0.5em black}}</style><a href=https://www.youtube.com/embed/{video_id}?autoplay=1><img src=https://img.youtube.com/vi/{video_id}/hqdefault.jpg alt='{video_title}'><span>▶</span></a>"
                title="{video_title}" 
                frameborder="0" 
                allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" 
                allowfullscreen 
                loading="lazy"
                style="position: absolute; top: 0; left: 0; width: 100%; height: 100%; border-radius: 8px;">
        </iframe>
    </div>
    <div style="margin-top: 15px; text-align: left; max-width: 560px; margin-left: auto; margin-right: auto;">
        <p style="margin: 8px 0; color: #34495e; font-weight: 600; font-size: 1em;">
            📺 <strong>{channel_title}</strong>
        </p>
        <p style="margin: 8px 0; color: #7f8c8d; font-size: 0.9em; line-height: 1.4;">
            {description}
        </p>
    </div>
</div>
'''
            return embed_html
        else:
            log_message("   ⚠️ No YouTube videos found")
            return ""
            
    except Exception as e:
        log_message(f"   ⚠️ YouTube search error: {str(e)}")
        return ""


def generate_image_keyword(keyword, title, config, log_message, generate_ai_content):
    """Generate a highly relevant image search keyword using AI"""
    try:
        log_message(f"   🤖 Generating optimized image search keyword for: {keyword}")
        prompt = f"""
        Given the article title: "{title}"
        And the main keyword: "{keyword}"
        
        Generate a single, short (2-4 words) search query for high-quality, professional photographs that would be perfect as a featured image for this blog post.
        The search query should be specific, visual, and likely to return great stock photo results from Bing/Google.
        
        Response format: Just the search query, nothing else.
        Example: "modern smart vacuum cleaning" or "family kitchen renovation"
        """
        
        optimized_keyword = generate_ai_content(prompt, config, topic=keyword)
        
        # Handle cases where generate_ai_content returns (content, api_used) tuple
        if isinstance(optimized_keyword, tuple):
            optimized_keyword = optimized_keyword[0]
        
        if optimized_keyword and len(optimized_keyword.strip()) > 2:
            # Clean up the response (remove quotes, etc.)
            optimized_keyword = optimized_keyword.strip().strip('"').strip("'")
            log_message(f"   ✨ Optimized image keyword: {optimized_keyword}")
            return optimized_keyword
            
        return keyword if keyword else title
    except Exception as e:
        log_message(f"   ⚠️ Could not optimize image keyword: {str(e)}")
        return keyword if keyword else title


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
                                # Convert to RGB if necessary for processing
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
            if content.startswith(b'\x1f\x8b'):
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

            except Exception:
                continue

        log_message(f"      ❌ No valid images found after testing {len(links)} Better Bing URLs")
        return None, None

    except Exception as e:
        log_message(f"      ❌ Better Bing search error: {str(e)[:100]}")
        return None, None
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


def search_bing_images_batch(keyword, title, count, used_urls, config, log_message):
    """Search Bing once and return multiple valid images from a single search"""
    try:
        log_message(f"      🔍 Batch Bing search for {count} images: '{keyword}'")
        image_urls = bing_image_urls(keyword, limit=30)
        if not image_urls:
            log_message(f"      ❌ No image URLs found")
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


def add_images_to_content(content, keyword, title, category, images_per_post, used_image_urls, config, log_message, generate_ai_content=None, generate_openrouter_image=None, generate_google_image=None, search_duckduckgo_image=None, show_featured_image=True):
    """Add Bing images or AI images with text overlay to content"""
    try:
        # If keyword is empty, use title for image search
        if keyword and keyword.strip():
            # For how-to articles, make image search more specific by adding "how to" if not present
            search_keyword = keyword
            if not keyword.lower().startswith('how to'):
                search_keyword = f"how to {keyword}"
        else:
            search_keyword = title
        
        log_message(f"   🔍 Image search term: {search_keyword}")
        featured_image_id = None
        
        # Generate images (max 4)
        num_images = min(images_per_post, 4)
        
        # Batch Fetch images - search once and collect multiple results
        batch_images = []
        image_source = config.get('image_generation_source', 'bing')
        
        if image_source == 'duckduckgo' and search_duckduckgo_image:
            from app import search_duckduckgo_images_batch
            batch_images = search_duckduckgo_images_batch(search_keyword, title, num_images, used_image_urls, config, log_message)
        elif image_source in ('bing', 'better_bing'):
            # Single search for Bing/BetterBing - collect multiple images at once
            log_message(f"   🔍 Performing single {image_source} search for {num_images} images...")
            if image_source == 'better_bing':
                batch_images = search_better_bing_images_batch(search_keyword, title, num_images, used_image_urls, config, log_message)
            else:
                batch_images = search_bing_images_batch(search_keyword, title, num_images, used_image_urls, config, log_message)
            if not batch_images:
                if image_source == 'better_bing':
                    batch_images = search_bing_images_batch(search_keyword, title, num_images, used_image_urls, config, log_message)
                else:
                    batch_images = search_better_bing_images_batch(search_keyword, title, num_images, used_image_urls, config, log_message)

        for i in range(num_images):
            image_data = None
            source_url = None
            
            if image_source in ('duckduckgo', 'bing', 'better_bing'):
                # Use batch results from single search
                if batch_images and i < len(batch_images):
                    image_data, source_url = batch_images[i]
                elif i == 0:
                    log_message(f"      🔄 No batch images available. Trying single search fallback...")
                    image_data, source_url = search_bing_image(search_keyword, title, used_image_urls, config, log_message)
            elif image_source == 'openrouter' and generate_openrouter_image:
                log_message(f"      🎨 Generating image #{i+1} with OpenRouter...")

                # Simple prompt using keyword/title as requested to save costs and avoid cartoon styles
                image_prompt = f"Professional, high-quality photograph of {search_keyword}. Clean composition, sharp focus, natural lighting, realistic style. No text, labels, or watermarks."
                log_message(f"      📝 Image Prompt: {image_prompt}")
                
                image_data, source_url = generate_openrouter_image(image_prompt, config, log_message)
            elif image_source == 'google' and generate_google_image:
                log_message(f"      🎨 Generating image #{i+1} with Google Imagen...")
                
                # Simple prompt using keyword/title as requested to save costs and avoid cartoon styles
                image_prompt = f"Professional, high-quality photograph of {search_keyword}. Clean composition, sharp focus, natural lighting, realistic style. No text, labels, or watermarks."
                log_message(f"      📝 Image Prompt: {image_prompt}")
                
                image_data, source_url = generate_google_image(image_prompt, config, log_message)
            else:
                # Fallback single search
                image_data, source_url = search_bing_image(search_keyword, title, used_image_urls, config, log_message)
            
            # LAST RESORT: Try Better Bing if everything else failed
            if not image_data and image_source not in ('better_bing', 'bing'):
                log_message(f"      🔄 Searching Better Bing as last resort...")
                image_data, source_url = search_better_bing_image(search_keyword, title, used_image_urls, config, log_message)
            
            if image_data:
                # Add text overlay (Optional)
                processed_image = image_data
                
                # Special processing for AI images (Crop to landscape + Resize 700px)
                if image_source in ['google', 'openrouter']:
                    processed_image = process_ai_image(image_data, search_keyword)
                else:
                    # Regular processing for Bing/Others
                    if config.get('enable_image_overlay', False):
                        log_message(f"      ✍️ Adding text overlay to image...")
                        processed_image = add_text_overlay_to_image(image_data, title, category)
                    # Add EXIF metadata
                    processed_image = add_exif_metadata(processed_image, search_keyword)
                
                # Upload to WordPress
                image_id = upload_image_to_wordpress(processed_image, search_keyword, title, i, config, log_message)
                
                if image_id:
                    if i == 0:
                        featured_image_id = image_id
                    
                    # Get image URL
                    image_url = get_image_url(image_id, config)
                    
                    if image_url:
                        # Create image HTML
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
                            # Featured image at the beginning
                            if show_featured_image:
                                if is_ai_image:
                                    # Plain styling for AI images
                                    image_html = f'''<div style="text-align: center; margin: 15px 0 20px 0;">
<img src="{image_url}" alt="{title}" style="max-width: 100%; height: auto; border-radius: 8px;" loading="lazy" decoding="async" />
</div>'''
                                else:
                                    # Plain styling for Bing images
                                    image_html = f'''<div style="text-align: center; margin: 15px 0 20px 0;">
<img src="{image_url}" alt="{title}" style="max-width: 100%; height: auto; border-radius: 8px;" loading="lazy" decoding="async" />
<p style="font-style: italic; color: #666; margin-top: 10px; font-size: 0.9em; font-weight: 500;">Featured image for {search_keyword}</p>
{image_credit}
</div>'''
                                # In howto_article, we check for placeholder first, then fallback to top
                                if re.search(r'\[\s*FEATURED_IMAGE_PLACEH?O?LDER\s*\]', content, re.IGNORECASE):
                                    content = re.sub(r'\[\s*FEATURED_IMAGE_PLACEH?O?LDER\s*\]', image_html, content, count=1, flags=re.IGNORECASE)
                                else:
                                    content = image_html + "\n\n" + content
                            else:
                                # Remove placeholder but keep featured_image_id for WP
                                content = re.sub(r'\[\s*FEATURED_IMAGE_PLACEH?O?LDER\s*\]', '', content, count=1, flags=re.IGNORECASE)
                        else:
                            # Content images
                            if is_ai_image:
                                # Plain styling for AI images
                                image_html = f'''
<div style="text-align: center; margin: 30px 0;">
    <img src="{image_url}" alt="{title}" style="max-width: 100%; height: auto; border-radius: 8px;" loading="lazy" decoding="async" />
</div>'''
                            else:
                                # Plain styling for Bing images
                                image_html = f'''
<div style="text-align: center; margin: 30px 0;">
    <img src="{image_url}" alt="{title}" style="max-width: 100%; height: auto; border-radius: 8px;" loading="lazy" decoding="async" />
    <p style="font-style: italic; color: #666; margin-top: 12px; font-size: 0.9em; font-weight: 500;">Visual guide about {search_keyword}</p>
    {image_credit}
</div>'''
                            # Insert into content at strategic positions
                            content = insert_content_image(content, image_html, i - 1)
            else:
                # Use placeholder for featured image
                if i == 0:
                    placeholder_data = create_placeholder_image(search_keyword, title)
                    # Add EXIF metadata (Keywords)
                    placeholder_data = add_exif_metadata(placeholder_data, search_keyword)
                    image_id = upload_image_to_wordpress(placeholder_data, search_keyword, title, i, config, log_message)
                    if image_id:
                        featured_image_id = image_id
                        image_url = get_image_url(image_id, config)
                        if image_url:
                            if show_featured_image:
                                image_html = f'''<div style="text-align: center; margin: 15px 0 20px 0;">
<img src="{image_url}" alt="{title}" style="max-width: 100%; height: auto; border-radius: 8px; box-shadow: 0 4px 8px rgba(0,0,0,0.1);" loading="lazy" decoding="async" />
<p style="font-style: italic; color: #666; margin-top: 8px; font-size: 0.9em;">Featured image for {search_keyword}</p>
</div>'''
                                # In howto_article, we check for placeholder first, then fallback to top
                                if re.search(r'\[\s*FEATURED_IMAGE_PLACEH?O?LDER\s*\]', content, re.IGNORECASE):
                                    content = re.sub(r'\[\s*FEATURED_IMAGE_PLACEH?O?LDER\s*\]', image_html, content, count=1, flags=re.IGNORECASE)
                                else:
                                    content = image_html + "\n\n" + content
                            else:
                                # Remove placeholder but keep featured_image_id for WP
                                content = re.sub(r'\[\s*FEATURED_IMAGE_PLACEH?O?LDER\s*\]', '', content, count=1, flags=re.IGNORECASE)
        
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


def upload_image_to_wordpress(image_data, keyword, title, index, config, log_message):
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
        
        # Optimize image (resize and convert to WebP)
        image_data = add_exif_metadata(image_data, keyword)
        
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

        # Build auth header for this request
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
    """Generate table of contents from H2 headings (matching info_article style)"""
    try:
        # Improved regex to handle nested tags inside headings
        h2_matches = re.findall(r'<h2[^>]*id="([^"]+)"[^>]*>(.*?)</h2>', content, re.DOTALL | re.IGNORECASE)
        
        if len(h2_matches) < 2:
            return ""
        
        toc_items = []
        for anchor_id, heading_content in h2_matches:
            # Clean possible HTML tags within the heading for the link text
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


def assemble_final_content(content, toc, quick_qa, youtube_video, quick_qa_enabled, embed_video_enabled, quick_summary, key_takeaways, key_takeaways_enabled, title, show_featured_image=True):
    """Assemble all content parts into final HTML"""
    try:
        # Step 1: Normalize content by cleaning up whitespace
        content = content.strip()

        # Step 2: Handle Featured Image removal/extraction
        image_part = ""
        content_without_image = content
        
        # We NO LONGER prepend image in add_images_to_content, but we keep this extraction
        # logic as a safeguard in case any other part of the code prepends it.
        image_match = re.search(r'^\s*(<div style="text-align: center.*?>.*?</div>)', content, flags=re.DOTALL | re.IGNORECASE)
        
        if image_match:
            # ONLY move it to image_part if it looks like a featured image (has "Featured image" in caption)
            # This avoids accidentally stripping a regular content image that happened to be at the top.
            cand_div = image_match.group(1)
            if "Featured image" in cand_div or "Image source" in cand_div:
                image_part = cand_div
                content_without_image = content[image_match.end():].strip()
            
        # Step 3: Parse the remaining sections
        # Find intro (text before the first H2) and main content
        h2_pos = content_without_image.find('<h2')
        if h2_pos != -1:
            intro_part = content_without_image[:h2_pos].strip()
            main_content = content_without_image[h2_pos:].strip()
        else:
            intro_part = content_without_image
            main_content = ""
        
        # Step 4: Re-assemble parts in correct order
        parts = []
        
        # ONLY add the image back if show_featured_image is True
        if show_featured_image and image_part:
            parts.append(image_part)
        
        # Add quick summary (AI generated overview)
        if quick_summary:
            # Check if summary already contains the title as an H1 or H2 at the start
            # If not, and it's favored by user, we could add it, but here we just ensure 
            # the title is present if it's not already there.
            # REMOVED redundancy: The title is already displayed by the theme as the Post Title.
            # if title.lower() not in quick_summary.lower()[:200]:
            #     parts.append(f"<h1>{title}</h1>")
            parts.append(quick_summary)
        
        # Add Introduction
        if intro_part:
            parts.append(intro_part)
        
        # Add rest of the post...
        if key_takeaways_enabled and key_takeaways:
            parts.append(key_takeaways)
        
        if quick_qa_enabled and quick_qa:
            parts.append("<h2>Quick Answers to Common Questions</h2>")
            parts.append(quick_qa)
        
        # Add Table of Contents
        if toc:
            parts.append(toc)
        
        # Add Main Content (includes YouTube video integration)
        if main_content:
            if embed_video_enabled and youtube_video:
                # Insert video before "Final Thoughts" or append at end
                final_thoughts_pattern = r'(<h2[^>]*>(?:Final Thoughts|Conclusion)</h2>)'
                match = re.search(final_thoughts_pattern, main_content, re.IGNORECASE)
                if match:
                    insert_pos = match.start()
                    parts.append(main_content[:insert_pos])
                    parts.append(youtube_video)
                    parts.append(main_content[insert_pos:])
                else:
                    parts.append(main_content)
                    parts.append(youtube_video)
            else:
                parts.append(main_content)
        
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
        for cat_name in categories:
            category_id = get_or_create_category(cat_name, config, log_message)
            if category_id:
                category_ids.append(category_id)
        
        # Add delay before WordPress API calls
        delay_time = random.uniform(delay_min, delay_max)
        log_message(f"   ⏳ WordPress API delay: {delay_time:.1f}s")
        time.sleep(delay_time)
        
        # Prepare post data
        post_data = {
            'title': article_data['title'],
            'content': article_data['content'],
            'categories': category_ids,
            'excerpt': article_data['meta_description'],
            'slug': re.sub(r'[^a-z0-9]+', '-', keyword.lower()).strip('-'),
            'meta': {
                'description': article_data['meta_description']
            }
        }
        
        if article_data['featured_image_id']:
            post_data['featured_media'] = article_data['featured_image_id']
        
        # Set status and date
        # Accept both 'schedule' and WordPress-style 'future' as scheduling requests
        if post_status in ('schedule', 'future'):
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
            post_data['status'] = 'publish' if post_status == 'publish' else 'draft'

        # Debug: show the post payload status/date being sent (no creds)
        try:
            debug_status = post_data.get('status')
            debug_date = post_data.get('date', '')
            log_message(f"   📨 Sending to WordPress: status='{debug_status}', date='{debug_date}'")
        except Exception:
            pass

        # Post to WordPress using HTTPBasicAuth (consistent with other modules)
        response = requests.post(
            f"{wp_api_base}/posts",
            json=post_data,
            auth=HTTPBasicAuth(wp_user, wp_password),
            timeout=60
        )

        if response.status_code in [200, 201]:
            post_response = response.json()
            return post_response.get('link', '')
        else:
            log_message(f"   ❌ Post creation failed: {response.status_code} - {response.text[:200]}")
            return None
            
    except Exception as e:
        log_message(f"   ❌ Post creation error: {str(e)}")
        return None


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
                    return cat['id']
        
        # Create new category
        data = {
            'name': category_name,
            'slug': re.sub(r'[^a-z0-9]+', '-', category_name.lower()).strip('-')
        }
        
        response = requests.post(f"{wp_api_base}/categories", headers=headers, json=data, timeout=10)
        
        if response.status_code == 201:
            category_data = response.json()
            return category_data['id']
        else:
            return 1  # Default to Uncategorized
            
    except Exception as e:
        return 1  # Default to Uncategorized



