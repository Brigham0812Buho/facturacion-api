from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.infrastructure.db.database import get_db
from app.infrastructure.repositories.cliente_repo import SQLAlchemyClienteRepo
from app.domain.services.cliente_service import create_cliente, list_clientes, get_cliente
from app.domain.exceptions import DocumentoInvalidoError
from .schemas import ClienteCreate, ClienteOut

router = APIRouter()


@router.post("", response_model=ClienteOut, status_code=201)
def crear_cliente(payload: ClienteCreate, db: Session = Depends(get_db)):
    repo = SQLAlchemyClienteRepo(db)
    try:
        return create_cliente(
            repo,
            nombre=payload.nombre,
            tipo_documento=payload.tipo_documento,
            numero_documento=payload.numero_documento,
            direccion=payload.direccion,
            telefono=payload.telefono,
            email=payload.email,
        )
    except DocumentoInvalidoError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("", response_model=list[ClienteOut])
def listar_clientes(db: Session = Depends(get_db)):
    repo = SQLAlchemyClienteRepo(db)
    return list_clientes(repo)


@router.get("/{cliente_id}", response_model=ClienteOut)
def obtener_cliente(cliente_id: int, db: Session = Depends(get_db)):
    repo = SQLAlchemyClienteRepo(db)
    cliente = get_cliente(repo, cliente_id)
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    return cliente
