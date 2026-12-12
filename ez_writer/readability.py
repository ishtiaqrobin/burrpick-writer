"""
readability.py

Provides a small helper to generate readability instructions to add directly to prompts
so that the model produces content that is already simplified/readable without a follow-up auto-rewrite.
"""
import re


def _avg_sentence_length(text: str) -> float:
    sentences = re.split(r'[\.\?!]\s+', text)
    sentences = [s.strip() for s in sentences if s.strip()]
    if not sentences:
        return 0.0
    words = [len(s.split()) for s in sentences]
    return sum(words) / len(words)


def _count_syllables_in_word(word: str) -> int:
    word = word.lower()
    if len(word) == 0:
        return 0
    # Simple heuristic: count vowel groups as syllables
    vowels = 'aeiouy'
    syllables = 0
    prev_vowel = False
    for char in word:
        is_vowel = char in vowels
        if is_vowel and not prev_vowel:
            syllables += 1
        prev_vowel = is_vowel
    # Remove one silent e at the end
    if word.endswith('e') and syllables > 1:
        syllables -= 1
    if syllables == 0:
        syllables = 1
    return syllables


def compute_flesch_reading_ease(text: str) -> float:
    """Compute approximate Flesch Reading Ease score for a given text.
    This is a heuristic, not as accurate as textstat, but useful for diagnostics.
    """
    # Strip HTML-like tags if present
    plain = re.sub(r'<[^>]+>', '', text)
    sentences = re.split(r'[\.\?!]+\s*', plain)
    sentences = [s.strip() for s in sentences if s.strip()]
    words = re.findall(r"\w+", plain)
    total_sentences = max(1, len(sentences))
    total_words = max(1, len(words))
    total_syllables = sum(_count_syllables_in_word(w) for w in words)

    # Flesch Reading Ease: 206.835 - 1.015*(words/sentences) - 84.6*(syllables/words)
    score = 206.835 - 1.015 * (total_words / total_sentences) - 84.6 * (total_syllables / total_words)
    return round(score, 1)


