from PIL import Image, ImageDraw, ImageFont
import io

def wrap_text(text, font, draw, max_width):
    """Wrap text to fit within max_width"""
    words = text.split()
    lines = []
    current_line = []
    
    for word in words:
        current_line.append(word)
        # Check width
        test_line = ' '.join(current_line)
        bbox = draw.textbbox((0, 0), test_line, font=font)
        if bbox[2] - bbox[0] > max_width:
            if len(current_line) == 1:
                lines.append(current_line.pop())
            else:
                current_line.pop()
                lines.append(' '.join(current_line))
                current_line = [word]
    
    if current_line:
        lines.append(' '.join(current_line))
    
    return lines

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
            # Try to find a font, fallback to default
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
        keyword_text = f"📝 {keyword.title() if keyword else ''}"
        bbox = draw.textbbox((0, 0), keyword_text, font=font_subtitle)
        text_width = bbox[2] - bbox[0]
        x = (target_width - text_width) // 2
        
        padding = 15
        draw.rectangle([x - padding, y_position - 5, x + text_width + padding, y_position + 35],
                     fill=(59, 130, 246, 200))

        draw.text((x + 1, y_position + 1), keyword_text, fill=(0, 0, 0, 255), font=font_subtitle)
        draw.text((x, y_position), keyword_text, fill=(255, 255, 255, 255), font=font_subtitle)

        # Create image byte array
        img_byte_arr = io.BytesIO()
        img.save(img_byte_arr, format='WebP', quality=85, optimize=True)
        return img_byte_arr.getvalue()
    except Exception as e:
        print(f"Error adding text overlay: {e}")
        return image_data

