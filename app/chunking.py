"""Chunking. TODO 1.

One decision, two numbers, and they trade against each other. Smaller chunks
raise the chance that a retrieved passage is entirely on topic and lower the
chance that the whole answer is inside one of them. Larger chunks do the
reverse.

The thing that makes the trade measurable is that every chunk keeps its
doc_id and its section. The gold set names sections, the scorer resolves
sections to chunk ids at scoring time, and so the same gold set scores any
size you try. If chunks lost their section, changing the chunker would
invalidate the gold set and the sweep in block 3 would be impossible.
"""

from __future__ import annotations

from dataclasses import dataclass

from .corpus_loader import Section, load_sections


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    section: str
    text: str

    @property
    def key(self) -> tuple[str, str]:
        return (self.doc_id, self.section)

    @property
    def section_key(self) -> str:
        """The form the gold set names sections in (goldset.resolve uses it)."""
        return f"{self.doc_id}::{self.section}"


def chunk_sections(sections: list[Section], size: int = 600,
                   overlap: int = 80) -> list[Chunk]:
    """TODO 1. Split each section into chunks, keeping its identity.

    Return a list of Chunk. Every chunk carries the doc_id and the section
    it came from, because the gold set names sections and the scorer
    resolves them at scoring time. Lose that and the chunk sweep in block 3
    becomes impossible.

    Two details that are easy to get wrong and expensive to debug.

    Prepend the section heading to the chunk text. A chunk that reads
    "Fees\nThe annual fee is 60 euros" embeds differently from one that
    reads "The annual fee is 60 euros", and the heading is often the only
    place the topic word appears. It is the cheapest retrieval improvement
    in this lab.

    The stride is `size - overlap`, not `size`. Get it wrong and you either
    drop text between chunks or repeat almost all of it, and both look fine
    until a number goes missing from the middle of a section.
    """
    if not 0 <= overlap < size:
        raise ValueError(f"need 0 <= overlap < size, got {overlap}, {size}")
    stride = size - overlap
    chunks: list[Chunk] = []
    for sec in sections:
        # The heading travels with every chunk of its section: it is often
        # the only place the topic word appears.
        head = f"{sec.title} - {sec.section}\n"
        body = " ".join(sec.text.split())          # one line, single spaces
        start, n = 0, 0
        while True:
            end = min(start + size, len(body))
            # Do not cut a word in half: back off to the last space, unless
            # that would make the chunk shorter than the stride.
            if end < len(body):
                cut = body.rfind(" ", start + stride, end)
                end = cut if cut > start else end
            piece = body[start:end].strip()
            if piece:
                chunks.append(Chunk(
                    chunk_id=f"{sec.doc_id}::{sec.section}::{n}",
                    doc_id=sec.doc_id, section=sec.section,
                    text=head + piece))
                n += 1
            if end >= len(body):
                break
            # The next chunk starts `overlap` characters before this one
            # ended, so the stride is size - overlap, not size.
            start = max(end - overlap, start + 1)
    return chunks


def load_chunks(size: int = 600, overlap: int = 80) -> list[Chunk]:
    return chunk_sections(load_sections(), size=size, overlap=overlap)
