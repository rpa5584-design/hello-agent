"""Activity 3 Decisions API tests use only mocked provider responses."""
import base64
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException

from app.assignment4 import routes
from app.assignment4.activity3_decision import (
    Activity3ImageInvalid, Activity3ProviderUnavailable, assess_chart,
    build_provider_payload, parse_provider_response,
)
from app.assignment4.activity3_models import Activity3AssessmentRequest


def png_fixture():
    # A small valid PNG byte fixture; live requests always capture the rendered chart.
    return base64.b64encode(
        bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
                      "0000000b49444154789c636000020000050001a5f645400000000049454e44ae426082")
    ).decode("ascii")


SIGNAL = 1_800_000_000 - (1_800_000_000 % 60)


def request(**overrides):
    body = {
        "symbol": "BTC-USD", "interval": "1m", "time_source": "saved",
        "chart_time_s": SIGNAL, "signal_minute_s": SIGNAL, "stale": False,
        "candles": [
            {"number": 1, "start_time_s": SIGNAL - 120, "completed": True, "readable": True},
            {"number": 2, "start_time_s": SIGNAL - 60, "completed": True, "readable": True},
        ],
        "limitations": ["Only candle bodies 1 and 2 are assessed."],
        "image_mime": "image/png", "image_base64": png_fixture(),
    }
    body.update(overrides)
    return Activity3AssessmentRequest.model_validate(body)


class FakeTransport:
    def __init__(self, response, calls):
        self.response, self.calls = response, calls

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def handle_request(self, outgoing):
        self.calls.append(outgoing)
        return httpx.Response(self.response[0], json=self.response[1], request=outgoing)


def mocked_transport(response, calls):
    return lambda: FakeTransport(response, calls)


@pytest.mark.parametrize(("mocked_choice", "expected"), [("long", "long"), ("short", "short"), ("wait", "wait")])
def test_two_green_two_red_and_mixed_pairs_return_mocked_exact_choice(monkeypatch, mocked_choice, expected):
    from app.assignment4 import activity3_decision
    calls = []
    monkeypatch.setattr(activity3_decision, "get_openai_api_key", lambda: "mock-key")
    raw = {"answers": [{"type": "choice", "name": "chart_signal", "choice": mocked_choice,
                        "probabilities": [{"value": mocked_choice, "probability": 0.88}]}]}
    result = assess_chart(request(), transport_factory=mocked_transport((200, raw), calls))
    assert result.status == "assessed" and result.choice == expected
    assert result.probability == 0.88
    assert len(calls) == 1


def test_flat_body_rule_is_in_exact_question_and_returns_mocked_wait(monkeypatch):
    from app.assignment4 import activity3_decision
    calls = []
    monkeypatch.setattr(activity3_decision, "get_openai_api_key", lambda: "mock-key")
    result = assess_chart(request(), transport_factory=mocked_transport((200, {
        "answers": [{"type": "choice", "name": "chart_signal", "choice": "wait",
                     "probabilities": [{"value": "wait", "probability": 0.91}]}],
    }), calls))
    payload = json.loads(calls[0].content)
    question = payload["questions"]
    assert len(question) == 1 and question[0]["name"] == "chart_signal"
    assert question[0]["type"] == "choice"
    assert question[0]["choices"] == [
        {"value": "long", "description": "Both completed candle bodies close above their own opens."},
        {"value": "short", "description": "Both completed candle bodies close below their own opens."},
        {"value": "wait", "description": "Mixed colors, flat candle, missing minute, unreadable candle, insufficient evidence, or stale chart."},
    ]
    assert "flat body" in question[0]["instructions"]
    assert result.choice == "wait"


@pytest.mark.parametrize("changes, phrase", [
    ({"candles": [{"number": 1, "start_time_s": SIGNAL - 120, "completed": True, "readable": True}]}, "required"),
    ({"candles": [{"number": 1, "start_time_s": SIGNAL - 120, "completed": True, "readable": True},
                   {"number": 2, "start_time_s": SIGNAL - 180, "completed": True, "readable": True}]}, "missing"),
    ({"stale": True}, "stale"),
    ({"candles": [{"number": 1, "start_time_s": SIGNAL - 120, "completed": True, "readable": True},
                   {"number": 2, "start_time_s": SIGNAL - 60, "completed": True, "readable": False}]}, "unreadable"),
    ({"candles": [{"number": 1, "start_time_s": SIGNAL - 120, "completed": True, "readable": True},
                   {"number": 2, "start_time_s": SIGNAL - 60, "completed": False, "readable": True}]}, "completed"),
])
def test_missing_stale_unreadable_or_uncompleted_evidence_fails_closed_without_provider(changes, phrase):
    value = request(**changes)
    result = assess_chart(value, transport_factory=lambda: pytest.fail("local WAIT must not call provider"))
    assert result.status == "evidence_wait"
    assert result.choice == "wait" and result.probability is None
    assert phrase in result.message.lower()