def local_simplify_html(html: str, config: dict, log_message=None) -> str:
    """
    A lightweight, non-AI simplification pass that attempts to split long sentences
    and replace some common complex words with simpler synonyms. This avoids
    additional API calls and can help raise simple readability metrics.
    """
    try:
        if not config.get('readability_local_simplify', False):
            return html

        try:
            from bs4 import BeautifulSoup
        except Exception:
            # BeautifulSoup not available; fallback to no-op
            return html

        soup = BeautifulSoup(html, 'html.parser')

        # Simplification parameters
        max_words_in_sentence = config.get('readability_target_avg_sentence_len', 18) + 6
        # Phrase-level replacements go first (must be replaced before single-word replacements)
        word_replacements = {
            # longer phrases
            'at this point in time': 'now',
            'at this time': 'now',
            'at the present time': 'now',
            'by means of': 'by',
            'with regard to': 'about',
            'with respect to': 'about',
            'with the exception of': 'except',
            'as a result of': 'because',
            'as a consequence of': 'because',
            'in order to': 'to',
            'in the event of': 'if',
            'in the event that': 'if',
            'in spite of': 'despite',
            'due to the fact that': 'because',
            'owing to the fact that': 'because',
            'in light of the fact that': 'because',
            'in the near future': 'soon',
            'for the purpose of': 'to',
            'with the aim of': 'to',
            'in addition to': 'and',
            'as well as': 'and',
            'in order for': 'to',
            'prior to': 'before',
            'subsequent to': 'after',
            'in the event of': 'if',
            'in the event': 'if',
            'in the interim': 'meanwhile',
            'subsequently to': 'after',
            'insofar as': 'as far as',
            'as soon as possible': 'ASAP',
            'in this regard': 'in this area',
            'for the sake of': 'for',
            'each and every': 'each',
            'in the majority of cases': 'mostly',
            # contractions and common phrase replacements
            'do not': "don't",
            'does not': "doesn't",
            'did not': "didn't",
            'can not': "can't",
            'cannot': "can't",
            'will not': "won't",
            'would not': "wouldn't",
            'should not': "shouldn't",
            'could not': "couldn't",
            'is not': "isn't",
            'are not': "aren't",
            'was not': "wasn't",
            'were not': "weren't",
            'it is': "it's",
            'it has': "it's",
            'that is': "i.e.",
            'that was': "that was",
            'there is': "there's",
            'there are': "there are",
            'there was': "there was",
            'there were': "there were",
            'it will': "it'll",
            'i am': "I'm",
            'i will': "I'll",
            'i have': "I've",
            'we have': "we've",
            'we will': "we'll",
            'we are': "we're",
            'you are': "you're",
            'you have': "you've",
            'you will': "you'll",
            'utilize': 'use',
            'utilizes': 'uses',
            'utilizing': 'using',
            'utilise': 'use',
            'utilises': 'uses',
            'utilising': 'using',
            'demonstrate': 'show',
            'demonstrates': 'shows',
            'demonstrated': 'showed',
            'numerous': 'many',
            'optimal': 'best',
            'significant': 'big',
            'subsequently': 'then',
            'implement': 'use',
            'implementing': 'using',
            'commence': 'start',
            'commences': 'starts',
            'commenced': 'started',
            'terminate': 'end',
            'terminated': 'ended',
            'ascertain': 'find out',
            'ascertained': 'found out',
            'allocate': 'give',
            'allocated': 'given',
            'ameliorate': 'improve',
            'ameliorates': 'improves',
            'ameliorated': 'improved',
            'facilitate': 'help',
            'facilitates': 'helps',
            'facilitated': 'helped',
            'commonly': 'often',
            'approximately': 'about',
            'predominantly': 'mostly',
            'endeavour': 'try',
            'endeavours': 'tries',
            'endeavoured': 'tried',
            'prioritise': 'prioritize',
            'prioritizes': 'prioritizes',
            'prioritised': 'prioritized',
            'prioritize': 'focus on',
            'endeavor': 'try',
            'endeavors': 'tries',
            'endeavored': 'tried',
            'ascertains': 'finds out',
            'hence': 'so',
            'therefore': 'so',
            'in order to': 'to',
            'in the event that': 'if',
            'in spite of': 'despite',
            'ameliorating': 'improving',
            'ameliorable': 'improvable',
            'impact': 'effect',
            'impacts': 'affects',
            'implemented': 'used',
            'implementation': 'use',
            'is able to': 'can',
            'is capable of': 'can',
            'utilized': 'used',
            'minimum': 'min',
            'maximum': 'max',
            'enable': 'allow',
            'enables': 'allows',
            # further replacements
            'comprehensive': 'complete',
            'comprehensively': 'completely',
            'comprise': 'include',
            'comprises': 'includes',
            'comprising': 'including',
            'presence of': 'presence',
            'regarding': 'about',
            'regards': 'about',
            'regardless of': 'despite',
            'consequently': 'so',
            'notwithstanding': 'despite',
            'pertaining to': 'about',
            'regardless': 'despite',
            'iso': 'is',
            'moreover': 'also',
            'furthermore': 'also',
            'herein': 'here',
            'therein': 'there',
            'thereafter': 'then',
            'thereto': 'to that',
            'aforementioned': 'mentioned earlier',
            'intersection': 'crossing',
            'initially': 'first',
            'substantial': 'large',
            'substantially': 'much',
            'notably': 'notably',
            'virtually': 'almost',
            'nevertheless': 'however',
            'indeed': 'yes',
            'aspects': 'parts',
            'methodology': 'method',
            'utilization': 'use',
            'optimum': 'best',
            'prioritize': 'focus on',
            'prioritization': 'focus',
            'synergy': 'cooperation',
            'utilises': 'uses',
            'facilitation': 'help',
            'ameliorates': 'improves',
            'ameliorated': 'improved',
            'ameliorating': 'improving',
            'suboptimal': 'poor',
            'implementations': 'implementations',
            'implementation': 'implementation',
            'evaluation': 'test',
            'evaluate': 'test',
            'evaluated': 'tested',
            'assessment': 'review',
            'demonstrably': 'clearly',
            'substantiate': 'support',
            'substantially': 'largely',
            'illustrate': 'show',
            'illustrates': 'shows',
            'illustrated': 'shown',
        }

        tags_to_simplify = ['p', 'li', 'blockquote', 'td', 'dd', 'h2', 'h3', 'h4']
        modified = 0

        for element in soup.find_all(tags_to_simplify):
            # Skip elements with no text
            if not element.string and not element.get_text(strip=True):
                continue

            # Process each text node inside the element
            for text_node in element.find_all(text=True):
                parent_tag = text_node.parent.name
                if parent_tag not in tags_to_simplify:
                    continue

                original = str(text_node)
                # Replace long words with simpler synonyms
                simplified = original
                for long_word, short_word in word_replacements.items():
                    simplified = re.sub(rf'\b{long_word}\b', short_word, simplified, flags=re.IGNORECASE)

                # Split into sentences and simplify long sentences
                parts = re.split(r'([.!?])\s*', simplified)
                rebuilt = ''
                i = 0
                while i < len(parts):
                    sentence = parts[i].strip()
                    sep = ''
                    if i + 1 < len(parts):
                        sep = parts[i + 1]
                    i += 2

                    if not sentence:
                        continue
                    words = sentence.split()
                    if len(words) > max_words_in_sentence:
                        # Try to split by commas or semicolons
                        subs = re.split(r'[;,]\s*', sentence)
                        if len(subs) > 1:
                            for s in subs:
                                rebuilt += s.strip() + '. '
                        else:
                            # Split roughly in half
                            half = len(words) // 2
                            first = ' '.join(words[:half])
                            second = ' '.join(words[half:])
                            rebuilt += first.strip() + '. ' + second.strip() + '. '
                        modified += 1
                    else:
                        rebuilt += sentence + (sep + ' ' if sep else '. ')

                # Trim and replace the text node if simplified
                new_text = rebuilt.strip()
                if new_text and new_text != original:
                    text_node.replace_with(new_text)

        if modified and log_message:
            log_message(f"   🔧 Local simplification performed: modified {modified} text nodes")

        return str(soup)
    except Exception as e:
        if log_message:
            log_message(f"   ⚠️ Local simplification error: {e}")
        return html


