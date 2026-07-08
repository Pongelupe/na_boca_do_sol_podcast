"""
subtitles.py — Pure functions for generating SRT subtitles from episode timestamps.

Converts paragraph-level timestamp segments into properly formatted SRT subtitle
files with readable cue lengths and line wrapping.
"""

import json
import re
from pathlib import Path


def format_srt_timestamp(seconds: float) -> str:
    """Format seconds as SRT timestamp 'HH:MM:SS,mmm'.

    Args:
        seconds: Time in seconds (float).

    Returns:
        String in format 'HH:MM:SS,mmm' with comma as decimal separator.

    Examples:
        >>> format_srt_timestamp(0)
        '00:00:00,000'
        >>> format_srt_timestamp(15.351)
        '00:00:15,351'
        >>> format_srt_timestamp(3661.5)
        '01:01:01,500'
    """
    if seconds < 0:
        seconds = 0.0
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int(round((seconds - int(seconds)) * 1000))
    # Handle rounding to 1000ms
    if millis >= 1000:
        millis = 0
        secs += 1
        if secs >= 60:
            secs = 0
            minutes += 1
            if minutes >= 60:
                minutes = 0
                hours += 1
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def split_text_into_cues(text: str, max_chars: int = 84) -> list:
    """Split a paragraph into subtitle cues of at most max_chars each.

    Normalizes internal whitespace, splits on sentence boundaries (. ! ? ; :),
    then greedily packs sentences into cues. Oversized sentences are split on
    commas, then hard-wrapped on word boundaries.

    Args:
        text: Input paragraph text (may contain newlines).
        max_chars: Maximum characters per cue.

    Returns:
        List of non-empty trimmed cue strings, each <= max_chars.
    """
    if not text or not text.strip():
        return []

    # Normalize whitespace
    normalized = re.sub(r'\s+', ' ', text).strip()

    # Split into sentences keeping the delimiter attached
    sentences = re.split(r'(?<=[.!?;:])\s+', normalized)
    sentences = [s.strip() for s in sentences if s.strip()]

    # Further split oversized sentences
    final_sentences = []
    for sent in sentences:
        if len(sent) <= max_chars:
            final_sentences.append(sent)
        else:
            # Try splitting on commas
            parts = _split_on_commas(sent, max_chars)
            for part in parts:
                if len(part) <= max_chars:
                    final_sentences.append(part)
                else:
                    # Hard-wrap on word boundaries
                    final_sentences.extend(_hard_wrap(part, max_chars))

    # Greedily pack sentences into cues
    cues = []
    current = ""
    for sent in final_sentences:
        if not current:
            current = sent
        elif len(current) + 1 + len(sent) <= max_chars:
            current = current + " " + sent
        else:
            cues.append(current)
            current = sent
    if current:
        cues.append(current)

    return [c for c in cues if c]


def _split_on_commas(text: str, max_chars: int) -> list:
    """Split text on commas, keeping comma with preceding part."""
    parts = re.split(r'(?<=,)\s+', text)
    result = []
    current = ""
    for part in parts:
        if not current:
            current = part
        elif len(current) + 1 + len(part) <= max_chars:
            current = current + " " + part
        else:
            result.append(current)
            current = part
    if current:
        result.append(current)
    return result


def _hard_wrap(text: str, max_chars: int) -> list:
    """Hard-wrap text on word boundaries to fit max_chars."""
    words = text.split()
    lines = []
    current = ""
    for word in words:
        if not current:
            current = word
        elif len(current) + 1 + len(word) <= max_chars:
            current = current + " " + word
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def wrap_cue_lines(cue: str, max_line_chars: int = 42) -> str:
    """Wrap a cue into at most 2 balanced lines for subtitle display.

    Splits on word boundaries aiming for roughly equal line lengths.

    Args:
        cue: Single cue string.
        max_line_chars: Maximum characters per line.

    Returns:
        String with at most one '\\n' separating two lines.
    """
    if len(cue) <= max_line_chars:
        return cue

    words = cue.split()
    total_len = len(cue)
    target = total_len / 2

    # Find the best split point closest to the middle
    best_split = len(words)
    best_diff = total_len
    running = 0
    for i, word in enumerate(words):
        if i > 0:
            running += 1  # space
        running += len(word)
        diff = abs(running - target)
        if diff < best_diff:
            best_diff = diff
            best_split = i + 1

    line1 = " ".join(words[:best_split])
    line2 = " ".join(words[best_split:])

    # If either line exceeds max, fall back to hard wrap at max_line_chars
    if len(line1) > max_line_chars or len(line2) > max_line_chars:
        wrapped = _hard_wrap(cue, max_line_chars)
        return "\n".join(wrapped[:2]) if len(wrapped) >= 2 else cue

    if line2:
        return f"{line1}\n{line2}"
    return line1


