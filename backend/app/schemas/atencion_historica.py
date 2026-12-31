from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

TipoAtencion = Literal["entrega", "garantia", "reclamacion"]


class RegistroAtencion(BaseModel):
    tipo: TipoAtencion
    fecha: date
    equipo_original_id: int | None = Field(None, gt=0)
    detalle: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
    garantia_hasta: date | None = None

    @model_validator(mode="after")
    def validar_vigencia(self):
        if self.tipo == "garantia":
            if self.garantia_hasta is None or self.garantia_hasta < self.fecha:
                raise ValueError("La garantía requiere una fecha final igual o posterior al inicio")
        elif self.garantia_hasta is not None:
            raise ValueError("La vigencia solo corresponde al registro de una garantía")
        return self


class AtencionRegistrada(RegistroAtencion):
    id: int
    actor_id: int
    orden_original_id: int
    numero_original: str
    serie_original: str | None
    creado_en: datetime

    model_config = {"from_attributes": True}
