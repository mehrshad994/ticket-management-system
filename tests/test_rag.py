
import pytest

from pathlib import Path

from models.customer import Customer
from models.enums import TicketPriority

from models.ticket import Ticket

from ai.client import LLMResponse

from ai.rag import (
    BM25Index,
    Chunk,
    Document,
    build_index,
    chunk_document,
    chunk_documents,
    draft_reply,
    load_documents,
    tokenize
)

from utils.exceptions import LLMConfigurationError


# --------------------------------------------------
# HELPERS
# --------------------------------------------------

class FakeLLMClient:

    model = "fake-model"

    def __init__(self, content="Draft reply text."):

        self._content = content
        self.calls = []

    def chat(self, messages, **kwargs):

        self.calls.append({
            "messages": list(messages),
            "kwargs": kwargs
        })

        return LLMResponse(
            content=self._content,
            model=self.model,
            input_tokens=30,
            output_tokens=12,
            latency_ms=5
        )


def sample_document():

    return Document(
        doc_id="sample",
        title="Sample Doc",
        source="sample.md",
        text=(
            "# Sample Doc\n\n"
            "## First section\n"
            "Refunds arrive in five to ten business days.\n\n"
            "## Second section\n"
            "Passwords expire every ninety days."
        )
    )


def sample_ticket():

    customer = Customer(
        customer_id=1,
        full_name="Sara Ahmadi",
        email="sara@example.com"
    )

    return Ticket(
        ticket_id=1,
        customer=customer,
        subject="Where is my refund?",
        description="I returned the jacket last week."
    )


KNOWLEDGE_DIR = (
    Path(__file__).resolve().parent.parent / "knowledge"
)


# --------------------------------------------------
# DOCUMENTS AND CHUNKING
# --------------------------------------------------

def test_load_documents_reads_knowledge_base():

    documents = load_documents(KNOWLEDGE_DIR)

    assert len(documents) >= 5

    titles = {document.title for document in documents}

    assert "Refunds and Billing" in titles
    assert "Password and Login Help" in titles

    for document in documents:
        assert document.text.strip()
        assert document.source.endswith(".md")


def test_load_documents_missing_folder():

    assert load_documents("does/not/exist") == []


def test_chunk_document_splits_on_sections():

    chunks = chunk_document(sample_document())

    assert len(chunks) == 2
    assert chunks[0].title == "Sample Doc"
    assert "First section" in chunks[0].text
    assert "Second section" in chunks[1].text
    assert chunks[0].chunk_id != chunks[1].chunk_id


def test_chunk_document_splits_long_sections():

    document = Document(
        doc_id="long",
        title="Long",
        source="long.md",
        text="## Section\n" + ("word " * 500)
    )

    chunks = chunk_document(
        document,
        max_chars=500,
        overlap=100
    )

    assert len(chunks) > 1

    ids = [chunk.chunk_id for chunk in chunks]

    assert len(ids) == len(set(ids))

    for chunk in chunks:
        assert len(chunk.text) <= 600


def test_chunk_documents_handles_plain_text():

    document = Document(
        doc_id="plain",
        title="Plain",
        source="plain.md",
        text="No headings here at all."
    )

    chunks = chunk_documents([document])

    assert len(chunks) == 1
    assert chunks[0].text == "No headings here at all."


# --------------------------------------------------
# TOKENIZATION AND BM25
# --------------------------------------------------

def test_tokenize_lowercases_and_drops_stopwords():

    tokens = tokenize("The Refund for MY order is late")

    assert "the" not in tokens
    assert "for" not in tokens
    assert "refund" in tokens
    assert "order" in tokens


def test_bm25_ranks_matching_chunk_first():

    chunks = [
        Chunk("a:0", "a", "Refunds", "a.md",
              "Refunds take five to ten business days."),
        Chunk("b:0", "b", "Shipping", "b.md",
              "Shipping takes two to four business days."),
        Chunk("c:0", "c", "Security", "c.md",
              "Passwords expire every ninety days.")
    ]

    index = BM25Index(chunks)

    # Only chunks containing query terms get a score.
    results = index.search("refunds ten business days")

    assert len(results) == 3
    assert results[0][0].title == "Refunds"
    assert results[0][1] > results[1][1] > results[2][1]


def test_bm25_returns_empty_for_no_match():

    index = BM25Index([
        Chunk("a:0", "a", "T", "t.md", "alpha beta gamma")
    ])

    assert index.search("zzzz qqqq") == []


def test_bm25_empty_index():

    index = BM25Index([])

    assert len(index) == 0
    assert index.search("anything") == []


def test_bm25_rejects_invalid_k():

    index = BM25Index([
        Chunk("a:0", "a", "T", "t.md", "alpha")
    ])

    with pytest.raises(ValueError):
        index.search("alpha", k=0)


def test_build_index_on_real_knowledge_base():

    index = build_index(KNOWLEDGE_DIR)

    assert index is not None
    assert len(index) >= 10

    results = index.search("refund how many days")

    assert results
    assert results[0][0].title == "Refunds and Billing"


def test_build_index_returns_none_when_empty(tmp_path):

    assert build_index(tmp_path) is None


# --------------------------------------------------
# DRAFTING
# --------------------------------------------------

def test_draft_reply_uses_retrieved_context():

    client = FakeLLMClient("Refunds take 5 to 10 days.")

    index = build_index(KNOWLEDGE_DIR)

    draft = draft_reply(client, sample_ticket(), index)

    assert draft.reply == "Refunds take 5 to 10 days."
    assert draft.model == "fake-model"
    assert draft.input_tokens == 30
    assert "Refunds and Billing" in draft.sources
    assert draft.retrieved
    assert draft.latency_ms >= 0

    payload = client.calls[0]["messages"]

    assert payload[0]["role"] == "system"
    assert "untrusted" in payload[0]["content"]

    user_message = payload[1]["content"]

    assert "CONTEXT:" in user_message
    assert "Where is my refund?" in user_message
    assert "business days" in user_message


def test_draft_reply_without_index_raises():

    with pytest.raises(LLMConfigurationError):
        draft_reply(
            FakeLLMClient(),
            sample_ticket(),
            None
        )


def test_draft_reply_without_matches_still_calls_model():

    client = FakeLLMClient("A human will follow up.")

    index = BM25Index([
        Chunk("a:0", "a", "T", "t.md", "alpha beta gamma")
    ])

    ticket = sample_ticket()

    draft = draft_reply(client, ticket, index)

    assert draft.reply == "A human will follow up."
    assert draft.sources == []

    user_message = client.calls[0]["messages"][1]["content"]

    assert "No relevant knowledge base entries" in user_message


def test_draft_reply_as_dict():

    client = FakeLLMClient("Reply.")

    index = build_index(KNOWLEDGE_DIR)

    draft = draft_reply(client, sample_ticket(), index)

    payload = draft.as_dict()

    assert payload["reply"] == "Reply."
    assert isinstance(payload["sources"], list)
    assert isinstance(payload["retrieved"], list)
    assert payload["model"] == "fake-model"


def test_draft_reply_keeps_only_cited_sources():

    client = FakeLLMClient(
        "Refunds take 5 to 10 days. [Refunds and Billing]"
    )

    index = build_index(KNOWLEDGE_DIR)

    draft = draft_reply(client, sample_ticket(), index)

    # Several chunks were retrieved but only one cited.
    assert len(draft.retrieved) > 1
    assert draft.sources == ["Refunds and Billing"]
