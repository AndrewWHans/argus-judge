"""One Laya run over uploaded observations, sharing the GPU with Ollama."""

from pipeline.inputs import InputError
from pipeline.lookup import check_all
from pipeline.ollama import unload, warmup


class OllamaError(RuntimeError):
    """Ollama could not be reached to free or reclaim the GPU."""


def run(questions, observations, profile=None, fields=None, emitters=None):
    """Answer every question for every observation, in input order.

    `profile` is who is using Argus (user_profiles.json) and `fields` its sign-in answers; they
    change what the site check expects, as does `emitters`, the site's known emitters.
    """
    # Laya and the Ollama model do not both fit on a small GPU, so they take turns.
    try:
        unload()
    except SystemExit as exc:
        raise OllamaError(str(exc)) from exc
    # Imported here so the service starts, and its tests run, without loading torch.
    from pipeline.laya import classify, describe, load_agent, release

    agent = None
    try:
        agent = load_agent()
        answers = classify(agent, observations, questions)
    except SystemExit as exc:
        # Laya's only refusal is a question too long for its budget.
        raise InputError("knowledge", str(exc)) from exc
    finally:
        if agent is not None:
            release(agent)
        try:
            warmup()
        except SystemExit as exc:
            raise OllamaError(str(exc)) from exc
    # The site check needs no GPU: plain rules over the files in data/context/.
    lookups = check_all(observations, profile=profile, fields=fields, emitters=emitters)
    return [
        {
            "id": observation["id"],
            "state": describe(observation),
            "answers": answer,
            "lookup": lookup,
            **classifier_fields(observation),
        }
        for observation, answer, lookup in zip(observations, answers, lookups)
    ]


def classifier_fields(observation):
    """The signal classifier's class, where it came from, and the capture's sample rate, when the row has them.

    context.py reads these to say how far to trust the class (pipeline/reliability.py).
    `class_source` is "placeholder" in the demo files; real classifier rows have none.
    """
    keys = ("signal_class", "class_source", "sample_rate_hz")
    return {key: observation[key] for key in keys if observation.get(key) is not None}
