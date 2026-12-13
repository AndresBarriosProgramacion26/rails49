"""control's own names for the cv, decoder and curve topics are topics
`bus.inventory` declares. bus's tests spell these topics as literals, so this
is where a renamed topic on either side fails."""

from bus.inventory import ADDRESSED_TOPICS, INBOUND, TOPICS, split_addressed

from tc49.lib.cv_request import CV_ANSWERED, CV_ASKED, CV_WANTED
from tc49.lib.decoder_setup import DECODER_WANTED, MAKES_ROW, SETUP, setup_topic
from tc49.lib.speed_curve import CURVE, curve_topic


def test_the_cv_topics_are_declared_and_only_the_request_is_inbound() -> None:
    assert {CV_WANTED, CV_ASKED, CV_ANSWERED} <= TOPICS.keys()
    assert CV_WANTED in INBOUND
    assert CV_ASKED not in INBOUND
    assert CV_ANSWERED not in INBOUND


def test_the_decoder_topics_are_declared() -> None:
    assert DECODER_WANTED in INBOUND
    assert MAKES_ROW in TOPICS


def test_a_setup_row_is_the_declared_setup_topic_and_the_address() -> None:
    assert SETUP in ADDRESSED_TOPICS
    assert split_addressed(setup_topic("11")) == (SETUP, "11")


def test_a_curve_row_is_the_declared_curve_topic_and_the_address() -> None:
    assert CURVE in ADDRESSED_TOPICS
    assert split_addressed(curve_topic("11")) == (CURVE, "11")
