from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator

MIN_OBSERVACIONES = 3
MAX_OBSERVACIONES = 1000


class DatosCorrelacion(BaseModel):
    variable_x: List[float] = Field(
        ...,
        min_length=MIN_OBSERVACIONES,
        max_length=MAX_OBSERVACIONES,
        description="Observaciones de la primera variable",
        examples=[[2, 4, 5, 7, 9, 10, 12]],
    )
    variable_y: List[float] = Field(
        ...,
        min_length=MIN_OBSERVACIONES,
        max_length=MAX_OBSERVACIONES,
        description="Observaciones de la segunda variable",
        examples=[[1, 3, 6, 6, 8, 11, 13]],
    )
    alfa: float = Field(
        0.05,
        gt=0,
        lt=1,
        description="Nivel de significancia (entre 0 y 1)",
    )

    @field_validator("variable_x", "variable_y")
    @classmethod
    def sin_valores_invalidos(cls, valores):
        for v in valores:
            if v != v or v in (float("inf"), float("-inf")):
                raise ValueError("Se encontraron valores no permitidos (NaN o infinito)")
        return valores

    @model_validator(mode="after")
    def validar_conjunto(self):
        if len(self.variable_x) != len(self.variable_y):
            raise ValueError("Las variables deben tener la misma cantidad de observaciones")
        if len(set(self.variable_x)) < 2:
            raise ValueError("variable_x es constante: no hay variación para correlacionar")
        if len(set(self.variable_y)) < 2:
            raise ValueError("variable_y es constante: no hay variación para correlacionar")
        return self


class LoginEntrada(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=4, max_length=100)


class UsuarioCrear(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=6, max_length=100)
    rol: Literal["administrador", "usuario"] = "usuario"


class UsuarioActualizar(BaseModel):
    rol: Optional[Literal["administrador", "usuario"]] = None
    password: Optional[str] = Field(None, min_length=6, max_length=100)

    @model_validator(mode="after")
    def algun_campo(self):
        if self.rol is None and self.password is None:
            raise ValueError("Indica al menos un campo a modificar (rol o password)")
        return self
