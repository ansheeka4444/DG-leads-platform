import pytest

from lead_engine.reply_intent import intent, own_words


@pytest.mark.parametrize("text,expected", [
    ("Please share price list and MOQ\n\nOn Mon, 1 Dec 2026 Dhampur wrote:\n> Reply PRICE or SAMPLE", "INTERESTED"),
    ("We need 500 kg jaggery monthly, call me on 98xxxxxx", "INTERESTED"),
    ("Yes, please setup a call to discuss same. On Sat, 28 Nov 2026 at 11:43, Team Dhampur Green wrote:", "INTERESTED"),
    ("Happy to exploreRegards GB -------- Original message --------From: Team Dhampur Green <care@dhampurgreen.com>",
     "INTERESTED"),
    ("Looping in @Abhijit Saha <abhijit@cafe.example> to explore", "INTERESTED"),
    ("Not interested, please remove us from your list", "NOT_INTERESTED"),
    ("Unsubscribe Best Regards, Dhananjay", "NOT_INTERESTED"),
    # Our own "Reply PRICE" / footer words in the quoted email never count.
    ("Thanks for the mail.\n\nOn Tue wrote:\n> Just reply PRICE for our trade price list. Unsubscribe", None),
    ("Ok", None),
    # A desk acknowledgement is not a buyer asking for prices.
    ("Thank you for reaching out! We will respond to your email as soon as possible. Share requirements", None),
    ("For business-related queries, please share your details and requirements at vendor@shop.example", None),
])
def test_reply_intent(text, expected):
    assert intent(text) == expected


def test_own_words_drops_quoted_lines():
    assert own_words("Send rates\n> old line\n>> older") == "Send rates"
