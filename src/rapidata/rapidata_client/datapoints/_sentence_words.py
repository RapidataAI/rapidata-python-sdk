from __future__ import annotations


def split_into_words(sentence: str) -> list[str]:
    """The words of a select-words sentence, split the way the API splits the sentence of a job."""
    return [word for word in (part.strip() for part in sentence.split(" ")) if word]
