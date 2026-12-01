from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.domain.ports.cliente_port import ClienteRepository
from app.domain.services.cliente_service import create_cliente, get_cliente, list_clientes
from app.infrastructure.db.database import get_db
from app.infrastructure.repositories.cliente_repo import SQLAlchemyClienteRepo
from .schemas import ClienteCreate, ClienteOut
from .security import CLIENTES_EDITAR, CLIENTES_VER, requiere_permiso

router = APIRouter()


def get_cliente_repo(db: Session = Depends(get_db)) -> ClienteRepository:
    return SQLAlchemyClienteRepo(db)


@router.post("", response_model=ClienteOut, status_code=201, dependencies=[Depends(requiere_permiso(CLIENTES_EDITAR))])
def crear_cliente(payload: ClienteCreate, repo: ClienteRepository = Depends(get_cliente_repo)):
    return create_cliente(
        repo,
        nombre=payload.nombre,
        tipo_documento=payload.tipo_documento,
        numero_documento=payload.numero_documento,
        direccion=payload.direccion,
        telefono=payload.telefono,
        email=payload.email,
    )


@router.get("", response_model=list[ClienteOut], dependencies=[Depends(requiere_permiso(CLIENTES_VER))])
def listar_clientes(repo: ClienteRepository = Depends(get_cliente_repo)):
    return list_clientes(repo)


@router.get("/{cliente_id}", response_model=ClienteOut, dependencies=[Depends(requiere_permiso(CLIENTES_VER))])
def obtener_cliente(cliente_id: int, repo: ClienteRepository = Depends(get_cliente_repo)):
    cliente = get_cliente(repo, cliente_id)
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    return cliente
