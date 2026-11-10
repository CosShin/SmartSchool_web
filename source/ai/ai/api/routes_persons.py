from fastapi import APIRouter, HTTPException, Query, Request

from ai.api.dependencies import database, registration, runtime
from ai.database.models import PersonCreate, PersonUpdate

router = APIRouter(prefix="/api/persons", tags=["Persons"])


@router.get("")
def persons(request: Request, limit: int = Query(100, ge=1, le=500),
            offset: int = Query(0, ge=0)):
    return database(request).persons(limit, offset)


@router.get("/{person_id}")
def get_person(person_id: int, request: Request):
    person = database(request).person(person_id)
    if person is None:
        raise HTTPException(404, "Person not found")
    return person


@router.post("", status_code=201)
def create_person(body: PersonCreate, request: Request):
    return database(request).create_person(body.name.strip(), body.student_code)


@router.put("/{person_id}")
def update_person(person_id: int, body: PersonUpdate, request: Request):
    with registration(request).lock:
        person = database(request).update_person(person_id, body.name.strip())
        if person is None:
            raise HTTPException(404, "Person not found")
        runtime(request).gallery.refresh()
        return person


@router.delete("/{person_id}")
def delete_person(person_id: int, request: Request):
    if not registration(request).delete(person_id, delete_person=True):
        raise HTTPException(404, "Person not found")
    return {"success": True}
