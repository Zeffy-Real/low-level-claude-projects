"""DOM tree summarizer — compresses full HTML into interactive element list.

Algorithm: Recursive tree walk, only keeping:
1. Interactive elements (a, button, input, select, textarea, [role=*], [onclick])
2. Visible text headings (h1-h6, p, li, label)
3. Metadata (title, meta description)

Result is a compact text representation suitable for LLM context.
"""

from __future__ import annotations

import re
from bs4 import BeautifulSoup, Tag


def summarize_dom(html: str, max_elements: int = 80) -> str:
    """Compress HTML DOM into a concise interactive element summary."""
    soup = BeautifulSoup(html, "html.parser")
    elements = []
    seen_selectors = set()

    # Remove scripts, styles, comments
    for tag in soup(["script", "style", "noscript", "svg", "path"]):
        tag.decompose()

    # Extract page title
    title = soup.title.string.strip() if soup.title and soup.title.string else ""

    # Walk all elements
    for el in soup.find_all(True):
        if len(elements) >= max_elements:
            break

        tag_name = el.name.lower()
        el_id = el.get("id", "")
        classes = " ".join(el.get("class", []))
        text = el.get_text(strip=True)[:80]

        # Build selector
        selector = tag_name
        if el_id:
            selector = f"#{el_id}"
        elif el.get("data-testid"):
            selector = f'[data-testid="{el["data-testid"]}"]'

        # Check if interactive
        role = el.get("role", "")
        onclick = el.has_attr("onclick")
        href = el.get("href", "")
        is_interactive = bool(
            tag_name in {"a", "button", "input", "select", "textarea", "label", "form"}
            or role in {"button", "link", "checkbox", "combobox", "tab", "menuitem", "option", "switch"}
            or onclick
            or (tag_name == "a" and href and text)
        )
        is_heading = tag_name in {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "th", "td"}
        is_visible = bool(text) and el_id not in seen_selectors

        if is_interactive and is_visible:
            extra = ""
            if tag_name == "input":
                input_type = el.get("type", "text")
                placeholder = el.get("placeholder", "")
                extra = f' type="{input_type}" placeholder="{placeholder}"'
            elif tag_name in {"a", "button"}:
                extra = f' href="{href}"' if href else ""
            elif tag_name == "select":
                options = [o.get_text(strip=True) for o in el.find_all("option")[:5]]
                extra = f" options={options}"

            elements.append(f"[{selector}]{extra} \"{text}\"")
            seen_selectors.add(el_id)

        elif is_heading and is_visible:
            elements.append(f"[{tag_name}] {text}")

    summary = f"Title: {title}\n"
    if elements:
        summary += "Interactive elements:\n" + "\n".join(elements)
    else:
        summary += "(No interactive elements found)"

    return summary
