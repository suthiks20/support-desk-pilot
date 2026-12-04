"""Shared, privacy-masked text construction for classifier training and prediction."""

import re


def mask_sensitive_text(text: str) -> str:
    """Mask common email, phone, employee-ID, and explicitly named-person patterns."""

    masked = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "[EMAIL]", text)
    masked = re.sub(r"\b(?:\+?\d[\d ()-]{7,}\d)\b", "[PHONE]", masked)
    masked = re.sub(r"\b(?:SYN-EMP|RESOLVER)-[A-Z0-9_-]+\b", "[ID]", masked, flags=re.IGNORECASE)
    masked = re.sub(r"\b[A-Z]{2,8}[-_]\d{3,}\b", "[ID]", masked)
    return re.sub(
        r"\b(?:my name is|employee is|user is|I am|I'm)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?",
        "[PERSON]",
        masked,
        flags=re.IGNORECASE,
    )


def build_routing_text(
    category: str,
    title: str,
    need: str | None,
    affected: str | None,
    blocked: str | None,
    description: str,
) -> str:
    """Combine ticket inputs and mask names/IDs once for both training and prediction."""

    fields = (
        f"Category: {category}",
        f"Title: {title}",
        f"Need: {need}" if need else "",
        f"Affected: {affected}" if affected else "",
        f"Blocked: {blocked}" if blocked else "",
        f"Description: {description}",
    )
    return mask_sensitive_text(". ".join(field for field in fields if field))