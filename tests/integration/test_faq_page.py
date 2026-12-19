"""FAQ page checks."""


def test_faq_covers_all_srs_2_7_topics_for_guests(client):
    response = client.get("/faq")
    page = response.get_data(as_text=True)

    assert response.status_code == 200
    for expected in (
        "Frequently asked questions",
        "How do I write a template with variables?",
        "How do versions work?",
        "What is a fork?",
        "How do ratings and reviews work?",
        "How are reports handled?",
        "Spam, Inappropriate content, Copyright, or Other",
        "never sees who reported",
    ):
        assert expected in page