def create_comparison_featured_image(image_data1, image_data2, keyword=None):
    """
    Creates a comparison featured image with two products side by side
    and a VS circle in the middle.
    """
    try:
        # Load both images
        img1 = Image.open(io.BytesIO(image_data1))
        img2 = Image.open(io.BytesIO(image_data2))

        # Target size for the combined image (max width 730px, aspect ratio ~1.5)
        # 730 / 1.5 = 486.6 -> 486
        target_width, target_height = 730, 486
        half_width = target_width // 2

        def process_half(img, width, height):
            img_ratio = img.width / img.height
            target_ratio = width / height

            if img_ratio > target_ratio:
                # Image is wider than half-container - zoom out to fit height without cutting much
                new_height = height
                new_width = int(new_height * img_ratio)
            else:
                # Image is taller than half-container - zoom out to fit width
                new_width = width
                new_height = int(new_width / img_ratio)

            # Resize image
            img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)
            
            # Create a white background container to avoid cutting
            container = Image.new('RGB', (width, height), (255, 255, 255))
            
            # Center the resized image on the white background
            offset_x = (width - new_width) // 2
            offset_y = (height - new_height) // 2
            
            # We still need to crop if it's larger than container (though resize should prevent it generally)
            # but if it was wider, offset_x might be negative. Let's handle it properly:
            paste_x = max(0, offset_x)
            paste_y = max(0, offset_y)
            
            # If resized image is larger than container, crop it from center
            if new_width > width or new_height > height:
                src_left = max(0, (new_width - width) // 2)
                src_top = max(0, (new_height - height) // 2)
                img = img.crop((src_left, src_top, src_left + width, src_top + height))
                container.paste(img, (0, 0))
            else:
                container.paste(img, (paste_x, paste_y))
                
            return container

        # Process both images to fit their halves
        img1_processed = process_half(img1, half_width, target_height)
        img2_processed = process_half(img2, half_width, target_height)

        # Create base image
        combined = Image.new('RGB', (target_width, target_height))
        combined.paste(img1_processed, (0, 0))
        combined.paste(img2_processed, (half_width, 0))

        # Draw VS Circle
        draw = ImageDraw.Draw(combined)
        circle_radius = 45
        center_x, center_y = target_width // 2, target_height // 2
        
        # Circle boundaries
        left_up = (center_x - circle_radius, center_y - circle_radius)
        right_down = (center_x + circle_radius, center_y + circle_radius)
        
        # Draw white stroke circle
        stroke_width = 6
        draw.ellipse([left_up[0]-stroke_width, left_up[1]-stroke_width, 
                     right_down[0]+stroke_width, right_down[1]+stroke_width], 
                    fill=(255, 255, 255))
        
        # Draw main circle (dark blue/black)
        draw.ellipse([left_up, right_down], fill=(31, 41, 55)) # Gray-800 look

        # Add "VS" text
        try:
            # Use a bold font if available
            font_vs = ImageFont.truetype("arialbd.ttf", 45)
        except:
            try:
                font_vs = ImageFont.truetype("arial.ttf", 45)
            except:
                font_vs = ImageFont.load_default()

        vs_text = "VS"
        bbox = draw.textbbox((0, 0), vs_text, font=font_vs)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]
        
        # Center the text in the circle
        text_x = center_x - text_w // 2
        text_y = center_y - text_h // 2 - 5 # Slight adjustment for baseline
        
        draw.text((text_x, text_y), vs_text, fill=(255, 255, 255), font=font_vs)

        # Save with EXIF
        output = io.BytesIO()
        exif = combined.getexif()
        if keyword:
            exif[0x010e] = str(keyword) # ImageDescription
            try:
                exif[0x9c9e] = keyword.encode('utf-16le') # XPKeywords
            except:
                pass
        exif[0x0131] = "Ez Writer Pro"

        combined.save(output, format='WebP', quality=85, optimize=True, exif=exif)
        return output.getvalue()
    except Exception as e:
        print(f"Error creating comparison image: {e}")
        # Return none or fallback logic? Here we return None to let caller handle
        return None

def add_exif_metadata(image_data, keyword=None, max_width=700):
    """
    Adds EXIF metadata (ImageDescription) to a WebP image and resizes it if needed.
    
    Args:
        image_data: Binary image data
        keyword: The keyword to add to metadata (optional)
        max_width: Maximum width of the image (default 700)
        
    Returns:
        Binary image data with EXIF metadata, optimized and resized
    """
    if not image_data:
        return image_data
        
    try:
        img = Image.open(io.BytesIO(image_data))
        
        # Convert to RGB if necessary
        if img.mode in ('RGBA', 'P'):
            img = img.convert('RGB')
            
        # Resize logic: Landscape (max-w 700), Portrait/Square (max-h 400)
        width, height = img.size
        new_width, new_height = width, height
        needs_resize = False
        
        if height >= width:  # Portrait or Square
            if height > 400:
                new_height = 400
                new_width = int(width * (400 / height))
                needs_resize = True
        else:  # Landscape
            if width > 700:
                new_width = 700
                new_height = int(height * (700 / width))
                needs_resize = True
                
        if needs_resize:
            img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)
        
        # Create EXIF dictionary
        exif = img.getexif()
        if keyword:
            # 0x010e is ImageDescription
            exif[0x010e] = str(keyword)
            # Also try to add XPKeywords if possible (requires encoding)
            try:
                exif[0x9c9e] = keyword.encode('utf-16le')
            except:
                pass
                
        # 0x0131 is Software
        exif[0x0131] = "Ez Writer Pro"
            
        output = io.BytesIO()
        # Save as WebP with EXIF
        img.save(output, format='WebP', quality=85, optimize=True, exif=exif)
        return output.getvalue()
    except Exception as e:
        print(f"Error optimizing image: {e}")
        return image_data

def process_ai_image(image_data, keyword=None, target_width=700, aspect_ratio=1.5):
    """
    Crops a square AI image to landscape and resizes it to target width.
    
    Args:
        image_data: Binary image data
        keyword: Keyword for metadata
        target_width: Final width (700 default)
        aspect_ratio: Target aspect ratio (1.5 for 3:2)
        
    Returns:
        Processed binary image data
    """
    if not image_data:
        return image_data
        
    try:
        img = Image.open(io.BytesIO(image_data))
        
        # Convert to RGB if necessary
        if img.mode in ('RGBA', 'P'):
            img = img.convert('RGB')
            
        width, height = img.size
        
        # 1. Crop square to landscape (center crop)
        # If it's square (or close to it), crop top and bottom
        if (width / height) < aspect_ratio:
            new_height = int(width / aspect_ratio)
            top = (height - new_height) // 2
            bottom = top + new_height
            img = img.crop((0, top, width, bottom))
        
        # 2. Resize to target_width
        width, height = img.size
        if width > target_width:
            new_height = int(height * (target_width / width))
            img = img.resize((target_width, new_height), Image.Resampling.LANCZOS)
            
        # 3. Add metadata
        exif = img.getexif()
        if keyword:
            exif[0x010e] = str(keyword)
            try:
                exif[0x9c9e] = keyword.encode('utf-16le')
            except:
                pass
        exif[0x0131] = "Ez Writer Pro"
            
        output = io.BytesIO()
        img.save(output, format='WebP', quality=85, optimize=True, exif=exif)
        return output.getvalue()
    except Exception as e:
        print(f"Error processing AI image: {e}")
        return image_data