def improve_readability_html(html: str, config: dict, generate_ai_content, log_message) -> str:
    """
    Legacy helper that rewrites HTML content using an AI call. Keep present for compatibility,
    but prefer adding readability instructions to prompts instead (avoid extra API calls).
    """
    try:
        if not config.get('readability_enabled', False):
            return html
        # Build similar instructions as in `get_readability_prompt` and call AI
        # (but this is intentionally not used by default to avoid extra API calls).
        return html
    except Exception:
        return html


def get_readability_prompt(config: dict) -> str:
    """
    Return a short set of readability instructions to append to a generation prompt.
    """
    if not config.get('readability_enabled', False):
        return ''

    level_map = {
        'grade_6': '6th grade',
        'grade_8': '8th grade',
        'grade_10': '10th grade',
        'adult_simple': 'clear, easy-to-read adult level'
    }
    level = level_map.get(config.get('reading_level', 'grade_8'), '8th grade')
    target_avg = config.get('readability_target_avg_sentence_len', 18)

    # Map suggested Flesch reading ease targets per level
    flesch_map = {
        'grade_6': 85,
        'grade_8': 75,
        'grade_10': 65,
        'adult_simple': 70
    }
    flesch_target = flesch_map.get(config.get('reading_level', 'grade_8'), 75)

    prompt = (
        f"\n\nREADABILITY GUIDELINES (STRICT):\n"
        f"- Use language suitable for an average {level} reader. Aim for a Flesch Reading Ease score >= {flesch_target}. "
        f"- Keep sentences short: target average {target_avg} words; max sentence 20 words recommended; split any sentence longer than 20 words into 2-3 shorter sentences. "
        f"- Use active voice. Avoid passive constructions and nested clauses. "
        f"- Prefer common, simple words (prefer <= 3 syllables); replace uncommon or long words with simpler synonyms. "
        f"- Use short paragraphs (1-3 sentences). After each paragraph consider adding a 1-sentence summary labeled 'In short:'. "
        f"- Use bullet points for lists and feature explanations; keep each bullet to 10-18 words. "
        f"- Avoid parentheses, dashes for long clauses, and excessive punctuation. Prefer periods and short sentences. "
        f"- Preserve all HTML tags, attributes, image filenames, links, and headings exactly as instructed. Do not change the structure, only rewrite the text content. "
        f"- If any paragraph remains complex or long, automatically split it into multiple short paragraphs. "
        f"\nExamples (before -> after):\n"
        f"- 'The device demonstrates impressive performance across numerous scenarios and user needs.' -> 'The device performs well in many situations.'\n"
        f"- 'Utilizing its advanced thermal control, consumers may observe improved battery longevity.' -> 'Better temperature control helps the battery last longer.'"
    )

    # If user requests HUMAN TONE, add more explicit instructions for natural language
    if config.get('readability_human_tone', False):
        prompt += (
            "\n\nHUMAN TONE ADDITION:\n"
            "- Write in a natural, conversational style as if an experienced human expert is explaining things. "
            "- Use contractions where natural (e.g., don't, it's, you're). "
            "- Occasionally use first-person or second-person phrasing (I, we, you) when it makes sense. "
            "- Include relatable examples and short anecdotes; add short pauses like 'For example,' or 'In short,'. "
            "- Vary sentence length to keep a human rhythm; include rhetorical transitions and signposting phrases (e.g., 'However', 'On the other hand', 'In short'). "
            "- Avoid AI-like formality; prefer idiomatic and natural phrasing. "
            "- Avoid repeating identical sentence structures back to back."
        )

    return prompt
