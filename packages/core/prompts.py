"""Substitute declared fields once. No expression or attribute evaluation."""
import json
import re
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

VARIABLE = re.compile(r"\{\{([a-z][a-z0-9_]{0,47})\}\}")
Scalar = Annotated[str,Field(strict=True)] | Annotated[int,Field(strict=True)] | Annotated[bool,Field(strict=True)]
Kind = Literal["text","integer","boolean"]


class Prompt(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    system: str = Field(min_length=1,max_length=8000)
    template: str = Field(min_length=1,max_length=12000)
    parameters: dict[str,Kind] = Field(max_length=40)
    example: dict[str,Scalar]
    output: Literal["json","text"]

    @model_validator(mode="after")
    def validate_names(self) -> Self:
        if "{{" in self.system or "}}" in self.system:
            raise ValueError("The system prompt is static")
        stripped = VARIABLE.sub("",self.template)
        if "{{" in stripped or "}}" in stripped or set(VARIABLE.findall(self.template))!=set(self.parameters):
            raise ValueError("Invalid template declaration")
        self.render(self.example)
        return self

    def render(self, inputs: dict[str,Scalar]) -> dict[str,str]:
        if set(inputs)!=set(self.parameters):
            raise ValueError("Expected exactly the declared inputs")
        types = {"text":str,"integer":int,"boolean":bool}
        for name,value in inputs.items():
            if type(value) is not types[self.parameters[name]]:
                raise ValueError("Unexpected input type")
        data = VARIABLE.sub(lambda m: json.dumps(inputs[m[1]],ensure_ascii=False),self.template)
        if len(data)>32000:
            raise ValueError("Preview too large")
        return {"system":self.system,"user":data,"output":self.output}
