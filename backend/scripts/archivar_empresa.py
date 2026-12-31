"""Archiva una empresa tras confirmar su NIT. Sin --confirmar solo verifica."""

import argparse

from app.core.database import SessionLocal
from app.models.sql.company import Company
from app.services.archivo_empresa import archivar_empresa


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--empresa-id", type=int, required=True)
    parser.add_argument("--nit", required=True, help="NIT original sin dígito de verificación")
    parser.add_argument("--responsable", required=True)
    parser.add_argument("--motivo", required=True)
    parser.add_argument("--confirmar", action="store_true")
    args = parser.parse_args()
    with SessionLocal() as db:
        empresa = db.get(Company, args.empresa_id)
        if not empresa or empresa.nit != args.nit or empresa.name.strip().casefold() != "evocomputo":
            parser.error("El ID y NIT deben corresponder a Evocomputo")
        if not args.confirmar:
            print("Coincidencia verificada. No se modificaron datos.")
            return
        archivar_empresa(db, empresa.id, args.nit, 2026, args.responsable, args.motivo)
        print("Evocomputo archivado. El NIT original quedó registrado en company_archives.")


if __name__ == "__main__":
    main()