def segment_to_cues(segment: dict, max_chars: int = 84) -> list:
    """Convert one timestamp segment into proportionally-timed cues.

    Distributes the segment's duration across cues proportionally by
    character length. Each cue_end == next cue_start (contiguous).

    Args:
        segment: Dict with 'start' (float), 'end' (float), 'text' (str).
        max_chars: Maximum characters per cue.

    Returns:
        List of dicts {start, end, text} with line-wrapped text.
    """
    text = segment.get("text", "")
    start = float(segment.get("start", 0))
    end = float(segment.get("end", 0))

    cue_texts = split_text_into_cues(text, max_chars)
    if not cue_texts:
        return []

    duration = end - start
    if duration <= 0:
        # Give minimal duration
        duration = len(cue_texts) * 0.1

    total_chars = sum(len(c) for c in cue_texts)
    if total_chars == 0:
        return []

    results = []
    current_start = start
    for i, cue_text in enumerate(cue_texts):
        proportion = len(cue_text) / total_chars
        cue_duration = duration * proportion
        # Ensure minimum duration
        if cue_duration < 0.001:
            cue_duration = 0.001
        cue_end = current_start + cue_duration

        # Last cue snaps to segment end
        if i == len(cue_texts) - 1:
            cue_end = start + duration

        # Guard: end > start
        if cue_end <= current_start:
            cue_end = current_start + 0.001

        results.append({
            "start": current_start,
            "end": cue_end,
            "text": wrap_cue_lines(cue_text),
        })
        current_start = cue_end

    return results


def timestamps_to_srt(segments: list, max_chars: int = 84) -> str:
    """Generate a complete SRT subtitle string from timestamp segments.

    Produces sequential 1-based indices, monotonic non-overlapping timecodes,
    and a trailing newline.

    Args:
        segments: List of segment dicts with 'start', 'end', 'text'.
        max_chars: Maximum characters per cue.

    Returns:
        Full SRT file content as a string. Empty string if no valid cues.
    """
    if not segments:
        return ""

    all_cues = []
    for seg in segments:
        if not seg.get("text", "").strip():
            continue
        cues = segment_to_cues(seg, max_chars)
        all_cues.extend(cues)

    if not all_cues:
        return ""

    # Ensure monotonic timecodes
    for i in range(1, len(all_cues)):
        if all_cues[i]["start"] < all_cues[i - 1]["end"]:
            all_cues[i]["start"] = all_cues[i - 1]["end"]
        if all_cues[i]["end"] <= all_cues[i]["start"]:
            all_cues[i]["end"] = all_cues[i]["start"] + 0.001

    # Build SRT
    lines = []
    for idx, cue in enumerate(all_cues, 1):
        ts_start = format_srt_timestamp(cue["start"])
        ts_end = format_srt_timestamp(cue["end"])
        lines.append(str(idx))
        lines.append(f"{ts_start} --> {ts_end}")
        lines.append(cue["text"])
        lines.append("")

    return "\n".join(lines) + "\n"


def load_segments(timestamps_path) -> list:
    """Load segments from a timestamps JSON file.

    Args:
        timestamps_path: Path to the JSON file.

    Returns:
        List of segment dicts, or empty list if file is missing/malformed.
    """
    try:
        path = Path(timestamps_path)
        if not path.exists():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        segments = data.get("segments", [])
        if not isinstance(segments, list):
            return []
        return segments
    except (json.JSONDecodeError, OSError, TypeError, KeyError):
        return []
