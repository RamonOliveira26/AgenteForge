import pytest
from pydantic import ValidationError

from packages.core.prompts import Prompt, Scalar

SAMPLE = Prompt(system="Review evidence only",template="case={{case}} n={{n}}",
                parameters={"case":"text","n":"integer"},output="json",
                example={"case":"INC-002","n":2})


def test_preview_preserves_data() -> None:
    inputs: dict[str,Scalar] = {"case":'{{n}} {{7*7}} "next"',"n":3}
    first=SAMPLE.render(inputs)
    assert first["user"]=='case="{{n}} {{7*7}} \\"next\\"" n=3'
    assert first["system"]==SAMPLE.system
    assert first==Prompt.model_validate_json(SAMPLE.model_dump_json()).render(inputs)


@pytest.mark.parametrize("fields",[{"n":1},{"case":"x","n":True},{"case":"x","n":2,"z":"x"}])
def test_exact_types(fields: dict[str,Scalar]) -> None:
    with pytest.raises(ValueError):
        SAMPLE.render(fields)


@pytest.mark.parametrize("template",["{{a}}","{{n}} {{case}} {{x}}","{{case.id}} {{n}}"])
def test_unknown_names(template: str) -> None:
    with pytest.raises(ValidationError):
        Prompt.model_validate({**SAMPLE.model_dump(),"template":template})