def add_gradient_border(image_data, border_width=15, corner_radius=30):
    """
    Adds a colorful gradient border and rounded corners to an image.
    Accepts either bytes or a PIL Image object.
    Returns: Binary image data (WebP)
    """
    if image_data is None:
        return image_data
        
    try:
        # Load image if it's bytes
        if isinstance(image_data, bytes):
            img = Image.open(io.BytesIO(image_data))
        else:
            img = image_data

        if img.mode != 'RGBA':
            img = img.convert('RGBA')
            
        width, height = img.size
        
        # 1. Create a mask for rounded corners
        mask = Image.new('L', (width, height), 0)
        draw = ImageDraw.Draw(mask)
        draw.rounded_rectangle([0, 0, width, height], radius=corner_radius, fill=255)
        
        # Apply mask to image
        rounded_img = Image.new('RGBA', (width, height), (0, 0, 0, 0))
        rounded_img.paste(img, (0, 0), mask=mask)
        
        # 2. Create the border canvas
        border_width = int(border_width)
        canvas_width = width + (border_width * 2)
        canvas_height = height + (border_width * 2)
        
        canvas = Image.new('RGBA', (canvas_width, canvas_height), (0, 0, 0, 0))
        
        # 3. Draw gradient border
        # Create a gradient using a few colors (Purple to Blue to Pink)
        gradient = Image.new('RGBA', (canvas_width, canvas_height), (0, 0, 0, 0))
        draw_grad = ImageDraw.Draw(gradient)
        
        # Colors: Blue (59, 130, 246), Green (34, 197, 94), Purple (168, 85, 247)
        color_start = (59, 130, 246, 255)
        color_mid = (168, 85, 247, 255)
        color_end = (236, 72, 153, 255) # Pink
        
        # Diagonal gradient
        for i in range(canvas_width + canvas_height):
            # Interpolate
            if i < (canvas_width + canvas_height) // 2:
                ratio = i / ((canvas_width + canvas_height) / 2)
                r = int(color_start[0] * (1 - ratio) + color_mid[0] * ratio)
                g = int(color_start[1] * (1 - ratio) + color_mid[1] * ratio)
                b = int(color_start[2] * (1 - ratio) + color_mid[2] * ratio)
            else:
                ratio = (i - (canvas_width + canvas_height) / 2) / ((canvas_width + canvas_height) / 2)
                r = int(color_mid[0] * (1 - ratio) + color_end[0] * ratio)
                g = int(color_mid[1] * (1 - ratio) + color_end[1] * ratio)
                b = int(color_mid[2] * (1 - ratio) + color_end[2] * ratio)
                
            draw_grad.line([(i, 0), (0, i)], fill=(r, g, b, 255), width=2)
            
        # 4. Mask the gradient to just the border area
        border_mask = Image.new('L', (canvas_width, canvas_height), 0)
        draw_border = ImageDraw.Draw(border_mask)
        # Outer rounded rectangle
        draw_border.rounded_rectangle([0, 0, canvas_width, canvas_height], radius=corner_radius + border_width, fill=255)
        # Inner rounded rectangle (remove center)
        # draw_border.rounded_rectangle([border_width, border_width, canvas_width - border_width, canvas_height - border_width], 
        #                              radius=corner_radius, fill=0)
        
        final_img = Image.new('RGBA', (canvas_width, canvas_height), (0, 0, 0, 0))
        final_img.paste(gradient, (0, 0), mask=border_mask)
        
        # 5. Paste the original rounded image in the center
        final_img.paste(rounded_img, (border_width, border_width), mask=rounded_img)
        
        # Convert back to RGB for final output
        final_img = final_img.convert('RGB')
        
        # Add metadata if possible
        exif = img.getexif()
        
        output = io.BytesIO()
        final_img.save(output, format='WebP', quality=85, optimize=True, exif=exif)
        return output.getvalue()
        
    except Exception as e:
        print(f"Error adding gradient border: {e}")
        return image_data