def test_marked_image_and_limited_metadata_are_sent_without_ohlc(monkeypatch):
    from app.assignment4 import activity3_decision
    calls = []
    monkeypatch.setattr(activity3_decision, "get_openai_api_key", lambda: "mock-key")
    response = {"answers": [{"type": "choice", "name": "chart_signal", "choice": "long",
                             "probabilities": [{"value": "short", "probability": 0.1},
                                               {"value": "long", "probability": 0.8},
                                               {"value": "wait", "probability": 0.1}]}]}
    result = assess_chart(request(time_source="replay"),
                          transport_factory=mocked_transport((200, response), calls))
    outgoing = calls[0]
    body = json.loads(outgoing.content)
    assert outgoing.method == "POST" and str(outgoing.url) == "https://api.openai.com/v1/decisions"
    assert outgoing.headers["Authorization"] == "Bearer mock-key"
    assert body["model"] == "gpt-6-luna"
    content = body["input"][0]["content"]
    image, metadata = content[1], content[2]["data"]
    assert image["type"] == "input_image" and image["image_url"].startswith("data:image/png;base64,")
    assert metadata == {
        "ticker": "BTC-USD", "interval": "1m", "stale_status": "not_marked_stale",
        "chart_time_s": SIGNAL, "signal_minute_s": SIGNAL, "time_source": "replay",
        "candles": [
            {"number": 1, "start_time_s": SIGNAL - 120, "completed": True, "readable": True},
            {"number": 2, "start_time_s": SIGNAL - 60, "completed": True, "readable": True},
        ], "limitations": ["Only candle bodies 1 and 2 are assessed."],
    }
    serialized_metadata = json.dumps(metadata).lower()
    assert not any(key in serialized_metadata for key in ("open", "high", "low", "close", "ohlc", "price_array"))
    assert result.probability == 0.8


def test_choice_probability_is_matched_by_value_not_array_order():
    answer = {"answers": [{"type": "choice", "name": "chart_signal", "choice": "short",
                           "probabilities": [{"value": "wait", "probability": 0.1},
                                             {"value": "long", "probability": 0.2},
                                             {"value": "short", "probability": 0.7}]}]}
    result = parse_provider_response(answer, signal_minute_s=SIGNAL, marker_time_s=SIGNAL - 60)
    assert result.choice == "short" and result.probability == 0.7


def test_zero_matching_probability_is_preserved_as_zero():
    answer = {"answers": [{"type": "choice", "name": "chart_signal", "choice": "wait",
                           "probabilities": [{"value": "wait", "probability": 0.0}]}]}
    result = parse_provider_response(answer, signal_minute_s=SIGNAL, marker_time_s=SIGNAL - 60)
    assert result.choice == "wait" and result.probability == 0.0


def test_missing_matching_probability_is_unavailable_not_invented():
    answer = {"answers": [{"type": "choice", "name": "chart_signal", "choice": "long",
                           "probabilities": [{"value": "short", "probability": 0.4}]}]}
    result = parse_provider_response(answer, signal_minute_s=SIGNAL, marker_time_s=SIGNAL - 60)
    assert result.choice == "long" and result.probability is None


def test_refusal_stays_refusal_and_has_no_choice_or_marker():
    result = parse_provider_response({"answers": [{"type": "refusal", "name": "chart_signal"}]},
                                     signal_minute_s=SIGNAL, marker_time_s=SIGNAL - 60)
    assert result.status == "refused" and result.choice is None and result.probability is None
    assert result.marker_time_s is None


def test_invalid_image_and_provider_failure_are_errors_not_wait(monkeypatch):
    from app.assignment4 import activity3_decision
    with pytest.raises(Activity3ImageInvalid):
        assess_chart(request(image_base64=base64.b64encode(b"bad").decode()))
    monkeypatch.setattr(activity3_decision, "get_openai_api_key", lambda: "mock-key")
    with pytest.raises(Activity3ProviderUnavailable):
        assess_chart(request(), transport_factory=mocked_transport((503, {"error": {"code": "unavailable"}}), []))


def test_failed_request_or_refusal_never_becomes_trade_or_choice(monkeypatch):
    side_effects = []
    state = SimpleNamespace(trading_store=SimpleNamespace(
        place_order=lambda *args, **kwargs: side_effects.append("order"),
        sync=lambda *args, **kwargs: side_effects.append("sync"),
    ))
    app = SimpleNamespace(state=SimpleNamespace(dashboard=object(), trading_store=state.trading_store))
    request_context = SimpleNamespace(headers={}, app=app)
    refusal = routes.Activity3AssessmentResponse(
        status="refused", choice=None, probability=None, signal_minute_s=SIGNAL,
        marker_time_s=None, model="gpt-6-luna", message="The Decisions API refused this chart assessment.",
    )
    monkeypatch.setattr(routes, "assess_chart", lambda _body: refusal)
    result = routes.activity3_chart_decision(request(), request_context)
    assert result.status == "refused" and result.choice is None
    assert side_effects == []

    monkeypatch.setattr(routes, "assess_chart", lambda _body: (_ for _ in ()).throw(Activity3ProviderUnavailable()))
    with pytest.raises(HTTPException) as error:
        routes.activity3_chart_decision(request(), request_context)
    assert error.value.status_code == 502
    assert side_effects == []
