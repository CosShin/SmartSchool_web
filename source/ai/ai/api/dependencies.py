from fastapi import HTTPException, Request


def runtime(request: Request):
    return request.app.state.runtime


def database(request: Request):
    service = runtime(request)
    if service.database is None:
        raise HTTPException(503, "Database unavailable; AI inference continues")
    return service.database


def registration(request: Request):
    service = runtime(request)
    if service.registration is None:
        raise HTTPException(503, "Face Library unavailable")
    return service.registration
