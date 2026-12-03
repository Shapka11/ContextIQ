import threading
from types import SimpleNamespace

import torch
import numpy as np
import pytest

from app.schemas import AnalyzeRequest
from app.services.local import LocalModels
from app.services.fusion import fuse


def local_fixture(probabilities):
    local = object.__new__(LocalModels)
    local.lock = threading.Lock()
    local.tokenizer = SimpleNamespace(encode=lambda text: SimpleNamespace(ids=[2]))
    local.text = lambda tokens: {"emotion":torch.log(torch.tensor([probabilities])),
                                "wanted":torch.full((1,4),-10.), "excluded":torch.full((1,4),-10.),
                                "themes":torch.tensor([[10.]])}
    local.text_emotion = None
    local.manifest = {"version":"fixture", "themes":["jazz"], "tasks":{"text":{"temperature":1}}}
    return local


def test_weak_voice_cannot_veto_confident_text():
    local = local_fixture([.03,.03,.9,.04])
    result = local.analyze(AnalyzeRequest(text="Я злюсь", voice_probabilities=[.51,.02,.45,.02]))
    assert result.confidence > .5
    assert not result.uncertain
    assert result.mood == "angry"
    assert result.fusion_weights == {"text":1.,"voice":0.}
    assert result.distributions["text"][2] > .8
    assert result.distributions["voice"][0] > .5
    selected = local.analyze(AnalyzeRequest(text="Я злюсь", voice_probabilities=[.51,.02,.45,.02],state="happy"))
    assert selected.mood == "happy" and not selected.uncertain
    assert selected.fusion_weights == {}


def test_user_sadness_example_is_accepted_with_text_priority():
    text=[.0010467003,.9927301383,.0060303429,.0001928184]
    voice=[.0888274014,.1394649595,.0959089175,.6757987142]
    result=fuse({"text":text,"voice":voice})
    assert not result.uncertain
    assert result.probabilities.argmax() == 1
    assert result.weights == {"text":.75,"voice":.25}
    np.testing.assert_allclose(result.probabilities,np.array(text)*.75+np.array(voice)*.25)
    assert result.probabilities.max() == pytest.approx(.7794138436)


@pytest.mark.parametrize("text,voice,winner,uncertain,weights", [
    ([.03,.9,.03,.04],[.9,.03,.03,.04],1,False,{"text":.75,"voice":.25}),
    ([.25,.25,.25,.25],[.02,.03,.93,.02],2,False,{"text":0.,"voice":1.}),
    ([.3,.4,.15,.15],[.31,.32,.3,.07],1,True,{"text":.75,"voice":.25}),
    ([.60,.38,.01,.01],[.08,.9,.01,.01],1,True,{"text":.75,"voice":.25}),
])
def test_fusion_handles_strong_text_weak_text_and_small_final_margin(text,voice,winner,uncertain,weights):
    result=fuse({"text":text,"voice":voice})
    assert int(result.probabilities.argmax()) == winner
    assert result.uncertain == uncertain
    assert result.weights == weights
    assert result.probabilities.sum() == pytest.approx(1.)


def test_unimodal_inputs_preserve_their_own_probabilities_and_thresholds():
    text=fuse({"text":[.03,.9,.03,.04]})
    voice=fuse({"voice":[.1,.1,.6,.2]})
    assert text.weights == {"text":1.} and not text.uncertain
    assert voice.weights == {"voice":1.} and voice.uncertain
    empty=fuse({})
    assert empty.uncertain and empty.weights == {}


def test_neural_theme_association_is_not_presented_as_a_stated_interest():
    local = local_fixture([.02,.02,.94,.02])
    assert local.analyze(AnalyzeRequest(text="Иди нахуй, долбоёб!")).themes == []
    assert local.analyze(AnalyzeRequest(text="Хочу послушать джаз")).themes == ["music","jazz"]


def test_explicit_denial_causes_abstention_instead_of_inventing_another_emotion():
    local = local_fixture([.02,.02,.94,.02])
    result = local.analyze(AnalyzeRequest(text="Я не злюсь, всё нормально"))
    assert result.uncertain
    assert result.distributions["text"][2] > .9
    assert result.mood == "angry"  # retained raw winner, rendered as uncertain
    assert not local.analyze(AnalyzeRequest(text="Я злюсь, не хочу музыку")).uncertain
